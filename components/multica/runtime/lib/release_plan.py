"""只读发布计划的证据、变更前态和分步执行回执。"""
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from tempfile import mkdtemp

from lib.agents import published_skills_match, runtime_skill_changes
from lib.bindings import declarations, digest, load_state, require
from lib.engineering_check import engineering_tag, project_devices, runtime_problem
from lib.maintenance_release import index
from lib.projects import check_operators, maintenance_route
from lib.release_state import general_wait, project_identity
from lib.skills import PLATFORM, read_package
from lib.squads import resolve_squad, squad_members
from lib.workflow import last_description_line, workflow_version

STATES = {'backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'delivery', 'done', 'cancelled'}


def system_state(job):
    c = job.client
    rows = c('issue-status', 'list', '--include-archived')
    active = [r for r in rows if not r.get('archived_at')]
    require({r['key'] for r in active} == STATES and len(active) == len(STATES)
            and all(r['category'] == r['key'] if r['key'] != 'delivery'
                    else r['category'] in ('started', 'in_progress') and r['name'] == 'Delivery' for r in active),
            '状态目录不符，有重复、未核实或缺失的状态')
    require(all(s['status_key'] in STATES for f in job.flows.values() for s in f['steps']),
            '流程仍引用未启用状态')
    require(not check_operators(job.projects, job.live_agents, job.flows, load_state(c).get('projects')),
            '独立运维角色的项目保护关系异常')
    archived = index(c, c('project', 'list', '--archived'))
    require(not set(archived).intersection(job.projects), '归档范围与在用范围重叠')
    job.facts['archive'] = project_identity(archived)
    # issue-status list 由本次 CLI 工作区限定，0.15 的原生行没有 workspace_id。
    require(len({r['id'] for r in rows}) == len(rows) and all(
        r.get('workspace_id', c.workspace) == c.workspace for r in rows), '状态重复或跨工作区')
    job.facts['statuses'] = {r['id']: r for r in rows}
    squad = resolve_squad(c, job.squad)
    members = squad_members(c, squad['id'])
    job.facts['squad'] = [squad, sorted(members.items())]


def shared_roles(job):
    checks = job.checks
    devices, runtimes, catalog = checks.inventory
    policies = {}
    for key, role in job.roles.items():
        agent = job.actors[key]
        require(agent['visibility'] == agent['permission_mode'] == 'private'
                and not agent.get('invocation_targets') and not agent.get('custom_env_key_count'),
                f'{key} 权限或调用范围不符')
        require(not runtime_problem(agent, runtimes, devices, '', set()), f'{key} 执行机异常')
        rid = agent['runtime_id']
        if rid not in policies:
            policies[rid] = job.client.for_runtime(rid).runtime_skills(rid)
        require(not runtime_skill_changes(role, agent, rid, policies[rid]), f'{key} 本机技能策略不符')
        ids = [job.packages[name].current['id'] for name in role['workspace_skills']]
        require(published_skills_match(agent, ids) and all(
            catalog[uid]['name'] == name for uid, name in zip(ids, role['workspace_skills'])),
            f'{key} 技能绑定或启用状态不符')
    job.facts['runtimes'] = {rid: {k: runtimes[rid].get(k) for k in
                                  ('id', 'daemon_id', 'provider', 'runtime_mode', 'status')} for rid in policies}
    job.facts['policy'] = {rid: digest(sorted(digest(s) for s in rows)) for rid, rows in policies.items()}


def project_state(job, project, flow):
    """计划阶段核实当前版本的路由，目标步骤由 flow_plan 独立比对。"""
    pid = project['id']
    if last_description_line(flow) == '[workbench workflow key: kit-general]':
        templates, definition = declarations()
        if workflow_version(flow) == 1:
            from copy import deepcopy
            definition = deepcopy(definition)
            definition['version'] = 1
            definition['steps'][1]['instructions'] = definition['steps'][1]['instructions'].removesuffix(
                general_wait.ADDITION)
        sid = job.packages[PLATFORM].current['id']
        role, _ = maintenance_route(job.client, project, flow, job.live_agents, job.checks,
                                    templates, definition, (sid, ''))
        require(role, '未确认 General 负责人')
    else:
        tag = engineering_tag(flow, job.engineering)
        require(tag is not None, '未受管的流程')
        if tag:
            require(job.checks.row(project, flow, job.live_agents, tag)[-1] == '一致', '独立设备流程不一致')
        else:
            devices = project_devices(job.client, project)
            local, runtimes, _ = job.checks.inventory
            for step in flow['steps']:
                handler = step.get('handler') or {}
                if handler.get('type') == 'agent':
                    require(not runtime_problem(job.live_agents[handler['id']], runtimes, local, '', devices),
                            '项目资源与执行机不一致')
    resources = job.client('project', 'resource', 'list', pid)
    job.facts['resources'][pid] = digest(index(job.client, resources))
    return resources


def entry_signature(plan):
    def identity(content):
        return sha256(content).hexdigest()
    return [plan.version, plan.resource_id, identity(plan.content),
            [identity(plan.current[0]), plan.current[1]] if plan.current else None]


def plan_identity(job, commit):
    return digest([job.client.server, job.client.workspace, commit, project_identity(job.projects),
                   job.flows, job.facts, asdict(job.before), job.receipts,
                   {k: asdict(v.package_plan) for k, v in job.packages.items()},
                   [label for label, _, _ in job.steps]])


def report(job, commit, final=False):
    require(job.before and not job.errors, '未核实或受阻项未清零。' + '、'.join(job.errors))
    created = sum(ch.action == '新建' for ch in job.packages.values())
    updated = len(job.steps) - created
    key = plan_identity(job, commit)
    runs = sum(len(r) for r, _ in job.before.states.values())
    wakes = sum(len(w) for _, w in job.before.states.values())
    print(f'主干 {commit} · 计划 {key}')
    print(f'范围 {len(job.projects)} 个在用项目、{len(job.facts["archive"])} 个归档项目仅核对关联、'
          f'{len(job.live_agents)} 个角色、{len(job.packages)} 个包、{len(job.facts["entries"])} 个本机入口。')
    print(f'保护 {runs} 个执行、{wakes} 条唤醒、{len(job.before.waits)} 条未消费等待。')
    for uid, (running, rules) in job.before.states.items():
        for rid in running:
            print(f'保留工单 {uid} 原运行 {rid}')
        for wid, rule in rules.items():
            print(f'保留唤醒 {wid} · {rule.get("next_fire_at") or rule["kind"]}')
    print(f'新增 {created}，更新 {updated}，删除 0，状态迁移 0，未核实 0，阻断 0。', flush=True)
    require(not final or not job.steps, '最终复盘仍有差异')
    return key


class Journal:
    """只在真实变更批次创建独立、私有的前态目录。不会读它来授权写入。"""
    def __init__(self, job, commit, key):
        folder = job.client.config_path.parent
        self.root = Path(mkdtemp(prefix='multica-release-', dir=folder))
        self.add('before', dict(workspace=job.client.workspace, commit=commit, plan=key, flows=job.flows,
                                facts=job.facts, receipts=job.receipts, protection=digest(asdict(job.before)),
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
