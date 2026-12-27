"""在用项目单次发布。保留项目绑定、原执行机和业务对象。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from lib import maintenance_delivery
from lib.agents import (agent_identity, apply_agents, description_with_release, encoded, prepare_agents, resolve_agent,
                        published_skills_match, runtime_skill_changes, skill_bindings)
from lib.bindings import declarations, digest, require
from lib.cli import CommandError
from lib.config import CONFIG, MAINTAINER, check_config, config_snapshot, load_json
from lib.device import engineering_steps
from lib.release_migration import NEW, OLD, delivery_change, migration_flows, switch_engineering
from lib.engineering_check import READ_ERRORS, EngineeringCheck
from lib.local_project import local_plan, install_plan, read_entry
from lib.maintenance import release_lock
from lib.maintenance_recovery import ACTIVE, WAIT_HISTORY
from lib.maintenance_release import index, pinned, scope_pin, validate_flow
from lib.plan import Change, read_selection
from lib.projects import projects as verify_projects
from lib.release_display import ApplyProgress, Progress, color, skill_action
from lib.release_reads import stage
from lib.release_restart import restart_tasks
from lib.release_plan import Journal, entry_signature, project_state, report, runtime_policy, shared_roles, system_state
from lib.release_state import ReleaseClient, check_scope, functional, general_wait, parallel, window
from lib.release_verify import (effective_flow, agent_differences, check_squad, project_identity,
                                verify_squad, verify_wait)
from lib.skills import (KIT, PLATFORM, REQUIREMENTS, SCOPE, TransferCheck, apply_skills, catalog_skill,
                        check_platform_package, local_package, plan_skill, read_package, skill_receipts)
from lib.squads import apply_fields, apply_squad, plan_fields, resolve_squad, squad_identity
from lib.workflow import (apply_workflow, check_delivery_route, check_projects, last_description_line, plan_statuses,
                          resolve_workflow, step_settings, workflow_agents, workflow_description, workflow_marker,
                          workflow_steps, workflow_version)


def local_revision():
    """记录本地提交用于本轮复核，发布内容以工作区文件和实际计划为准。"""
    return subprocess.run(['git', '-C', str(KIT), 'rev-parse', 'HEAD'], check=True,
                          capture_output=True, text=True, timeout=45).stdout.strip()


def plan_package(client, rows, name, source, version, state, preview=None):
    # 只复用本次组件清单从 Cloud 取得的实包，写前复核和验收仍重新取件。
    change = Change(name, name, version)
    fresh = dict(state, skills={} if name != SCOPE else state['skills'])
    plan_skill(client, rows, change, source, fresh, name == PLATFORM, preview=preview)
    plan = change.package_plan
    require(plan is not None, f'{name} 未取得发布清单')
    before = plan.before
    old = state['skills'].get(name)
    if before and change.action != '查回':
        require(not old or old['id'] == before['id'], f'{name} 原对象已更换')
        require(change.installed and change.installed <= version, f'{name} 不能识别版本或线上更新')
        if before['manifest'] != plan.target and change.installed == version:
            if name == REQUIREMENTS:
                plan_skill(client, rows, change, source, state, REQUIREMENTS)
            else:
                require(name != SCOPE and old == before, f'{name} 同版差异没有匹配的历史发布回执')
                change.action = '升级'
    require(change.action != '受阻', f'{name} {change.reason}')
    change.selected = change.action != '跳过'
    return change


def role_patch(key, role, row):
    identity, version = agent_identity(row)
    require(identity == key and version, '同名角色缺少 Kit 登记或版本，请核实归属后在 apply 中登记')
    require(version <= role['version'], '线上角色版本更高，不能降级')
    require(not row.get('archived_at') and row.get('status') != 'disabled' and row.get('enabled') is not False,
            '原角色已归档或停用，请先核对原角色')
    require(row.get('runtime_bound'), '原角色未绑定执行机，请在 apply 中核对绑定')
    target = dict(row, description=description_with_release(role, row, key, role['version']))
    fields = ('instructions', 'max_concurrent_tasks', 'conversation_starters')
    for field in fields:
        if field in role:
            target[field] = role[field]
    if 'conversation_starters' in role:
        target['conversation_starters'] = [dict(i, prompt=i['prompt'].rstrip('\n')) for i in role['conversation_starters']]
    require(not agent_differences(target, key, role), f'{key} 有需单独处理的身份、权限或运行配置差异')
    return {k: v for k, v in target.items() if row.get(k) != v}


def role_signature(row):
    fields = ('workspace_id', 'id', 'name', 'instructions', 'description', 'runtime_id', 'runtime_bound',
              'runtime_mode', 'disabled_runtime_skills', 'max_concurrent_tasks', 'permission_mode',
              'custom_args', 'custom_env_key_count', 'visibility', 'invocation_targets', 'conversation_starters',
              'archived_at', 'enabled')
    return dict({key: row.get(key) for key in fields}, skills=skill_bindings(row))


def check_role(client, key, role, prior, patch):
    uid = prior['id']
    current = client('agent', 'get', uid)
    require(role_signature(current) == role_signature(prior) and current['updated_at'] == prior['updated_at']
            and role_patch(key, role, current) == patch, f'{key} 发布前发生变化')
    if 'max_concurrent_tasks' in patch and patch['max_concurrent_tasks'] < current['max_concurrent_tasks']:
        tasks = client('agent', 'tasks', uid, '--limit', '200')
        running = [r for r in tasks if r['status'] in ACTIVE]
        require(all(r['workspace_id'] == client.workspace and r['agent_id'] == uid for r in tasks)
                and (len(tasks) < 200 or (current.get('status') == 'idle' and not running))
                and all(r['status'] == 'running' for r in running)
                and len(running) <= patch['max_concurrent_tasks'], f'{key} 存在未核实执行或新并发上限不足')
    return uid


def update_role(client, key, role, prior, patch, policy=()):
    if policy:
        rid = prior['runtime_id']
        scoped = client.for_runtime(rid)
        inventory = scoped.runtime_skills(rid)
        require(runtime_skill_changes(role, prior, rid, inventory) == policy,
                f'{key} 可用本机技能已变化，请重新运行 apply')
    uid = check_role(client, key, role, prior, patch)
    flags = [arg for k, value in patch.items() for arg in ('--' + k.replace('_', '-'), encoded(value))]
    if flags:
        client('agent', 'update', uid, *flags, output=False)
    saved = client('agent', 'get', uid) if flags else prior
    require(role_signature(saved) == role_signature({**prior, **patch})
            and not agent_differences(saved, key, role), f'{key} 发布回读不符，请查回原对象')
    if policy:
        for item in policy:
            try:
                scoped.set_runtime_skill(uid, item)
            except CommandError as exc:
                raise CommandError(f'{key} 未能{skill_action(item)}，请核对角色管理权限后重试。{exc}') from exc
        current = client('agent', 'get', uid)
        expected = dict(saved, disabled_runtime_skills=current.get('disabled_runtime_skills'))
        require(role_signature(current) == role_signature(expected)
                and not runtime_skill_changes(role, current, rid, inventory),
                f'{key} 同步后角色或本机技能与计划不符，请重新盘点')
        return current
    return saved


def general_target(flow, spec, snapshot):
    version = workflow_version(flow)
    require(version and version <= spec['version'] and flow['name'] == spec['name']
            and not flow['is_default'] and last_description_line(flow) == workflow_marker(spec),
            'General 身份不符或不允许降级')
    if version == spec['version']:
        validate_flow(flow, spec)
        return flow
    if '[maintenance scope:' in flow['description']:
        spec = pinned(spec, scope_pin(flow))
    require(version == 1 and spec['version'] == 2 and WAIT_HISTORY['fingerprint'](flow['steps']) == general_wait.V1
            and flow['description'] == workflow_description(dict(spec, version=1)),
            'General v1 指令或说明有现场变更，保留原件')
    for uid, (_, rules) in snapshot.states.items():
        if snapshot.cards[uid]['project_id'] in flow['project_ids']:
            for rule in rules.values():
                require(rule.get('enabled') is True and not rule.get('paused_reason') and not rule.get('last_error')
                        and ((rule['kind'] == 'cron' and rule['mode'] == 'continuous' and rule.get('next_fire_at'))
                             or (rule['kind'] == 'event' and rule['mode'] == 'once'
                                 and (rule.get('condition') or {}).get('type') == 'other_issue')),
                        'General 唤醒未核实，保留原流程')
    markers = snapshot.markers(flow)
    require(not snapshot.running(flow['project_ids']), 'General 有执行中任务，保留原流程')
    for uid, proof in snapshot.waits.items():
        if snapshot.cards[uid]['project_id'] in flow['project_ids']:
            require(proof[0] in ('general', 'restart'), 'General 有未核实的等待，保留原流程')
    target = deepcopy(flow)
    for step in target['steps']:
        match = [d for d in spec['steps'] if d['status_key'] == step['status_key']]
        require(len(match) == 1, 'General 状态迁移需要专项核验')
        step['instructions'] = match[0].get('instructions', '')
    target['description'] = workflow_description(spec, markers)
    validate_flow(target, declarations()[1])
    return target


def switch_general(client, prior, target, verify):
    with TemporaryDirectory(prefix='kit-general-') as root:
        steps = Path(root) / 'steps.json'
        steps.write_text(json.dumps(target['steps'], ensure_ascii=False), encoding='utf-8')
        args = ('workflow', 'update', prior['id'], '--steps-file', str(steps), '--description', target['description'])
        plan = client(*args, '--dry-run')['plan']
        require(plan['affected_issues'] == 0 and not plan['required'], 'General 预演存在卡片迁移')
        verify()
        require(client('workflow', 'get', prior['id']) == prior, 'General 写前变化')
        client(*args, output=False)
    saved = client('workflow', 'get', prior['id'])
    check_projects(prior, client('workflow', 'list'), saved)
    require(saved == dict(target, updated_at=saved['updated_at']), 'General 原 ID 回读不符')
    return saved


class Rollout:
    check_projects_scope = None

    def __init__(self, client, roles, sources, versions, squad, engineering):
        self.client, self.roles, self.sources, self.versions = client, roles, sources, versions
        self.squad, self.engineering = squad, engineering
        projects, flows, self.agents = parallel(lambda args: client(*args), [
            ('project', 'list'), ('workflow', 'list'), ('agent', 'list', '--include-archived')])
        self.projects = index(client, projects)
        require(self.projects, '没有可核实的在用项目')
        self.flows = index(client, flows)
        self.path, self.receipts = skill_receipts(client)
        self.packages, self.actors, self.ids = {}, {}, {}
        self.steps, self.errors = [], []
        self.issues = []
        self.planning = False
        self.stepped = False
        self.fields_attempted = False
        self.changed = 0
        self.before = self.journal = None
        self.entries, self.flow_versions = {}, []
        self.checks = EngineeringCheck(client, roles, engineering, versions)
        self.live_agents = index(client, [row for row in self.agents if not row.get('archived_at')])
        self.facts = dict(resources={}, entries={}, roles={k: role_signature(v) for k, v in self.live_agents.items()})

    def problem(self, label, reason):
        self.errors.append(label)
        if getattr(self, 'planning', False):
            self.issues.append((label, reason))
            return
        progress = getattr(self.client, 'progress', None)
        message = color(f'未完成 · {label}\n  {reason}', '1;31')
        if isinstance(progress, Progress):
            progress.message(message)
        else:
            print(message, flush=True)

    def attempt(self, label, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except READ_ERRORS + (IndexError,) as error:
            self.problem(label, str(error))

    def add(self, label, fn, *args):
        self.steps.append((label, fn, args))

    def scan_packages(self, bar):
        c = self.client
        catalog = c('skill', 'list')
        self.checks.catalog = index(c, catalog)
        require(not self.receipts['pending'].keys() - self.sources.keys(), '有未知包的导入结果待核实')
        names = sorted(self.sources, key=lambda k: (k != PLATFORM, k))

        def inspect(name):
            result = self.attempt(name, plan_package, c, catalog, name, self.sources[name],
                                  self.versions[name], self.receipts, getattr(c, 'preview_packages', None))
            bar.advance()
            return result

        for name, change in zip(names, parallel(inspect, names, limit=8)):
            if change:
                self.packages[name] = change
                if change.selected:
                    self.add(f'{change.action} {name} {change.version_label()} · {change.package_plan.target[:12]}',
                             self.package, name)

    def scan_window(self, label):
        flows = {key: self.flows[key] for key in self.migrations}
        with stage(self.client, label) as bar:
            return window(self.client, flows, bar)

    def scan_projects(self, bar):
        daemon = self.client('daemon', 'status')['daemon_id']

        def fetch(pid):
            binding = self.client('project', 'workflow', 'get', pid)
            resources = self.client('project', 'resource', 'list', pid)
            bar.advance()
            return binding, resources

        def inspect(pid):
            return self.attempt(self.projects[pid]['title'], fetch, pid)

        # 只并行取件，共享的设备核对缓存和计划均由主线程处理。
        for pid, result in zip(self.projects, parallel(inspect, self.projects, limit=8)):
            if result:
                project = self.projects[pid]
                self.attempt(project['title'], self.project_plan, pid, project, daemon, *result)

    def check_change(self, item):
        label, fn, args = item
        if fn == self.role and args[0] in self.actors:
            key, patch = args
            self.attempt(label, check_role, self.client, key, self.roles[key], self.actors[key], patch)
        if fn == self.package:
            self.attempt(label, self.check_package, *args)
            if args[0] == REQUIREMENTS:
                self.attempt(label, self.check_requirements_writer)

    def check_requirements_writer(self):
        guarded = maintenance_delivery.requirements_ledger(self.client, self.packages[REQUIREMENTS])
        if guarded:
            maintenance_delivery.preview_requirements_ledger(self.client)
        self.facts['requirements_ledger'] = guarded

    def plan(self):
        c = self.client
        progress = c.progress
        self.role_changes = {}
        for key, role in self.roles.items():
            row = self.attempt(key, resolve_agent, c, self.agents, key, role)
            if row:
                self.actors[key], self.ids[key] = row, row['id']
                patch = self.attempt(key, role_patch, key, role, row)
                if patch is not None:
                    self.role_changes[key] = patch
        # 初查覆盖独立的配置读取。主线程按声明顺序收集动作，绝不并发写入。
        self.migrations = migration_flows(self.flows, declarations()[1], self.engineering)
        with ThreadPoolExecutor(max_workers=2) as pool:
            if self.migrations:
                snapshot = pool.submit(self.attempt, '迁移范围', self.scan_window, '核对待迁移项目')
            system = pool.submit(self.attempt, '状态与绑定', system_state, self)
            with progress.stage('核对 Skill', len(self.sources)) as bar:
                self.scan_packages(bar)
            with progress.stage('执行机与权限'):
                self.attempt('执行机、权限与角色挂载', shared_roles, self)
                for key in self.facts.get('new_roles', {}):
                    self.add(f'新建 {key} v{self.roles[key]["version"]}', self.role, key, None)
                for key, patch in self.role_changes.items():
                    fields = list(patch)
                    if key in self.facts.get('add_skills', {}):
                        fields.append('挂载新增技能')
                    if key in self.facts.get('policy_changes', {}):
                        fields.append('同步本机技能')
                    if fields:
                        self.add(f'{key} v{self.roles[key]["version"]} · {", ".join(fields)}',
                                 self.role, key, patch)
                system.result()
            with progress.stage('项目与本机入口', len(self.projects)) as bar:
                self.scan_projects(bar)
            if self.migrations:
                self.before = snapshot.result()
                if self.before is None:
                    return

        if self.before:
            self.facts['restarts'] = {uid: proof[2] for uid, proof in self.before.waits.items()
                                      if proof[0] == 'restart'}
        with progress.stage('流程与角色'):
            if 'squad' in self.facts:
                self.attempt(self.squad['name'], self.squad_plan)
            with ThreadPoolExecutor(max_workers=8) as pool:
                checks = [pool.submit(self.check_change, step) for step in self.steps]
                for spec in [declarations()[1], self.engineering]:
                    self.attempt(spec['name'], self.flow_plan, spec)
                for check in checks:
                    check.result()
        order = (self.package, self.role, self.general, self.engineering_flow, self.team, self.create_flow, self.entry)
        self.steps.sort(key=lambda row: order.index(row[1]))

    def project_plan(self, pid, project, daemon, binding, resources):
        require(binding, '项目未显式绑定且无法读取实际工作流，请核对项目设置')
        flow = effective_flow(project, binding, self.flows)
        require(project['status'] in ('planned', 'in_progress') and not project.get('archived_at'),
                '项目已停用或归档')
        if binding['uses_default']:
            self.facts['resources'][pid] = digest(index(self.client, resources))
            self.facts.setdefault('manual', {})[pid] = flow['id']
            return
        project_state(self, project, flow, resources)
        if last_description_line(flow) == '[workbench workflow key: kit-general]':
            if project.get('lead_id') == self.ids.get(MAINTAINER) and MAINTAINER in self.ids:
                require(project['lead_type'] == 'agent', '本机项目负责人不符')
                plan = local_plan(self.client, project, resources, daemon)
                self.entries[pid] = plan
                self.facts['entries'][pid] = entry_signature(plan)
                if plan.difference():
                    self.add(f'{project["title"]} · 本机入口 {plan.difference()}', self.entry, project, plan)
        else:
            require(last_description_line(flow).startswith('[workbench workflow key: kit-engineering'),
                    '未纳入受管流程，不修改现有绑定')

    def flow_plan(self, spec):
        flow = resolve_workflow(self.client, spec, list(self.flows.values()))
        if flow is None:
            if spec['key'] == 'kit-general':
                require(not any(last_description_line(f) == '[workbench workflow key: project-maintenance]'
                                for f in self.flows.values()), '原流程仍在工作区，须按 General 维护规程分批切换')
            elif 'fields' not in self.facts:
                self.facts['fields'] = plan_fields(self.client)
            statuses = plan_statuses(self.client, workflow_steps(spec, self.ids, planning=True), None)
            self.facts.setdefault('new_flows', {})[spec['key']] = statuses
            self.flow_versions.append((None, spec))
            self.add(f'新建 {spec["name"]} v{spec["version"]}', self.create_flow, spec)
            return
        require(workflow_version(flow), '已有工作流未登记版本，请核实归属后在 apply 中处理')
        require(workflow_version(flow) <= spec['version'], '线上工作流版本更高，不能降级')
        check_projects(flow, list(self.flows.values()))
        self.flow_versions.append((flow, spec))
        if spec['key'] == 'kit-general':
            target = general_target(flow, spec, self.before)
            if target != flow:
                self.add(f'General v{spec["version"]} · {len(self.before.markers(flow))} 条原帖',
                         self.general, flow, target)
        else:
            if 'statuses' not in self.facts:
                return  # 状态读取错误已由 system_state 记录。
            require(workflow_agents(spec) <= self.ids.keys(),
                    '原工程工作流缺少已登记的接手人，不能用新角色替换原指派')
            migration = delivery_change(flow, spec, self.ids, self.facts['statuses'].values())
            if migration:
                require(not self.before.running(flow['project_ids']), '有工程任务仍在执行，请等执行结束后重新盘点')
                self.facts['delivery_migration'] = flow['id']
                old = next(s for s in self.facts['statuses'].values()
                           if s['key'] == OLD and not s.get('archived_at'))
                rename = old if old['name'].casefold() == NEW else None
                self.facts['rename_delivery'] = rename
                self.add('工程交付步骤迁移到 delivery', self.engineering_flow, flow, spec, migration, rename)
                return
            expected = deepcopy(spec)
            engineering_steps(self.client, expected)
            steps = workflow_steps(expected, self.ids)
            if workflow_version(flow) != spec['version']:
                check_delivery_route(flow, steps)
                self.add(f'{spec["name"]} v{spec["version"]}', self.engineering_flow, flow, expected)
            else:
                require(step_settings(steps) == step_settings(flow['steps']), '工程同版步骤有现场差异')

    def squad_plan(self):
        row, members = self.facts['squad']
        if row is None:
            self.facts['fields'] = plan_fields(self.client)
            self.add(f'新建 {self.squad["name"]} v{self.squad["version"]}', self.team, None)
            return
        require(self.squad['members'].keys() <= self.ids.keys(), '原工程小队缺少接手人，请核对原成员')
        key, version = squad_identity(row)
        require(key == self.squad['key'] and version and version <= self.squad['version'],
                '工程小队身份或版本不符')
        if version != self.squad['version']:
            self.add(f'{self.squad["name"]} v{self.squad["version"]}', self.team, row)
        else:
            check_squad(row, dict(members), self.squad, self.ids)

    def check(self, full=False):
        c = self.client
        planning = isinstance(c.progress, Progress)
        with c.progress.stage('复核项目范围') if planning else nullcontext():
            check_scope(c, self.projects, self.flows)
            if self.check_projects_scope and (self.before is None or not full):
                self.check_projects_scope(self, primary_checked=True)
        if self.before is None:
            return
        if full:
            current = self.scan_window('复核迁移范围')
            require(current == self.before, '原卡、任务、等待或调度变化')
            if self.check_projects_scope:
                # 迁移扫描只覆盖原项目，查完各连接的项目后再确认期间没有新增执行或唤醒。
                with stage(c, '复核迁移后的项目范围'):
                    self.check_projects_scope(self, primary_checked=False)
                with stage(c, '复核原卡执行与唤醒'):
                    self.before.recheck(c, include_idle=True)
        else:
            self.before.recheck(c)
            if self.check_projects_scope:
                with stage(c, '复核原卡回读后的项目范围'):
                    self.check_projects_scope(self, primary_checked=False)

    def confirm_plan(self):
        # 长盘点不能沿用第一次的清单。对照当前目录、角色、账本、入口以及配置前态。
        c = self.client
        rows, catalog = parallel(lambda name: c(name, 'list'), ['agent', 'skill'])
        agents = {row['id']: role_signature(row) for row in rows if not row.get('archived_at')}
        require(agents == self.facts['roles'], '盘点期间角色发生变化')
        require(all(catalog_skill(c, catalog, name) == ch.current for name, ch in self.packages.items())
                and skill_receipts(c) == (self.path, self.receipts), '盘点期间受管包或回执变化')
        require(all(read_entry(p.path) == p.current for p in self.entries.values()), '盘点期间本机入口变化')
        previous = digest(self.facts)
        system_state(self)
        if 'fields' in self.facts:
            self.facts['fields'] = plan_fields(c)
        require(digest(self.facts) == previous, '盘点期间状态、小队或归档范围发生变化')

    def confirm_selection(self):
        # 交互等待没有时限。重取绑定、资源和设备策略，不能沿用首次盘点的执行机缓存。
        # 在独立对象中核对，避免重复添加本机安装动作。包实件和迁移范围仍由写前门禁复读。
        active = getattr(self.client, 'progress', None)
        with (nullcontext(active) if active else Progress()) as progress:
            with progress.stage('确认工作区与执行机'):
                self.confirm_plan()
                fresh = Rollout(self.client, self.roles, self.sources, self.versions, self.squad, self.engineering)
                require(project_identity(fresh.projects) == project_identity(self.projects)
                        and fresh.flows == self.flows and fresh.facts['roles'] == self.facts['roles']
                        and (fresh.path, fresh.receipts) == (self.path, self.receipts), '确认期间工作区变化，未部署')
                fresh.packages, fresh.ids = self.packages, self.ids
                fresh.role_changes = self.role_changes
                fresh.actors = {k: fresh.live_agents[uid] for k, uid in self.ids.items()}
                for key in self.facts.get('new_roles', {}):
                    require(not resolve_agent(self.client, fresh.agents, key, self.roles[key]),
                            f'{key} 已存在，请重新盘点')
                shared_roles(fresh)
            with progress.stage('确认项目绑定与资源', len(self.projects)) as bar:
                fresh.scan_projects(bar)
        require(not fresh.errors and all(fresh.facts.get(k) == self.facts.get(k)
                                         for k in ('policy_changes', 'new_roles', 'add_skills'))
                and all(fresh.facts[k] == self.facts[k]
                        for k in ('resources', 'entries', 'runtimes', 'policy')),
                '确认期间项目资源、本机入口或执行机策略变化，未部署')

    def package_ready(self):
        change = self.packages[PLATFORM]
        require(change.action == '跳过' and change.installed == change.version, '操作包依赖尚未就位')
        check_platform_package(self.client, change, self.sources[PLATFORM], change.package_plan.before)

    def check_package(self, name):
        c = self.client
        ch = self.packages[name]
        source = self.sources[name]
        plan = ch.package_plan
        require(skill_receipts(c) == (self.path, self.receipts), '包回执发生变化')
        if ch.current and ch.action != '查回':
            receipt, old = read_package(c, ch.current)
            new = local_package(ch, source)
            require(receipt == plan.before and not old.keys() - new.keys(), '线上有其他修改或独有文件')
            live = index(c, [r for r in c('agent', 'list') if not r.get('archived_at')])
            require({k: skill_bindings(a) for k, a in live.items()} ==
                    {k: skill_bindings(a) for k, a in self.live_agents.items()}, '包挂载已变化')

    def package(self, name):
        c, ch, source = self.client, self.packages[name], self.sources[name]
        self.check_package(name)
        transfer = None
        if name == PLATFORM and self.before is not None:

            def verify(receipt):
                self.check(full=True)
                check_platform_package(c, ch, source, receipt)

            transfer = TransferCheck(digest([vars(self.before), self.flows, ch.package_plan.target]), verify)
        publication = nullcontext()
        if name == REQUIREMENTS:
            guarded = maintenance_delivery.requirements_ledger(c, ch)
            require(guarded == self.facts['requirements_ledger'], '运维登记在盘点后发生变化，请重新运行 apply')
            if guarded:
                require(callable(maintenance_delivery.admin_publication), '缺少共享发布账本，禁止写入')
                publication = maintenance_delivery.admin_publication(c)
        with publication:
            confirmed = apply_skills(c, {name: ch}, {name: source}, self.path, self.receipts, transfer=transfer)
        fresh = plan_package(c, c('skill', 'list'), name, source, ch.version, self.receipts)
        require(not fresh.selected and fresh.package_plan.before == confirmed[name], '包回读不符')
        self.packages[name] = fresh

    def engineering_ready(self, spec=None):
        # 切换入口前用最近一次成功回读的角色核对整组，跨角色共享的依赖只取一次。
        keys = set(self.squad['members'])
        if spec:
            keys.update(workflow_agents(spec))
        actors = index(self.client, self.client('agent', 'list'))
        policies = {}
        for key in sorted(keys):
            current = resolve_agent(self.client, actors.values(), key, self.roles[key])
            require(current and self.ids.get(key) == current['id'], f'{key} 未完成安装或回读，保留原工程入口')
            require(not agent_differences(current, key, self.roles[key])
                    and role_signature(current) == role_signature(self.actors[key]),
                    f'{key} 角色或挂载尚未就位，保留原工程入口')
            require(not runtime_policy(self.client, policies, self.roles[key], current),
                    f'{key} 本机技能尚未就位，保留原工程入口')
        self.role_dependencies(*sorted(keys))

    def role_dependencies(self, *keys, installing=False):
        required = {key: self.roles[key]['workspace_skills'] for key in keys}
        names = sorted({name for group in required.values() for name in group})
        for name in names:
            change = self.packages[name]
            require(change.action == '跳过' and change.installed == change.version,
                    f'该角色需要 {name} v{change.version}，请先处理此技能的升级失败，再运行 apply')
        catalog = self.client('skill', 'list')
        rows = [catalog_skill(self.client, catalog, name) for name in names]
        require(all(rows), '角色依赖缺失')
        packages = parallel(lambda row: read_package(self.client, row), rows)
        ids = {}
        for name, package in zip(names, packages):
            change = self.packages[name]
            require(package == (change.package_plan.before, local_package(change, self.sources[name])),
                    f'{name} 与已核对的发布内容不符，请重新盘点')
            ids[name] = package[0]['id']
        for key, group in required.items():
            if installing and key in self.facts['new_roles']:
                continue
            pending = self.facts['add_skills'].get(key, ()) if installing else ()
            require(published_skills_match(self.actors[key], [ids[name] for name in group if name not in pending]),
                    '原技能绑定偏离声明，不覆盖未知绑定')
        latest = self.client('skill', 'list')
        require(all(catalog_skill(self.client, catalog, name) == catalog_skill(self.client, latest, name)
                    for name in names), '角色依赖在核验期间变化')
        return ids

    def role(self, key, patch, skills):
        c, role = self.client, self.roles[key]
        policy = self.facts['policy_changes'].get(key, [])
        if key in self.facts['new_roles']:
            targets = {key: self.facts['new_roles'][key]}
            changes = {key: Change(key, role['name'], role['version'], action='新建', selected=True)}
            prepared = prepare_agents(c, self.roles, changes, (), targets)
            require(prepared[key][-1] == policy, f'{key} 本机技能策略变化，请重新盘点')
            require(not resolve_agent(c, c('agent', 'list', '--include-archived'), key, role),
                    f'{key} 已存在，请重新盘点')
            created = apply_agents(c, self.roles, changes, (), prepared, skills, targets)
            saved = resolve_agent(c, c('agent', 'list', '--include-archived'), key, role)
            require(saved and saved['id'] == created[key] and saved['runtime_id'] == targets[key]
                    and saved.get('enabled', True) is True and saved.get('runtime_mode') == 'local'
                    and saved.get('runtime_bound') and saved.get('visibility') == saved.get('permission_mode') == 'private'
                    and not saved.get('invocation_targets') and not saved.get('custom_env_key_count')
                    and not agent_differences(saved, key, role) and published_skills_match(saved, list(skills.values()))
                    and not runtime_policy(c, {}, role, saved), f'{key} 新建后回读不符，请核对原角色')
            self.ids[key] = saved['id']
        else:
            saved = update_role(c, key, role, self.actors[key], patch, policy)
            if key in self.facts['add_skills']:
                ids = [skills[name] for name in role['workspace_skills']]
                uid = saved['id']
                require(role_signature(c('agent', 'get', uid)) == role_signature(saved), f'{key} 挂载前角色已变化')
                c('agent', 'skills', 'set', uid, '--skill-ids=' + ','.join(ids), output=False)
                current = c('agent', 'get', uid)
                require(published_skills_match(current, ids)
                        and role_signature(current) == role_signature(dict(saved, skills=current['skills'])),
                        f'{key} 新增技能挂载回读不符')
                saved = current
        self.actors[key] = saved

    def verify_flow_input(self):
        self.check(full=True)
        self.package_ready()

    def general(self, flow, target):
        saved = switch_general(self.client, flow, target, self.verify_flow_input)
        self.flows[flow['id']] = saved
        self.check(full=True)
        for uid, proof in self.before.waits.items():
            if proof[0] == 'general' and self.before.cards[uid]['project_id'] in saved['project_ids']:
                verify_wait(self.client, self.client('issue', 'get', uid), saved)

    def engineering_flow(self, flow, spec, migration=None, rename=None):
        self.engineering_ready(spec)
        if migration:
            return switch_engineering(self, flow, spec, migration, rename)
        self.verify_flow_input()
        apply_workflow(self.client, self.ids, spec, flow, status_plan={}, verify_package=self.verify_flow_input)
        self.flows[flow['id']] = self.client('workflow', 'get', flow['id'])
        self.check(full=True)

    def prepare_fields(self):
        if not self.fields_attempted:
            self.fields_attempted = True
            apply_fields(self.client, self.facts['fields'])
        require(not plan_fields(self.client), '工程字段回读不符')

    def create_flow(self, spec):
        if spec['key'] == 'kit-engineering':
            self.engineering_ready(spec)
            self.prepare_fields()
        self.verify_flow_input()
        saved = apply_workflow(self.client, self.ids, spec, None, status_plan=self.facts['new_flows'][spec['key']])
        require(saved['id'] not in self.flows and saved.get('is_default') is False and saved.get('project_ids') == []
                and not any(s.get('route_by_instructions') or s.get('new_status') for s in saved['steps']),
                '新建工作流身份或项目关联异常')
        self.flows[saved['id']] = saved
        self.check(full=True)

    def team(self, row):
        self.engineering_ready()
        require(resolve_squad(self.client, self.squad) == row, '小队已变化')
        self.package_ready()
        if row is None:
            self.prepare_fields()
        apply_squad(self.client, self.ids, self.squad, row)
        verify_squad(self.client, self.squad, self.ids)

    def entry(self, project, plan):
        require(self.client('agent', 'get', self.ids[MAINTAINER])['status'] == 'idle', '本机入口在用')
        install_plan(self.client, project, plan)

    def execute(self, revision):
        snapshot = config_snapshot()
        for i, (label, function, args) in enumerate(self.steps):
            print(f'处理 {i + 1}/{len(self.steps)} · {label}', flush=True)
            count = len(self.errors)
            # 先读依赖，写前核对配置和适用的迁移范围，角色由 update_role 现查。
            if function == self.role:
                with stage(self.client, '核对角色依赖'):
                    skills = self.attempt(label, self.role_dependencies, args[0], installing=True)
                    args = (*args, skills)
            self.check(full=True)
            require(local_revision() == revision, '发布期间本地提交变化')
            check_config(snapshot)
            if len(self.errors) != count:
                continue
            if self.journal:
                self.journal.add(f'{i}-intent', dict(label=label, commit=revision))
            with stage(self.client, '写入与回读'):
                self.attempt(label, function, *args)
                self.check()
            if self.journal:
                self.journal.add(f'{i}-result', dict(label=label, verified=len(self.errors) == count,
                                                   receipts=digest(self.receipts), flows=digest(self.flows)))
            if len(self.errors) == count:
                self.changed += 1
                print('已回读 · ' + label, flush=True)

    def next_stage(self, revision, name):
        if not self.stepped:
            return
        require(not self.errors and self.changed == len(self.steps), '尚有未核实项，保留前态及回执')
        self.check(full=True)
        require(local_revision() == revision, '本地提交已变化，暂停验收')
        answer = read_selection(f'上一阶段已完成，继续{name}？[y/N] ')
        require(answer in ('y', 'yes'), '已停止，保留已完成的变更及回执，尚未完成全量验收')
        require(local_revision() == revision, '确认期间本地提交变化，暂停验收')
        self.check(full=True)

    def verify(self, revision):
        c = self.client
        self.routes = None if self.stepped else {}
        result = self.attempt('全量配置验收', verify_projects, c, SimpleNamespace(prepare=False, names=[]),
                              self.roles, self.engineering, self.versions, verify_squad=self.squad, routes=self.routes)
        if result == 0:
            with stage(c, '核对状态与归档关联'):
                self.attempt('独立状态与项目核对', system_state, self)
                if self.facts.get('delivery_migration'):
                    require(any(s['key'] == 'delivery' and not s.get('archived_at')
                                for s in self.facts['statuses'].values()), '升级后未找到 Delivery 列，请核对工程流程')
        if result != 0 or self.errors:
            self.attempt('发布范围', self.check, True)
            raise CommandError('未完成发布验收，保留实际回执。' + '、'.join(self.errors))
        require(local_revision() == revision, '配置验收期间本地提交变化')

    def needs_functional(self):
        # 只有纯普通技能包更新可跳过路由和隔离回放。未知动作保守验收。
        return any(fn != self.package or args[0] in (PLATFORM, REQUIREMENTS, SCOPE)
                   or args[0].startswith(('feitato-', 'feipi-multica-')) for _, fn, args in self.steps)

    def test(self, revision):
        keys = load_json(CONFIG / 'routes.json')['engineering']['handlers']
        self.attempt('归版与隔离', functional, self.client, self.projects, self.flows,
                     [self.ids[k] for k in keys], self.routes)
        if self.errors:
            self.attempt('发布范围', self.check, True)
        require(local_revision() == revision, '功能测试期间本地提交变化')
        require(not self.errors, '未完成功能验收，保留实际回执。' + '、'.join(self.errors))


def inspect_plan(client, roles, sources, versions, squad, engineering, *, started=None, check_projects_scope=None):
    snapshot = config_snapshot()
    active = getattr(client, 'progress', None)
    with (nullcontext(active) if active else Progress(started=started)) as progress:
        if client:
            client.progress = progress
        try:
            with progress.stage('读取工作区'):
                revision = local_revision()
                job = Rollout(client, roles, sources, versions, squad, engineering)
            job.planning = True
            try:
                job.plan()
            finally:
                job.planning = False
            if check_projects_scope and not job.errors:
                job.check_projects_scope = check_projects_scope
                check_projects_scope(job)
            require(local_revision() == revision, '盘点期间本地提交发生变化')
            check_config(snapshot)
        finally:
            if client:
                client.progress = active
    job.progress = progress
    key = report(job, revision)
    return job, revision, key


def rollout(client, roles, sources, versions, squad, engineering, *, started=None, preview=None,
            check_projects_scope=None):
    snapshot = config_snapshot()
    c = ReleaseClient(client)
    c.preview_packages = preview
    args = (c, roles, sources, versions, squad, engineering)
    timer = ApplyProgress(c, started)
    success = False
    try:
        with release_lock(client):
            with timer.phase(1):
                job, revision, key = inspect_plan(*args, check_projects_scope=check_projects_scope)
                timer.commit = revision
                require(key and not job.errors, '发布计划没有通过，未部署')
            restarts = len(job.facts.get('restarts', {}))
            if not job.steps and not restarts:
                print('盘点无差异，未写入，跳过部署和验收。', flush=True)
                success = True
                return 0
            with timer.phase(2):
                extra = f'，验收后重启 {restarts} 张原卡' if restarts else ''
                answer = read_selection(f'确认发布以上 {len(job.steps)} 项变更{extra}？[y 发布并验收 / 分步 发布后暂停 / N 取消] ')
                require(answer in ('y', 'yes', '分步'), '已取消发布，未写入')
                job.stepped = answer == '分步'
                require(local_revision() == revision, '确认期间本地提交变化，未部署')
                check_config(snapshot)
                job.confirm_selection()
                if check_projects_scope:
                    check_projects_scope(job)
                job.journal = Journal(job, revision, key)
                check_config(snapshot)
                job.execute(revision)
                job.next_stage(revision, '配置验收')
            with timer.phase(3):
                job.verify(revision)
                if restarts or job.needs_functional():
                    job.test(revision)
                job.check(full=True)
                require(local_revision() == revision, '验收期间本地提交变化')
                check_config(snapshot)
                if restarts:
                    restart_tasks(job)
        success = True
    finally:
        timer.finish(success)
    print(f'发布验收通过，本地提交 {revision}，本次完成 {job.changed} 批。')
    return 0
