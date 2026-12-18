"""在用项目单次发布。绑定、执行机和业务对象不是装配目标。"""
from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from lib.agents import agent_identity, description_with_release, encoded, resolve_agent, published_skills_match
from lib.bindings import declarations, digest, require
from lib.cli import CommandError
from lib.config import CONFIG, MAINTAINER, load_json
from lib.device import engineering_steps
from lib.engineering_check import READ_ERRORS
from lib.local_project import local_plan, install_plan
from lib.maintenance import release_lock
from lib.maintenance_recovery import ACTIVE
from lib.maintenance_release import index, pinned, scope_pin, validate_flow
from lib.plan import Change
from lib.projects import projects as verify_projects
from lib.release_state import ReleaseClient, check_scope, functional, parallel, window
from lib.release_verify import agent_differences, verify_squad
from lib.skills import (KIT, PLATFORM, REQUIREMENTS, SCOPE, TransferCheck, apply_skills, catalog_skill,
                        check_platform_package, local_package, plan_skill, read_package, skill_receipts)
from lib.squads import apply_squad, resolve_squad, squad_identity
from lib.workflow import (apply_workflow, check_projects, last_description_line, resolve_workflow,
                          step_settings, workflow_description, workflow_marker, workflow_steps, workflow_version)

# 在途运行只允许版本行变化或经独立复核的等价操作包修订。不可用版本号替代完整清单。
LIVE_PLATFORM = ('06d0d60188919cac37dd8599a0fb700a53f63c00919f9dc26ea2a7ac06a8b613',
                 'acaa51a21f31db97117b3551c6f66cc8035da0531075abe801f66fd20cd62f49')


def main_revision():
    def git(*args):
        return subprocess.run(['git', '-C', str(KIT), *args], check=True, capture_output=True,
                              text=True, timeout=45).stdout.strip()
    commit = git('rev-parse', 'HEAD')
    require(git('branch', '--show-current') == 'main' and not git('status', '--porcelain')
            and git('ls-remote', 'origin', 'refs/heads/main').split() == [commit, 'refs/heads/main'],
            '生产装配须从与 origin/main 相同的干净主干执行')
    return commit


def compatible(name, before, after):
    if name == PLATFORM and (digest(before), digest(after)) == LIVE_PLATFORM:
        return True
    def normalized(files):
        import re
        path = 'agents/openai.yaml'
        return {**files, path: re.sub(r'^version:[ \t]*[0-9]+[ \t]*$', 'version:', files[path], flags=re.M)}
    return normalized(before) == normalized(after)


def plan_package(client, rows, name, source, version, state):
    # 逐包从 Cloud 取件。第一次比对不使用时间戳缓存。
    change = Change(name, name, version)
    fresh = dict(state, skills={} if name != SCOPE else state['skills'])
    plan_skill(client, rows, change, source, fresh, name == PLATFORM)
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
    require(identity == key and version and version <= role['version'] and row.get('runtime_bound')
            and not row.get('archived_at') and row.get('status') != 'disabled', f'{key} 角色不可升级')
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
              'runtime_mode', 'disabled_runtime_skills', 'skills', 'max_concurrent_tasks', 'permission_mode',
              'custom_args', 'custom_env_key_count', 'visibility', 'invocation_targets', 'conversation_starters',
              'archived_at')
    return {key: row.get(key) for key in fields}


