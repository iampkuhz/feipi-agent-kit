"""同一 General 扩展到运维、日常和资讯。只从当前已复核的发布批次取项目。"""
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from lib.agents import agent_identity, resolve_agent
from lib.bindings import (OPERATOR, SKILL, agent_fields, declarations, identity, load_state,
                          render, require, state_file)
from lib.config import CONFIG, agent_configs, load_json
from lib.maintenance_recovery import WATCH, fingerprint
from lib.maintenance_release import (definition, index, issues, manifest, migration_source, scope_pin,
                                     validate_flow, validate_proofs, verify_checkout)
from lib.workflow import resolve_workflow

ROUTES = load_json(CONFIG / 'routes.json')


def executor(client, project, agent, resources, kind):
    route = ROUTES[kind]
    key = route['role']
    spec = agent_configs('codex')[key]
    require(project['visibility'] == route['visibility'] and project.get('lead_id') in (None, agent['id'])
            and not project.get('archived_at') and not agent.get('archived_at')
            and agent['permission_mode'] == agent['visibility'] == 'private'
            and agent['runtime_bound'] and agent['runtime_mode'] == 'local'
            and not agent.get('invocation_targets') and not agent.get('custom_env_key_count')
            and agent_identity(agent) == (key, spec['version']) and agent['name'] == spec['name']
            and agent['instructions'] == spec['instructions']
            and sorted(s['name'] for s in agent['skills'] if s['enabled']) == sorted(spec['workspace_skills']),
            '通用执行者身份、权限或能力不符')
    runtime = index(client, client('runtime', 'list'))[agent['runtime_id']]
    require(runtime['status'] == 'online' and runtime['provider'] == 'codex'
            and [r['resource_type'] for r in resources] == ([route['resource']] if route['resource'] else [])
            and all(r['workspace_id'] == client.workspace and r['project_id'] == project['id']
                    and r['resource_ref']['execution_mode'] == route['mode']
                    and r['resource_ref']['daemon_id'] == runtime['daemon_id'] for r in resources),
            '通用执行者资源不匹配')


def operator(client, project, agent, resources, *, prepare=False):
    pid = project['id']
    role = declarations()[0][OPERATOR]
    pin = identity(project, agent, resources, role)
    if not hasattr(client, 'config_path'):
        prefix = role['instructions'].format(title=project['title'], role=role['name'],
                                             project_id=pid, policy=role['scope'])
        require(not prepare and agent_identity(agent) == (f'{OPERATOR}-{pid}', role['version'])
                and [s['name'] for s in agent['skills']] == [SKILL]
                and agent['instructions'].startswith(prefix + '\n\n'), '当前任务运维角色不符')
        return
    state = load_state(client)
    item = state['projects'][pid]
    require(item['role'] == OPERATOR and not item.get('pending')
            and all(item[k] == v for k, v in pin.items()) and [s['name'] for s in agent['skills']] == [SKILL]
            and agent_identity(agent)[0] == f'{OPERATOR}-{pid}', '运维身份已变化')
    desired = render(pid, item, role, agent['skills'][0]['id'])
    require(agent_fields(agent) in (item['installed'], desired), '运维指令漂移')
    if prepare:
        return state, desired
    require(agent_fields(agent) == item['installed'] == desired, '运维指令待更新')


def automation(client, pid, aid, kind):
    spec = load_json(CONFIG / 'automations.json').get(kind)
    snapshot = client('autopilot', 'list')
    rows = snapshot['autopilots']
    relevant = [r for r in rows if r.get('project_id') == pid]
    require(len(rows) == snapshot['total'] and len(relevant) == int(bool(spec)), '计划任务数量变化')
    if not relevant:
        return None
    row, = relevant
    detail = client('autopilot', 'get', row['id'])
    task = detail['autopilot']
    triggers = detail['triggers']
    require(task['id'] == row['id'] and task['workspace_id'] == client.workspace and task['project_id'] == pid
            and task['assignee_type'] == 'agent' and task['assignee_id'] == aid
            and ROUTES[kind]['role'] == spec['assignee'] and task['status'] == spec['status']
            and task['execution_mode'] == spec['execution_mode'] and len(triggers) == 1
            and all(triggers[0][k] == v for k, v in spec['trigger'].items()), '计划任务与声明不符，不自动启用')
    return fingerprint(detail)


