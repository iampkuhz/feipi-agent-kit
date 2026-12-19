"""同一 General 扩展到运维、日常和资讯。只从当前已复核的发布批次取项目。"""
from hashlib import sha256
from uuid import UUID
import json
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from lib import monitor_receipts
from lib.agents import agent_identity, resolve_agent
from lib.bindings import (OPERATOR, SKILL, agent_fields, declarations, identity, load_state,
                          matches_registration, render, require, state_file)
from lib.config import CONFIG, agent_configs, load_json
from lib.maintenance_recovery import WATCH, fingerprint
from lib.maintenance_release import (definition, index, issues, manifest, migration_source, scope_pin,
                                     validate_flow, validate_proofs, verify_checkout)
from lib.route_history import RouteHistory, owner_step, read_legacy, route_expected
from lib.workflow import resolve_workflow

ROUTES = load_json(CONFIG / 'routes.json')


def executor(client, project, agent, resources, kind, *, runtimes=None):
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
    if runtimes is None:
        runtimes = index(client, client('runtime', 'list'))
    runtime = runtimes[agent['runtime_id']]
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
    require(matches_registration(item, pin, agent) and [s['name'] for s in agent['skills']] == [SKILL]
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
            and ROUTES[kind]['role'] == spec['assignee'] and task['status'] in spec['preserve_status']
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


def upgrade_operator(client, before, *, stage=None):
    pid, aid = before['project'], before['agent']
    p = client('project', 'get', pid)
    a = client('agent', 'get', aid)
    resources = client('project', 'resource', 'list', pid)
    saved, desired = operator(client, p, a, resources, prepare=True)
    if stage:
        stage(instructions=False)
    if agent_fields(a) != desired:
        require(stage is not None, '尚未查到运维指令更新，禁止重发')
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


def rollback_step(req, before, target, history):
    """完整回退沿用原前态。只有已查回的流程回退可以单独续做负责人清理。"""
    receipt = req['receipt']
    original, applied = receipt['before'], receipt['after']
    require(original['current'] == target and original['project'] == before['project']
            and req['side_effects_checked'] is True, '回退依据不足')
    if original['owner'] is not None:
        require(applied == before and original['owner'] == before['owner'], '回退依据不足')
        return None

    require(original['kind'] in ('daily', 'news') and target is None and original['agent']
            and applied == dict(original, owner=original['agent'], current=original['target']),
            '原回执不能证明负责人由本次新增')
    if applied == before:
        return None

    require(history and req.get('rollback') is True and before == dict(applied, current=target),
            '回退中间状态与原回执不符')
    return history.resume(before)


def route(client, req, mode, *, journal=None):
    saved = journal.saved if journal else None
    before = saved['before'] if saved else snapshot(client, req)
    pid = before['project']
    if mode == 'verify':
        require(before['current'] == before['target'] and before['owner'] == before['agent']
                and not before['instructions'], '尚未达到目标')
        return before
    rollback = mode == 'rollback' or (mode == 'plan' and req.get('rollback') is True)
    target = before['source'] if rollback else before['target']
    require(not rollback or before['kind'] != 'operations' or target, '运维原绑定已退役，禁止切到默认流程')
    if not saved and target != before['current']:
        dry = client('project', 'workflow', 'set', pid, target or 'default', '--dry-run')
        plan = dry['plan']
        require(dry['dry_run'] is True and plan['affected_issues'] == 0 and plan['required'] == []
                and plan['total_issues'] == before['count'] == sum(r['issue_count'] for r in plan['unchanged']),
                '切换会移动卡片')
    managed = before['kind'] in ('daily', 'news')
    require(mode == 'plan' or not managed or journal, '项目路由变更须使用原账本')
    setup = owner_step(client, before, journal) if managed and not rollback else None
    if managed and saved is not None:
        require(saved.get('route_version', 1) == 1, '路由登记版本未知，保留原记录')
    legacy = managed and saved is not None and 'route_version' not in saved
    expected = (fingerprint([before, target, rollback]) if legacy
                else route_expected(before, rollback, req.get('receipt'), setup))
    if mode == 'plan':
        plan = dict(before=before, expected=expected, destination=target)
        if rollback and managed:
            plan.update(operation=req['receipt'].get('operation'), restore_owner=req['receipt']['before']['owner'])
        if setup:
            plan.update(owner_step=setup, restore_owner=None)
        return plan
    verify_checkout(req)
    require(mode in ('apply', 'rollback') and expected == req['expected'] and req['operator']
            and req['review']['reviewer'] and req['review']['reviewer'] != req['operator']
            and all(r['passed'] is True and r['evidence'] and r['head'] == req['candidate']
                    for r in [req['review'], req['ci']]), '缺少同版独立复核或原预览')
    if legacy:
        result = read_legacy(journal, before, snapshot(client, req))
        owner = req['receipt']['before']['owner'] if rollback else before['agent']
        require(result['after']['current'] == target and result['after']['owner'] == owner,
                '旧版路由仅完成部分步骤，保留原记录')
        return result
    history = RouteHistory(journal, before, req, rollback, setup) if managed else None
    continuation = rollback_step(req, before, target, history) if rollback else None

    def finish(actual):
        result = dict(before=before, after=actual)
        if not journal:
            return result
        if history and not rollback and journal.key:
            result['operation'] = journal.key
            if setup:
                result.update(before=dict(before, owner=None), owner_step=setup)
        return journal.finish(result, on_confirm=history.confirm if history else None)

    if saved:
        actual = snapshot(client, req)
        if (actual == before and before['instructions']
                and fingerprint(dict(before, instructions=False)) == saved['wanted']):
            # 远端已更新而本机登记尚未落盘时，只补本机登记。
            upgrade_operator(client, before)
            actual = snapshot(client, req)
        require(fingerprint(actual) == saved['wanted'], '尚未核实路由更新，禁止重发')
        result = finish(actual)
        owner = req['receipt']['before']['owner'] if rollback else before['agent']
        require(actual['current'] == target and actual['owner'] == owner
                and (rollback or not actual['instructions']), '仅核实部分路由更新，剩余步骤须重新预览')
        return result

    require(snapshot(client, req) == before, '变更前状态漂移')
    wanted = dict(before)

    def stage(**change):
        wanted.update(change)
        if journal:
            checkpoint = dict(before=before, wanted=fingerprint(wanted))
            if history:
                checkpoint['route_version'] = 1
                if setup:
                    checkpoint['owner_step'] = setup
                if not rollback and 'owner' in change:
                    checkpoint['review'] = history.evidence
            if rollback and 'current' in change:
                checkpoint.update(receipt=fingerprint(req['receipt']), review=fingerprint(req['review']['evidence']))
            journal.reserve(checkpoint, operation=continuation, on_reserve=history.reserve if history else None)

    if not rollback and before['instructions']:
        upgrade_operator(client, before, stage=stage)
        require(snapshot(client, req) == wanted, '运维身份更新后漂移')
    if not rollback and not before['owner']:
        stage(owner=before['agent'])
        client('project', 'update', pid, '--lead', before['name'], output=False)
        require(snapshot(client, req) == wanted, '未核实负责人')
    if target != before['current']:
        stage(current=target)
        client('project', 'workflow', 'set', pid, target or 'default', output=False)
        require(snapshot(client, req) == wanted, '流程回读漂移，停止推广')
    if rollback and req['receipt']['before']['owner'] is None:
        stage(owner=None)
        client('project', 'update', pid, '--lead', '', output=False)
    actual = snapshot(client, req)
    require(actual == wanted, '回读不符，停止推广')
    return finish(actual)


def review_package(client, manager):
    from lib.skills import KIT, stage_skill
    name = 'feipi-multica-manage-requirements'
    source = KIT / load_json(CONFIG / 'workspace-skills.json')[name]
    with TemporaryDirectory() as directory:
        local = stage_skill(source, Path(directory) / name)
    skill, = [s for s in manager['skills'] if s['name'] == name and s['enabled']]
    remote = client('skill', 'get', skill['id'], '--with-content')
    require(remote['id'] == skill['id'] and remote['workspace_id'] == client.workspace
            and remote['name'] == name, '需求管理包身份不符')
    actual = {item['path']: item['content'] for item in remote['files']}
    actual['SKILL.md'] = remote['content']
    return local == actual, sha256(local['scripts/reassess.py'].encode()).hexdigest(), fingerprint(actual)


def protected_subscriptions(client, rows):
    # 父对象的更新时间不一定随触发器变化。只取配置字段，不保留回调地址和凭据。
    protected = {}
    for row in rows:
        uid = row['id']
        page = client('autopilot', 'trigger-list', uid)
        rules = page['triggers']
        require(isinstance(rules, list) and page['total'] == len(rules)
                and all(r.get('autopilot_id') == uid and r.get('id') and r.get('kind')
                        and type(r.get('enabled')) is bool for r in rules)
                and len({r['id'] for r in rules}) == len(rules), '旁路触发器缺失、重复或归属不符')
        kinds = sorted(set(r['kind'] for r in rules if r['enabled']))
        require(sorted(set(row.get('trigger_kinds') or [])) == kinds, '旁路触发器与清单不一致')
        fields = ('kind', 'enabled', 'cron_expression', 'timezone', 'provider', 'updated_at')
        protected[uid] = [row['status'], row['updated_at'], kinds,
                          {r['id']: [r.get(k) for k in fields] for r in rules}]
    return fingerprint(protected)


def review_plan(client, request, *, written=None, target_digest=None):
    """按实际工作区解析唯一需求席和工作区级调度。只返回当前允许的下一步参数。"""
    from lib.maintenance_recovery import RECOVERY, reassessment
    spec = load_json(CONFIG / 'automations.json')['reassessment']
    trigger = spec['trigger']
    engine = reassessment()
    require(trigger == engine['DAILY_TRIGGER'], '定时表达式、独立时区或启用状态与受管声明不符')
    key = spec['assignee']
    role = agent_configs('codex')[key]
    manager = resolve_agent(client, client('agent', 'list'), key, role)
    require(request['workspace'] == client.workspace and RECOVERY['dispatch'] is False
            and spec['execution_mode'] == 'run_only' and spec['project_id'] is None
            and key == engine['ROLE'] and manager and manager['runtime_bound'] and manager['runtime_id']
            and not manager.get('archived_at') and manager['status'] != 'disabled'
            and manager['permission_mode'] == manager['visibility'] == 'private'
            and manager['runtime_mode'] == 'local' and manager['name'] == role['name']
            and not manager.get('invocation_targets') and agent_identity(manager)[0] == key,
            '需求角色或工作区不符')
    installed, engine_digest, package = review_package(client, manager)
    deployed = (installed and agent_identity(manager)[1] == role['version'] and manager['instructions'] == role['instructions']
                and {s['name'] for s in manager['skills'] if s['enabled']} == set(role['workspace_skills']))
    pilot = str(UUID(request['pilot']))
    excluded = sorted({str(UUID(i)) for i in request['excluded']})
    require(excluded and pilot not in excluded and request['phase'] in ('pilot', 'workspace'),
            '必须指定首张试点与排除范围')
    sources = request['sources']
    require(sources and all(set(ref) == {'issue', 'comment', 'revision'}
            and all(str(UUID(ref[k])) == ref[k] for k in ('issue', 'comment'))
            and type(ref['revision']) is int and ref['revision'] > 0 for ref in sources),
            '试点缺少可回查的授权和原文定位')
    from lib.pilot import pilot_binding
    receipt = request.get('pilot_receipt') if request['phase'] == 'workspace' else None
    require(request['phase'] == 'pilot' or receipt, '缺少首卡接手与重放证据')
    binding = pilot_binding(client, engine, pilot, manager['id'], receipt)
    proof = fingerprint(receipt) if receipt else None
    scope = dict(workspace=client.workspace, manager=manager['id'], runtime=manager['runtime_id'],
                 marker=f"[workbench agent key: {key} version: {role['version']}]",
                 policy=RECOVERY['reassessment'], only=None if proof else pilot,
                 schedule={k: spec[k] for k in ('title', 'instructions', 'trigger')},
                 instructions_digest=fingerprint(role['instructions']), skills=sorted(role['workspace_skills']),
                 engine_digest=engine_digest, excluded=excluded, pilot_receipt=proof,
                 pilot_sources=[] if proof else sources, pilot_binding=None if proof else binding)
    prompt = spec['instructions'] + '\n' + json.dumps(scope, ensure_ascii=False, sort_keys=True)
    snapshot = client('autopilot', 'list')
    rows = snapshot['autopilots']
    require(snapshot['total'] == len(rows) == len(index(client, rows)), '调度清单不完整')
    candidates = [r for r in rows if r['title'] == spec['title'] or
                  (not r.get('project_id') and r['assignee_id'] == manager['id'])]
    require(len(candidates) <= 1, '存在重叠的需求调度，禁止新建')
    if target_digest is not None:
        require(candidates and fingerprint(candidates[0]['id']) == target_digest,
                '原调度已消失或被替换，与原写入回执不符')
    expected = dict(workspace_id=client.workspace, assignee_id=manager['id'], assignee_type='agent',
                    title=spec['title'], execution_mode=spec['execution_mode'], description=prompt)
    other = protected_subscriptions(client, (r for r in rows if r not in candidates))
    pin = written if written is not None else monitor_receipts.previous(client, request)
    require(bool(candidates) == bool(pin), '调度与回执未同时存在，禁止接管或重建')
    action = 'create'
    args = ['autopilot', 'create', '--title', spec['title'], '--description', prompt,
            '--agent', manager['id'], '--mode', spec['execution_mode']]
    if candidates:
        row, = candidates
        detail, history = monitor_receipts.observe(client, row['id'])
        monitor_receipts.check_identity(row, detail, history, pin, spec=trigger,
                                        launching=written is not None and not proof)
        task, triggers = detail['autopilot'], detail['triggers']
        require(task['id'] == row['id'] and not task.get('project_id') and not task.get('subscribers')
                and all(task[k] == v for k, v in expected.items() if k != 'description')
                and task['status'] == row['status'] and task['status'] in ('active', 'paused')
                and len(triggers) <= 1, '现有调度身份、项目或数量冲突')
        require(not triggers or all(triggers[0].get(k) == v for k, v in trigger.items()),
                '时间、时区或启用状态漂移，禁止重建')
        if task['description'] != prompt:
            # 扩围只能由原试点定义升级，禁止覆盖人工修改。
            previous = dict(scope, only=pilot, pilot_receipt=None, pilot_sources=sources, pilot_binding=binding)
            require(proof and task['description'] == spec['instructions'] + '\n'
                    + json.dumps(previous, ensure_ascii=False, sort_keys=True), '重评指令漂移')
            action = 'expand'
            args = ['autopilot', 'update', row['id'], '--description', prompt]
        elif triggers:
            action, args = 'verified', []
        else:
            action = 'schedule'
            args = ['autopilot', 'trigger-add', row['id'], '--kind', trigger['kind'],
                    '--cron', trigger['cron_expression'], '--timezone', trigger['timezone']]
        if task['status'] == 'paused':
            action, args = 'paused', []
    require(not proof or (candidates and triggers), '须先在原调度内完成受管试点')
    state = dict(scope=scope, manager_state=manager['status'], manager_updated=manager['updated_at'],
                 action=action, args=args if deployed else [], other=other, count=len(rows),
                 package=package,
                 deployed=deployed, manager_version=agent_identity(manager)[1],
                 current=fingerprint(detail) if candidates else None)
    if candidates:
        state.update(monitor_receipt=pin, history=history)
    return dict(**state, expected=fingerprint(state))


def apply_review(client, request, *, journal):
    """在已验合并提交上一次提交一项原生命令。超时或回读不符时只查回。"""
    require(journal is not None, '无法核实共享调度发布意图')
    approval = request['approval']
    verify_checkout(approval)
    saved = journal.saved
    before = saved or review_plan(client, request)
    action = before['action']
    require(approval['expected'] == before['expected'] and approval['action'] == action
            and approval['workspace'] == client.workspace and approval['operator']
            and approval['review']['reviewer'] and approval['review']['reviewer'] != approval['operator']
            and approval['exclusive_evidence'] and approval['rollback']
            and all(check['head'] == approval['candidate'] and check['passed'] is True and check['evidence']
                    for check in (approval['review'], approval['ci'])),
            '缺少同版复核、写域或回退依据，或发布对象已变化')
    if saved is not None:
        record = monitor_receipts.resume(client, saved)
    else:
        require(before['deployed'] and before['args'] and before['manager_state'] == 'idle'
                and review_plan(client, request) == before, '写入前预览已变化或调度尚不可用')
        saved = monitor_receipts.checkpoint(before)
        journal.reserve(saved)
        record = send_review(client, before)
        # 两端都保存返回证据后，重入才可继续只读核对。
        journal.reserve(dict(saved, receipt_digest=fingerprint(record['receipt'])))
    after = review_plan(client, request, written=record['receipt'], target_digest=saved['target_digest'])
    require(after['action'] == ('schedule' if action == 'create' else 'verified')
            and after['count'] == saved['count'] + int(action == 'create')
            and (action != 'expand' or fingerprint(after['history']) == saved['history_digest'])
            and after['manager_state'] == 'idle' and after['manager_updated'] == saved['manager_updated']
            and after['deployed'] and fingerprint(after['scope']) == saved['scope_digest']
            and after['other'] == saved['other'] and after['package'] == saved['package'],
            '重评或旁路订阅回读不符，暂停后续写入，先查原请求')
    if record['state'] == 'pending':
        monitor_receipts.save(client, dict(record, state='confirmed'))
    journal.finish(dict(expected=saved['expected'], after=after['expected']))
    return dict(action=action, before=before, after=after)


def send_review(client, before):
    # 一次调用至多发送一笔。异常路径只读取证，绝不重试。
    action = before['action']
    prior = before.get('monitor_receipt')
    pending = dict(state='pending', action=action, expected=before['expected'], prior=prior)
    monitor_receipts.save(client, pending)
    try:
        result = client(*before['args'], output=True)
        pin = monitor_receipts.native_receipt(action, result, prior, before['scope']['schedule']['trigger'])
    except Exception:
        # 返回值丢失或不可信，独立查回也不能把推断当作成功回执。
        for row in client('autopilot', 'list')['autopilots']:
            if row['title'] == before['scope']['schedule']['title'] or (prior and row['id'] == prior['autopilot_id']):
                monitor_receipts.observe(client, row['id'])
        raise
    record = dict(pending, receipt=pin)
    monitor_receipts.save(client, record)
    return record