def update_role(client, key, role, prior, patch, snapshot):
    uid = prior['id']
    current = client('agent', 'get', uid)
    require(role_signature(current) == role_signature(prior) and current['updated_at'] == prior['updated_at']
            and role_patch(key, role, current) == patch, f'{key} 发布前发生变化')
    tasks = client('agent', 'tasks', uid, '--limit', '200')
    running = {r['id'] for r in tasks if r['status'] in ACTIVE}
    known = {rid for runs, _ in snapshot.states.values() for rid, r in runs.items() if r['agent_id'] == uid}
    require(all(r['workspace_id'] == client.workspace and r['agent_id'] == uid for r in tasks)
            and running == known and all(r['status'] == 'running' for r in tasks if r['id'] in running)
            and len(running) <= role.get('max_concurrent_tasks', current['max_concurrent_tasks']),
            f'{key} 存在未核实执行或新并发上限不足')
    flags = [arg for k, value in patch.items() for arg in ('--' + k.replace('_', '-'), encoded(value))]
    client('agent', 'update', uid, *flags, output=False)
    saved = client('agent', 'get', uid)
    require(role_signature(saved) == role_signature({**prior, **patch})
            and not agent_differences(saved, key, role), f'{key} 发布回读不符，请查回原对象')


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
    markers = snapshot.markers(flow)
    require(not snapshot.running(flow['project_ids']), 'General 有执行中任务，保留原流程')
    for uid, proof in snapshot.waits.items():
        if snapshot.cards[uid]['project_id'] in flow['project_ids']:
            require(proof[0] == 'general', 'General 有未核实的等待，保留原流程')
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
    def __init__(self, client, roles, sources, versions, squad, engineering):
        self.client, self.roles, self.sources, self.versions = client, roles, sources, versions
        self.squad, self.engineering = squad, engineering
        self.projects = index(client, client('project', 'list'))
        require(self.projects, '没有可核实的在用项目')
        self.flows = index(client, client('workflow', 'list'))
        self.agents = client('agent', 'list', '--include-archived')
        self.path, self.receipts = skill_receipts(client)
        self.packages, self.actors, self.ids = {}, {}, {}
        self.steps, self.errors = [], []
        self.changed = 0
        self.before = None

    def attempt(self, label, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except READ_ERRORS + (IndexError,) as error:
            self.errors.append(label)
            print(f'受阻 · {label} · {error}', flush=True)

    def add(self, label, fn, *args):
        self.steps.append((label, fn, args))
        print('计划 · ' + label, flush=True)

    def plan(self):
        c = self.client
        print(f'盘点 {len(self.projects)} 个在用项目，逐文件比较 {len(self.sources)} 个工作区包。', flush=True)
        catalog = c('skill', 'list')
        require(not self.receipts['pending'].keys() - self.sources.keys(), '有未知包的导入结果待核实')
        for name in sorted(self.sources, key=lambda k: (k != PLATFORM, k)):
            change = self.attempt(name, plan_package, c, catalog, name, self.sources[name],
                                  self.versions[name], self.receipts)
            if change:
                self.packages[name] = change
                if change.selected:
                    self.add(f'{change.action} {name} {change.version_label()} · {change.package_plan.target[:12]}',
                             self.package, name)
        for key, role in self.roles.items():
            row = self.attempt(key, resolve_agent, c, self.agents, key, role)
            if row:
                self.actors[key], self.ids[key] = row, row['id']
                patch = self.attempt(key, role_patch, key, role, row)
                if patch:
                    self.add(f'{key} v{role["version"]} · {", ".join(patch)}', self.role, key, patch)
            else:
                self.errors.append(key)
                print(f'受阻 · {key} 需要核实原角色，未创建或重绑')
        print('核对原卡、运行中的任务、调度和等待原帖。', flush=True)
        self.before = self.attempt('执行与等待', window, c, self.flows)
        if self.before:
            for spec in [declarations()[1], self.engineering]:
                self.attempt(spec['name'], self.flow_plan, spec)
            self.attempt(self.squad['name'], self.squad_plan)
        daemon = c('daemon', 'status')['daemon_id']
        for pid, project in self.projects.items():
            self.attempt(project['title'], self.project_plan, pid, project, daemon)
        print(f'共 {len(self.steps)} 批变更，{len(self.errors)} 项待核实。', flush=True)

    def project_plan(self, pid, project, daemon):
        flow = self.flows[project['workflow_id']]
        binding = self.client('project', 'workflow', 'get', pid)
        require(not binding['uses_default'] and binding['project_id'] == pid and binding['workflow'] == flow
                and pid in flow['project_ids'], '项目未明确关联原流程')
        if last_description_line(flow) == '[workbench workflow key: kit-general]':
            if project.get('lead_id') == self.ids.get(MAINTAINER) and MAINTAINER in self.ids:
                require(project['lead_type'] == 'agent', '本机项目负责人不符')
                resources = self.client('project', 'resource', 'list', pid)
                plan = local_plan(self.client, project, resources, daemon)
                if plan.difference():
                    self.add(f'{project["title"]} · 本机入口 {plan.difference()}', self.entry, project, plan)
        else:
            require(last_description_line(flow).startswith('[workbench workflow key: kit-engineering'),
                    '未纳入受管流程，不修改现有绑定')

    def flow_plan(self, spec):
        flow = resolve_workflow(self.client, spec, list(self.flows.values()))
        require(flow and workflow_version(flow) and workflow_version(flow) <= spec['version'],
                '工作流缺失、未登记或版本更新')
        check_projects(flow, list(self.flows.values()))
        if spec['key'] == 'kit-general':
            target = general_target(flow, spec, self.before)
            if target != flow:
                self.add(f'General v{spec["version"]} · {len(self.before.markers(flow))} 条原帖',
                         self.general, flow, target)
        else:
            expected = deepcopy(spec)
            engineering_steps(self.client, expected)
            steps = workflow_steps(expected, self.ids)
            if workflow_version(flow) != spec['version']:
                require([s[:3] + s[4:] for s in step_settings(steps)] ==
                        [s[:3] + s[4:] for s in step_settings(flow['steps'])],
                        '工程路由或状态变更需要专项迁移')
                self.add(f'{spec["name"]} v{spec["version"]}', self.engineering_flow, flow, expected)
            else:
                require(step_settings(steps) == step_settings(flow['steps']), '工程同版步骤有现场差异')

    def squad_plan(self):
        row = resolve_squad(self.client, self.squad)
        key, version = squad_identity(row or {})
        require(row and key == self.squad['key'] and version and version <= self.squad['version'],
                '工程小队身份或版本不符')
        if version != self.squad['version']:
            self.add(f'{self.squad["name"]} v{self.squad["version"]}', self.team, row)
        else:
            verify_squad(self.client, self.squad, self.ids)

    def check(self, full=False):
        c = self.client
        require(self.before, '没有可信的运行快照')
        check_scope(c, self.projects, self.flows)
        if full:
            require(window(c, self.flows) == self.before, '原卡、任务、等待或调度变化')
        else:
            self.before.recheck(c)

    def package_ready(self):
        change = self.packages[PLATFORM]
        require(change.action == '跳过' and change.installed == change.version, '操作包依赖尚未就位')
        check_platform_package(self.client, change, self.sources[PLATFORM], change.package_plan.before)

    def package(self, name):
        c = self.client
        ch = self.packages[name]
        source = self.sources[name]
        plan = ch.package_plan
        require(skill_receipts(c) == (self.path, self.receipts), '包回执发生变化')
        if ch.current and ch.action != '查回':
            receipt, old = read_package(c, ch.current)
            new = local_package(ch, source)
            require(receipt == plan.before and not old.keys() - new.keys(), '线上有其他修改或独有文件')
            if any(any(state) for state in self.before.states.values()) or self.before.waits:
                bound = any(s['id'] == receipt['id'] for row in self.agents if not row.get('archived_at')
                            for s in row['skills'])
                require(not bound or compatible(name, old, new), '在途任务或等待尚未证明兼容，保留原包')
        transfer = None
        if name == PLATFORM:
            self.check(full=True)

            def verify(receipt):
                self.check(full=True)
                check_platform_package(c, ch, source, receipt)

            transfer = TransferCheck(digest([vars(self.before), self.flows, plan.target]), verify)
        from lib.maintenance_delivery import admin_publication
        with admin_publication(c) if name == REQUIREMENTS else nullcontext():
            confirmed = apply_skills(c, {name: ch}, {name: source}, self.path, self.receipts, transfer=transfer)
        fresh = plan_package(c, c('skill', 'list'), name, source, ch.version, self.receipts)
        require(not fresh.selected and fresh.package_plan.before == confirmed[name], '包回读不符')
        self.packages[name] = fresh

    def role(self, key, patch):
        role = self.roles[key]
        prior = self.actors[key]
        catalog = self.client('skill', 'list')
        names = role['workspace_skills']
        rows = [catalog_skill(self.client, catalog, name) for name in names]
        require(all(rows), '角色依赖缺失')
        packages = parallel(lambda row: read_package(self.client, row), rows)
        ids = []
        for name, package in zip(names, packages):
            change = self.packages[name]
            require(change.action == '跳过' and change.installed == change.version
                    and package == (change.package_plan.before, local_package(change, self.sources[name])),
                    f'{name} 角色依赖未就位')
            ids.append(package[0]['id'])
        require(published_skills_match(prior, ids), '原技能绑定偏离声明，不覆盖未知绑定')
        latest = self.client('skill', 'list')
        require(all(catalog_skill(self.client, catalog, name) == catalog_skill(self.client, latest, name)
                    for name in role['workspace_skills']),
                '角色依赖在核验期间变化')
        self.before.recheck(self.client)
        update_role(self.client, key, role, prior, patch, self.before)

    def verify_flow_input(self):
        self.check(full=True)
        self.package_ready()

    def general(self, flow, target):
        self.flows[flow['id']] = switch_general(self.client, flow, target, self.verify_flow_input)
        self.check(full=True)

    def engineering_flow(self, flow, spec):
        self.verify_flow_input()
        apply_workflow(self.client, self.ids, spec, flow, status_plan={}, verify_package=self.verify_flow_input)
        self.flows[flow['id']] = self.client('workflow', 'get', flow['id'])
        self.check(full=True)

    def team(self, row):
        require(not any(runs for runs, _ in self.before.states.values())
                and resolve_squad(self.client, self.squad) == row, '小队在途或已变化')
        self.package_ready()
        apply_squad(self.client, self.ids, self.squad, row)
        verify_squad(self.client, self.squad, self.ids)

    def entry(self, project, plan):
        require(not self.before.running([project['id']]) and
                self.client('agent', 'get', self.ids[MAINTAINER])['status'] == 'idle', '本机入口在用')
        install_plan(self.client, project, plan)

    def execute(self, revision):
        for label, function, args in self.steps:
            if not self.before:
                break
            self.check()
            require(main_revision() == revision, '发布期间主干变化')
            print('处理 · ' + label, flush=True)
            count = len(self.errors)
            self.attempt(label, function, *args)
            self.check()
            if len(self.errors) == count:
                self.changed += 1
                print('已回读 · ' + label, flush=True)

    def verify(self, revision):
        c = self.client
        result = self.attempt('全量配置验收', verify_projects, c, SimpleNamespace(prepare=False, names=[]),
                              self.roles, self.engineering, self.versions, verify_squad=self.squad)
        if result == 0:
            keys = load_json(CONFIG / 'routes.json')['engineering']['handlers']
            self.attempt('归版与隔离', functional, c, self.projects, self.flows, [self.ids[k] for k in keys])
        self.attempt('在途任务与原卡', self.check, True)
        require(main_revision() == revision, '验收期间主干变化')
        require(result == 0 and not self.errors, '未完成发布验收，保留实际回执。' + '、'.join(self.errors))
        print(f'全量发布验收通过，本次完成 {self.changed} 批变更，原卡、执行和调度均未改变。')


def rollout(client, roles, sources, versions, squad, engineering, *, preview=False):
    with nullcontext() if preview else release_lock(client):
        revision = None if preview else main_revision()
        job = Rollout(ReleaseClient(client), roles, sources, versions, squad, engineering)
        job.plan()
        if preview:
            require(not job.errors, '预览发现未核实项')
            return 0
        job.execute(revision)
        job.verify(revision)
        return 0