def snapshot(client, req):
    pid, kind = req['project'], req['kind']
    require(kind in ('operations', 'daily', 'news') and req['routes'][kind] == pid
            and req['workspace'] == client.workspace, '项目不在已核准的路由清单')
    projects = index(client, client('project', 'list'))
    project = projects[pid]
    flow = resolve_workflow(client, definition())
    validate_flow(flow, definition())
    state = dict(workspace=client.workspace, spec=fingerprint(definition()), target_flow=flow['id'],
                 owners={k: p.get('lead_id') for k, p in projects.items()})
    order = req['projects']
    require(order and order[0] == req['pilot'] and len(set(order + list(req['routes'].values()))) ==
            len(order) + len(req['routes']) and scope_pin(flow) == manifest(req, state)
            and set(order) <= set(flow.get('project_ids') or [])
            and all(projects[k].get('workflow_id') == flow['id'] for k in order), '尚未通过本批次仓库验收')
    validate_proofs(req, state, order)
    agents = client('agent', 'list')
    resources = client('project', 'resource', 'list', pid)
    actual = client('project', 'workflow', 'get', pid)
    require(actual['project_id'] == pid and actual['workflow']['workspace_id'] == client.workspace
            and not project.get('archived_at'), '项目路由不符')
    if kind == 'operations':
        agent = index(client, agents)[project['lead_id']]
        prior = migration_source(index(client, client('workflow', 'list')),
                                 retired=project.get('workflow_id') == flow['id'])
        old = prior['id'] if prior else None
        saved, desired = operator(client, project, agent, resources, prepare=True)
        pending = agent_fields(agent) != desired or saved['projects'][pid]['installed'] != desired
    else:
        role = ROUTES[kind]['role']
        agent = resolve_agent(client, agents, role, agent_configs('codex')[role])
        executor(client, project, agent, resources, kind)
        old, pending = None, False
    require(agent['status'] == 'idle' and project.get('workflow_id') in (old, flow['id'])
            and (actual['uses_default'] if not project.get('workflow_id') else
                 actual['workflow']['id'] == project['workflow_id']), '仍有运行或源流程不符')
    cards = issues(client, pid)
    wakes = {}
    for uid, card in cards.items():
        if card['status'] in WATCH or card['status'] == 'backlog':
            require(not client('issue', 'runs', uid, '--active'), '存在未结束的 Run')
            wakes[uid] = client('issue', 'wakeup', 'list', uid)
    project_keys = ('title', 'description', 'visibility', 'resource_count')
    protected = fingerprint([resources, cards, wakes, {k: project.get(k) for k in project_keys},
                             automation(client, pid, agent['id'], kind)])
    return dict(project=pid, kind=kind, target=flow['id'], source=old, current=project.get('workflow_id'),
                owner=project.get('lead_id'), agent=agent['id'], name=agent['name'], instructions=pending,
                protected=protected, count=len(cards), candidate=req['candidate'])


def upgrade_operator(client, before):
    pid, aid = before['project'], before['agent']
    p = client('project', 'get', pid)
    a = client('agent', 'get', aid)
    resources = client('project', 'resource', 'list', pid)
    saved, desired = operator(client, p, a, resources, prepare=True)
    if agent_fields(a) != desired:
        client('agent', 'update', aid, '--instructions', desired['instructions'],
               '--description', desired['description'], output=False)
    updated = client('agent', 'get', aid)
    require(agent_fields(updated) == desired and operator(client, p, updated, resources, prepare=True)[0] == saved,
            '运维修改未核实')
    path = state_file(client)
    saved['projects'][pid]['installed'] = desired
    with NamedTemporaryFile('w', dir=path.parent, delete=False) as out:
        json.dump(saved, out, ensure_ascii=False)
    Path(out.name).replace(path)


def general_drift(state):
    fields = []
    if state['current'] != state['target']:
        fields.append('workflow')
    if state['owner'] != state['agent']:
        fields.append('lead')
    if state['instructions']:
        fields.append('instructions')
    return fields


def route(client, req, mode):
    before = snapshot(client, req)
    pid = before['project']
    if mode == 'verify':  # 已发布批次的 Python 调用仍需按原格式回读。
        require(not general_drift(before), '尚未达到目标')
        return before
    rollback = mode == 'rollback' or (mode == 'plan' and req.get('rollback') is True)
    target = before['source'] if rollback else before['target']
    require(not rollback or before['kind'] != 'operations' or target, '运维原绑定已退役，禁止切到默认流程')
    if target != before['current']:
        dry = client('project', 'workflow', 'set', pid, target or 'default', '--dry-run')
        plan = dry['plan']
        require(dry['dry_run'] is True and plan['affected_issues'] == 0 and plan['required'] == []
                and plan['total_issues'] == before['count'] == sum(r['issue_count'] for r in plan['unchanged']),
                '切换会移动卡片')
    expected = fingerprint([before, target, rollback])
    if mode == 'plan':
        return dict(before=before, expected=expected, destination=target, general_drift=general_drift(before))
    verify_checkout(req)
    require(mode in ('apply', 'rollback') and expected == req['expected'] and req['operator']
            and req['review']['reviewer'] and req['review']['reviewer'] != req['operator']
            and all(r['passed'] is True and r['evidence'] and r['head'] == req['candidate']
                    for r in [req['review'], req['ci']]), '缺少同版独立复核或原预览')
    if rollback:
        previous = req['receipt']
        require(previous['after'] == before and previous['before']['current'] == target
                and previous['before']['project'] == pid and req['side_effects_checked'] is True, '回退依据不足')
    require(snapshot(client, req) == before, '变更前状态漂移')
    wanted = dict(before)
    if not rollback and before['instructions']:
        upgrade_operator(client, before)
        wanted['instructions'] = False
        require(snapshot(client, req) == wanted, '运维身份更新后漂移')
    if not rollback and not before['owner']:
        client('project', 'update', pid, '--lead', before['name'], output=False)
        wanted['owner'] = before['agent']
        require(snapshot(client, req) == wanted, '未核实负责人')
    if target != before['current']:
        client('project', 'workflow', 'set', pid, target or 'default', output=False)
        wanted['current'] = target
        require(snapshot(client, req) == wanted, '流程回读漂移，停止推广')
    if rollback and not previous['before']['owner']:
        client('project', 'update', pid, '--lead', '', output=False)
        wanted['owner'] = None
    actual = snapshot(client, req)
    require(actual == wanted and (rollback or not general_drift(actual)), '回读不符，停止推广')
    return dict(before=before, after=actual)
