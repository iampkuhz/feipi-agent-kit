"""只读发布计划的证据、变更前态和分步执行回执。"""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from tempfile import mkdtemp

from lib.agents import published_skills_match, runtime_skill_changes
from lib.bindings import declarations, digest, load_state, require
from lib.cli import CommandError
from lib.engineering_check import engineering_tag, project_devices, runtime_problem
from lib.maintenance_release import index
from lib.projects import check_operators, maintenance_route
from lib.release_display import color, display, findings
from lib.release_migration import OLD
from lib.release_state import general_wait, parallel, project_identity
from lib.skills import PLATFORM, read_package
from lib.squads import resolve_squad, squad_members
from lib.workflow import last_description_line, workflow_marker, workflow_version

STATES = {'backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'delivery', 'done', 'cancelled'}


def check_statuses(rows, *, creating_engineering=False):
    active = [r for r in rows if not r.get('archived_at')]
    counts = Counter(r['key'] for r in active)
    missing = sorted(STATES - counts.keys() - ({'delivery'} if creating_engineering or OLD in counts else set()))
    duplicates = sorted(k for k, count in counts.items() if count > 1)
    extra = sorted(counts.keys() - STATES - {OLD}) if missing else []
    mismatched = []
    for row in active:
        key, category = row['key'], row['category']
        if key == 'delivery':
            if category not in ('started', 'in_progress') or row['name'] != 'Delivery' or row.get('is_system'):
                mismatched.append(f"delivery/{row['name']}/{category}")
        elif key in STATES and category != key:
            mismatched.append(f'{key}/{category}')
    problems = [f"{label} {', '.join(keys)}" for label, keys in (
        ('缺少', missing), ('重复', duplicates), ('其他列', extra), ('名称或类别不符', mismatched)) if keys]
    require(not problems, '请在工作区设置核对工单状态。' + '，'.join(problems))


def system_state(job):
    c = job.client
    rows, archive, squad = parallel(lambda read: read(), [
        lambda: c('issue-status', 'list', '--include-archived'),
        lambda: c('project', 'list', '--archived'),
        lambda: resolve_squad(c, job.squad)])
    members = squad_members(c, squad['id']) if squad else {}
    creating = not any(last_description_line(flow) == workflow_marker(job.engineering)
                       for flow in job.flows.values())
    check_statuses(rows, creating_engineering=creating)
    active = {r['key'] for r in rows if not r.get('archived_at')}
    require(all(s['status_key'] in active for f in job.flows.values() for s in f['steps']),
            '流程仍引用未启用状态')
    require(not check_operators(c, job.projects, job.live_agents, job.flows, load_state(c).get('projects')),
            '独立运维角色的项目保护关系异常')
    archived = index(c, archive)
    require(not set(archived).intersection(job.projects), '归档范围与在用范围重叠')
    job.facts['archive'] = project_identity(archived)
    # issue-status list 由本次 CLI 工作区限定，0.15 的原生行没有 workspace_id。
    require(len({r['id'] for r in rows}) == len(rows) and all(
        r.get('workspace_id', c.workspace) == c.workspace for r in rows), '状态重复或跨工作区')
    job.facts['statuses'] = {r['id']: r for r in rows}
    job.facts['squad'] = [squad, sorted(members.items())]


def runtime_policy(client, policies, role, agent):
    rid = agent['runtime_id']
    if rid not in policies:
        policies[rid] = client.for_runtime(rid).runtime_skills(rid)
    return runtime_skill_changes(role, agent, rid, policies[rid])


def new_role_runtime(client, runtimes, devices):
    candidates = {rid for connection in client.connections for rid in connection.runtime_ids
                  if rid in runtimes and runtimes[rid].get('daemon_id') == connection.daemon_id
                  and not runtime_problem(dict(runtime_id=rid, runtime_mode='local', runtime_bound=True),
                                          runtimes, devices, '', set())}
    require(candidates, '新建角色没有可用的本机 Codex 执行机，请核对设备和工作区连接')
    require(len(candidates) == 1, '有多个可用的本机 Codex 执行机，请在 apply 中指定新角色的执行机')
    return next(iter(candidates))


def writing_plan(job, key, agent, installed):
    from lib.feitato import writing_receipt
    from lib.writing_upgrade import LEGACY_BY_ROLE, plan_writing_upgrade
    old = {n: job.receipts['skills'].get(n) for n in LEGACY_BY_ROLE[key]}
    observed = {n: writing_receipt(job.client, n, receipt) for n, receipt in old.items()}
    return plan_writing_upgrade(key, agent, installed, old, observed)


def shared_roles(job):
    from lib.writing_upgrade import LEGACY_BY_ROLE
    migrations = job.facts['writing'] = {}
    checks = job.checks
    devices, runtimes, catalog = checks.inventory
    policies = {}
    changes = job.facts['policy_changes'] = {}
    additions = job.facts['add_skills'] = {}
    new = job.facts['new_roles'] = {}
    target = None
    for key, role in job.roles.items():
        agent = job.actors.get(key)
        if not agent and key in job.errors:
            continue
        installed, missing = {}, []
        for name in role['workspace_skills']:
            change = job.packages.get(name)
            require(change, f'{key} 依赖的 {name} 未通过盘点')
            if change.current:
                installed[name] = change.current['id']
            else:
                require(change.action == '新建' and change.selected, f'{key} 缺少可安装的 {name}')
                missing.append(name)
        if agent:
            require(agent.get('visibility') == agent.get('permission_mode') == 'private'
                    and not agent.get('invocation_targets') and not agent.get('custom_env_key_count'),
                    f'{key} 权限或调用范围不符')
            problem = runtime_problem(agent, runtimes, devices, '', set())
            require(not problem, f'{key} 执行机异常，{problem}')
            matches = published_skills_match(agent, list(installed.values()))
            if not matches and not missing and key in LEGACY_BY_ROLE:
                plan = writing_plan(job, key, agent, installed)
                if plan:
                    migrations[key] = dict(plan.replaced)
            require((matches or key in migrations) and all(
                catalog[uid]['name'] == name for name, uid in installed.items()),
                f'{key} 技能绑定或启用状态不符')
            if missing:
                additions[key] = missing
            pending = runtime_policy(job.client, policies, role, agent)
        else:
            target = target or new_role_runtime(job.client, runtimes, devices)
            new[key] = target
            pending = runtime_policy(job.client, policies, role, dict(runtime_id=target))
            require(all(s.get('provider') == role['provider'] and s.get('can_disable') is True
                        for s in policies[target]), f'{key} 无法设置本机 Skill 策略')
        if pending:
            changes[key] = pending
    job.facts['runtimes'] = {rid: {k: runtimes[rid].get(k) for k in
                                  ('id', 'daemon_id', 'provider', 'runtime_mode', 'status')} for rid in policies}
    job.facts['policy'] = {rid: digest(sorted(digest(s) for s in rows)) for rid, rows in policies.items()}


def project_state(job, project, flow, resources):
    """用已核准的角色差异核对发布后的项目路由。身份和资源始终取自现场。"""
    pid = project['id']
    require(isinstance(resources, list), '项目资源应为列表')
    if last_description_line(flow) == '[workbench workflow key: kit-general]':
        templates, definition = declarations()
        if workflow_version(flow) == 1:
            from copy import deepcopy
            definition = deepcopy(definition)
            definition['version'] = 1
            definition['steps'][1]['instructions'] = definition['steps'][1]['instructions'].removesuffix(
                general_wait.ADDITION)
        require(PLATFORM in job.packages, '未取得平台操作包计划')
        sid = (job.packages[PLATFORM].current or {}).get('id')
        agents = job.live_agents.copy()
        additions = ()
        for key, change in job.role_changes.items():
            uid = job.ids[key]
            if uid == project.get('lead_id'):
                agents[uid] = dict(agents[uid], **change)
                # 路由预检只用新增包名。写入时由角色批次取得真实 ID 并回读。
                additions = job.facts.get('add_skills', {}).get(key, ())
                if additions:
                    agents[uid]['skills'] = agents[uid]['skills'] + [dict(name=n, enabled=True) for n in additions]
        require(sid or PLATFORM in additions, '未取得负责人已挂载或同批新增的平台操作包')
        role, local = maintenance_route(job.client, project, flow, agents, job.checks,
                                        templates, definition, (sid, ''), resources=resources)
        require(role, '未确认 General 负责人')
        if role == 'Feitato' and local:
            from lib.local_project import local_plan
            require(not local_plan(job.client, project, *local).difference(),
                    '受保护副本入口与当前 Kit 不同，请先在执行机核对')
    else:
        tag = engineering_tag(flow, job.engineering)
        require(tag is not None, '未受管的流程')
        if tag:
            result = job.checks.row(project, flow, job.live_agents, tag, resources=resources)
            require(result[-1] == '一致', '独立设备流程不一致')
        else:
            devices = project_devices(job.client, project, resources)
            local, runtimes, _ = job.checks.inventory
            for step in flow['steps']:
                handler = step.get('handler') or {}
                if handler.get('type') == 'agent':
                    require(handler.get('id') in job.live_agents, '原工程流程的接手人不可用，请先核对原指派')
                    problem = runtime_problem(job.live_agents[handler['id']], runtimes, local, '', devices)
                    require(not problem, f'项目资源与执行机不一致，{problem}')
    job.facts['resources'][pid] = digest(index(job.client, resources))


def entry_signature(plan):
    def identity(content):
        return sha256(content).hexdigest()
    return [plan.version, plan.resource_id, identity(plan.content),
            [identity(plan.current[0]), plan.current[1]] if plan.current else None]


def plan_identity(job, commit):
    return digest([job.client.server, job.client.workspace, commit, project_identity(job.projects),
                   job.flows, job.facts, asdict(job.before) if job.before else None, job.receipts,
                   {k: asdict(v.package_plan) for k, v in job.packages.items()},
                   [label for label, _, _ in job.steps]])


def report(job, commit):
    findings(job)
    if job.errors:
        if job.steps:
            print(color('\n【非阻断】已发现的部分差异（全量核对未完成，尚未应用）', 36))
            for label, _, _ in job.steps:
                print(f'  · {label}')
        raise CommandError('请只处理标为「阻断」的项目，再运行 ./workbench multica apply' if getattr(job, 'issues', [])
                           else '未完成检查 · ' + '、'.join(job.errors))
    key = plan_identity(job, commit)
    display(job, commit, key)
    return key


class Journal:
    """只在真实变更批次创建独立、私有的前态目录。不会读它来授权写入。"""
    def __init__(self, job, commit, key):
        folder = job.client.config_path.parent
        self.root = Path(mkdtemp(prefix='multica-release-', dir=folder))
        self.add('before', dict(workspace=job.client.workspace, commit=commit, plan=key, flows=job.flows,
                                facts=job.facts, receipts=job.receipts, protection=digest(asdict(job.before)) if job.before else None,
                                actions=[label for label, _, _ in job.steps]))
        for name, change in job.packages.items():
            if change.selected and change.current:
                receipt, files = read_package(job.client, change.current)
                require(receipt == change.package_plan.before, '保存前态时技能已变化')
                self.add('package-' + name, files)
        for _, fn, args in job.steps:
            if fn == job.entry and args[1].current:
                (self.root / ('entry-' + args[0]['id'])).write_bytes(args[1].current[0])
        print(f'前态和回执目录 {self.root}', flush=True)

    def add(self, name, data):
        with (self.root / (name + '.json')).open('x', encoding='utf-8') as handle:
            json.dump(data, handle, sort_keys=True, ensure_ascii=False)
