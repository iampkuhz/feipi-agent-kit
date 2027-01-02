"""按项目预览、切换和核验 General，保留迁移前的回退引用。"""
import re
import subprocess
from uuid import UUID

from lib.agents import agent_identity
from lib.bindings import MAINTAINER, SKILL, declarations, require
from lib.cli import CommandError
from lib.config import CONFIG, concurrency_problem, load_json, maintainer_limit
from lib.maintenance_recovery import WATCH, fingerprint
from lib.project_run import checkout_path
from lib.workflow import apply_workflow, resolve_workflow, step_settings, workflow_description

STATES = ['backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled']
# 合成验收中的状态和本次操作新增的 Run 数由用例定义，禁止用实际读数反填预期。
CASES = {
    'delivery': ('done', 1), 'proposal': ('done', 1), 'hold': ('in_review', 1),
    'accept': ('done', 1), 'stage': ('in_review', 1), 'feedback': ('done', 1),
    'old_decision': ('in_review', 0), 'misquoted': ('done', 1),
    'checks': ('in_review', 1), 'check_resume': ('done', 1),
    'return': ('in_review', 1), 'external': ('blocked', 1), 'resume': ('done', 1),
    'retry': ('done', 2), 'duplicate': ('done', 0), 'stale': ('blocked', 0),
    'cancel': ('cancelled', 0), 'isolation': ('backlog', 0), 'rollback': ('in_review', 0),
}
FIELDS = 'id,workspace_id,project_id,status,revision,assignee_id,assignee_type,blocked_count'


def definition():
    """唯一可发布的通用声明。迁移来源只从平台读取，不再装配旧模板。"""
    return declarations()[1]


def migration_source(flows, *, retired=False):
    rows = [row for row in flows.values() if (row.get('description') or '').endswith(
        '[workbench workflow key: project-maintenance]')]
    if not rows and retired:
        return None
    require(len(rows) == 1, '找不到唯一的原流程，不能推断回退目标')
    source = rows[0]
    require(not source['is_default'] and [s['status_key'] for s in source['steps']] == STATES
            and [(s['status_key'], s.get('handler')) for s in source['steps']
                 if (s.get('handler') or {}).get('type', 'none') != 'none']
            == [('todo', {'type': 'project_lead'})], '原流程不满足无迁移接管条件')
    return source


def manifest(approval, state):
    return fingerprint([state['workspace'], approval['pilot'], approval['projects'],
                        approval['candidate'], approval['main'], state['spec'], approval.get('routes', {})])


def pinned(spec, pin):
    return {**spec, 'description': f'{spec["description"]}\n[maintenance scope: {pin}]'}


def scope_pin(flow):
    match = re.search(r'^\[maintenance scope: ([0-9a-f]{64})\]$', flow['description'], re.MULTILINE)
    require(match, '独立维护流程缺少首批批准范围')
    return match[1]


def validate_flow(saved, spec):
    if '[maintenance scope:' in (saved or {}).get('description', ''):
        spec = pinned(spec, scope_pin(saved))
    lines = ((saved or {}).get('description') or '').splitlines()
    markers = [s for s in lines if re.fullmatch(r'\[g1:[A-Za-z0-9_-]{43}\]', s)]
    if markers:
        require(spec['key'] == 'kit-general' and spec['version'] == 2
                and '[maintenance scope:' in spec['description'] and markers == sorted(set(markers)),
                '原帖接管凭据范围或数量异常')
    text = workflow_description(spec, markers)
    require(saved and not saved['is_default'] and saved['name'] == spec['name']
            and saved['description'] == text and step_settings(saved['steps']) == step_settings(spec['steps'])
            and not any(step.get('route_by_instructions') or step.get('new_status') for step in saved['steps']),
            '存量流程有差异，禁止覆盖')


def index(client, rows):
    result = {row['id']: row for row in rows}
    require(len(result) == len(rows) and all(r['workspace_id'] == client.workspace for r in rows),
            '对象重复或跨工作区')
    return result


def issues(client, pid, watch=False):
    flags = ('--status', ','.join(WATCH)) if watch else ('--include-closed',)
    rows = {}
    while True:
        page = client('issue', 'list', '--project', pid, *flags, '--limit', '100',
                      '--offset', str(len(rows)), '--fields', FIELDS)
        batch = index(client, page['issues'] or [])
        require(not rows.keys() & batch.keys() and all(
            i['project_id'] == pid and i['status'] in (WATCH if watch else STATES)
            for i in batch.values()), '工单分页重复、状态或归属不符')
        rows.update(batch)
        if not page['has_more']:
            require(len(rows) == page['total'], '工单清单不完整')
            return rows
        require(batch, '工单分页为空')


def lead_for(client, project, agents, resources, runtimes):
    pid = project['id']
    a = agents.get(project.get('lead_id'))
    require(a and not project.get('archived_at') and project['lead_type'] == 'agent'
            and not a.get('archived_at'), '项目或负责人不适用')
    key, version = agent_identity(a)
    from lib.feitato import peer_entry
    if peer_entry(client, a):
        # 接续核对仍使用当前任务身份。受保护目录的命令另经 project-run 核验。
        from lib.feitato_pair import pair_for, resource_kind
        daemon = runtimes[a['runtime_id']]['daemon_id']
        rows = index(client, client('agent', 'list'))
        pair = pair_for(client, daemon, a['owner_id'], rows, runtimes, client('skill', 'list'))
        require(pair['codex']['id'] == a['id'] and resource_kind(client, project, resources, daemon)
                not in ('missing', 'remote'), 'Feitato 负责人或执行目录与本机配对不符')
        return a
    if key == 'general-task-executor':
        from lib.routes import executor
        executor(client, project, a, resources, 'daily' if resources else 'news')
        return a
    require(project['visibility'] == 'private', '非私有仓库项目')
    if key == f'multica-operator-{pid}':
        from lib.routes import operator
        operator(client, project, a, resources)
        return a
    problem = concurrency_problem(a, maintainer_limit())
    require(not problem, problem + '，请先复核现场设置')
    require(version and key in (MAINTAINER, f'{MAINTAINER}-{pid}')
            and a['visibility'] == a['permission_mode'] == 'private'
            and not a.get('invocation_targets')
            and a['runtime_mode'] == 'local' and a['runtime_bound']
            and len(a['skills']) == 1 and a['skills'][0]['name'] == SKILL
            and a['skills'][0]['enabled'] is True, '维护员身份、权限、技能或运行时异常')
    runtime = runtimes[a['runtime_id']]
    require(runtime['provider'] == 'codex' and runtime['status'] == 'online'
            and len(resources) == 1 and resources[0]['resource_type'] == 'local_directory'
            and resources[0]['workspace_id'] == client.workspace and resources[0]['project_id'] == pid,
            '运行时或资源归属异常')
    ref = resources[0]['resource_ref']
    require(ref['execution_mode'] == 'in_place' and ref['daemon_id'] == runtime['daemon_id'], '项目执行机不符')
    try:
        checkout_path(resources[0])
    except ValueError as exc:
        raise CommandError('项目副本或隔离目录不符') from exc
    return a


def protected(project, agent, resources):
    return fingerprint([resources, project.get('description'), project['lead_id'], project['lead_type'],
                        project['visibility'], project.get('archived_at'),
                        {k: v for k, v in agent.items() if k not in ('updated_at', 'status')}])


def observe(client, pid):
    """取全局引用指纹和目标卡元数据，不进入项目副本。"""
    projects = index(client, client('project', 'list') + client('project', 'list', '--archived'))
    agents = index(client, client('agent', 'list', '--include-archived'))
    flows = index(client, client('workflow', 'list'))
    runtimes = index(client, client('runtime', 'list'))
    p = projects[pid]
    resources = client('project', 'resource', 'list', pid)
    a = lead_for(client, p, agents, resources, runtimes)
    protection = protected(p, a, resources)
    require(agent_identity(a)[0] in (MAINTAINER, f'{MAINTAINER}-{pid}'), '其他类型须使用 routes')
    target = resolve_workflow(client, definition())
    saved = [migration_source(flows, retired=target and p.get('workflow_id') == target['id']), target]
    if saved[1]:
        validate_flow(saved[1], definition())
    for flow in filter(None, saved):
        refs = {k for k, row in projects.items() if row.get('workflow_id') == flow['id']}
        require(refs == set(flow.get('project_ids') or []) and flow == flows[flow['id']],
                '维护流程与项目引用不一致')
    source = p['workflow_id']
    require(source in [s['id'] for s in saved if s], '目标项目未使用受管维护流程')
    current = client('project', 'workflow', 'get', pid)
    require(current['project_id'] == pid and not current['uses_default']
            and current['workflow'] == flows[source], '实际项目路由有变化')
    cards = issues(client, pid)
    for i in cards.values():
        if i['status'] in WATCH or i['status'] == 'backlog':
            require(not client('issue', 'runs', i['id'], '--active')
                    and not any(w.get('enabled') is not False for w in client('issue', 'wakeup', 'list', i['id']))
                    and i['blocked_count'] == 0 and i['status'] in ('in_review', 'backlog'),
                    '目标项目仍有执行、异常或恢复入口')
    require(a['status'] == 'idle', '负责人仍在执行')
    pilots = client('autopilot', 'list')
    require(pilots['total'] == len(pilots['autopilots']) and not any(
        row.get('project_id') == pid or row.get('assignee_id') == a['id']
        for row in pilots['autopilots']), '调度引用须单独核实')
    squads = index(client, client('squad', 'list'))
    members = {sid: client('squad', 'member', 'list', sid) for sid in squads}
    skills = index(client, client('skill', 'list'))
    require(skills[a['skills'][0]['id']]['name'] == SKILL, '技能绑定不符')
    # 只有目标项目的流程字段和新旧流程的该项目引用允许改变。
    other = {}
    for fid, flow in flows.items():
        if saved[1] and fid == saved[1]['id']:
            continue
        other[fid] = {**flow, 'project_ids': sorted(set(flow.get('project_ids') or []) - {pid})}
    invariant = fingerprint([
        {k: [v.get('lead_id'), v.get('lead_type'), v.get('archived_at'), v.get('visibility'),
             v.get('description'), v.get('resource_count'), None if k == pid else v.get('workflow_id')]
         for k, v in projects.items()}, resources, cards, other, squads, members, skills,
        {k: {field: val for field, val in row.items() if field not in ('status', 'updated_at')}
         for k, row in agents.items()},
        {k: [r['daemon_id'], r['provider'], r['max_concurrent_tasks']] for k, r in runtimes.items()},
        index(client, pilots['autopilots'])])
    return dict(workspace=client.workspace, project=pid, owner=a['id'], source=source,
                previous_flow=saved[0]['id'] if saved[0] else None, target_flow=saved[1]['id'] if saved[1] else None,
                switched=sorted((saved[1].get('project_ids') or []) if saved[1] else []),
                pin=scope_pin(saved[1]) if saved[1] else None,
                owners={k: row['lead_id'] for k, row in projects.items()
                        if row.get('workflow_id') in {f['id'] for f in saved if f}},
                protection=protection, invariant=invariant, cards=fingerprint(cards),
                count=len(cards), spec=fingerprint(definition()))


def preview(client, pid, rollback=False):
    state = observe(client, pid)
    dest = state['previous_flow'] if rollback else state['target_flow']
    if dest is None:
        require(not rollback, '原绑定已退役，不允许回退或重建')
        action = 'publish'
    elif dest == state['source']:
        action = 'unchanged'
    else:
        action = 'rollback' if rollback else 'switch'
        dry = client('project', 'workflow', 'set', pid, dest, '--dry-run')
        plan = dry['plan']
        require(dry['dry_run'] is True and plan['affected_issues'] == 0 and plan['required'] == []
                and plan['total_issues'] == state['count'] == sum(x['issue_count'] for x in plan['unchanged']),
                '迁移非空或清单不完整')
    return dict(action=action, before=state, expected=fingerprint([action, state]))


def verify_checkout(approval):
    """由发布终端核实已验 head 经 Merge commit 进入当前远端 main。"""
    root = CONFIG.parents[3]
    def git(*args):
        return subprocess.run(['git', '-C', str(root), *args], capture_output=True,
                              check=True, text=True, timeout=45).stdout.strip()
    main, candidate = approval['main'], approval['candidate']
    require(all(re.fullmatch('[0-9a-f]{40}', s) for s in (main, candidate))
            and git('remote', 'get-url', 'origin').removesuffix('.git') in {
                'https://github.com/iampkuhz/feipi-agent-kit', 'git@github.com:iampkuhz/feipi-agent-kit'}
            and git('rev-parse', 'HEAD') == main and not git('status', '--porcelain')
            and git('rev-parse', main + '^2') == candidate,
            '原发布工作树或已验候选不符，重新核对交付依据')
    remote = git('ls-remote', 'origin', 'refs/heads/main').split()
    require(len(remote) == 2 and remote[1] == 'refs/heads/main' and re.fullmatch('[0-9a-f]{40}', remote[0]),
            '无法核对远端主干')
    tip = remote[0]
    if tip != main:
        # 继续从原已验合并提交执行，避免把后来合入的代码静默带入当前批次。
        check = approval.get('recheck') or {}
        require(check.get('tip') == tip and check.get('merge') == main
                and check.get('passed') is True and check.get('evidence')
                and check.get('reviewer') and check['reviewer'] != approval['operator']
                and git('merge-base', main, tip) == main,
                '远端主干已变化，须取回最新提交、核实原合并仍在历史中并独立复验')


def gate(plan, approval):
    state, action = plan['before'], plan['action']
    require(plan['expected'] == fingerprint([action, state])
            and approval['expected'] == plan['expected'] and approval['workspace'] == state['workspace']
            and approval['project'] == state['project'] and approval['action'] == action,
            '预览、工作区或批准范围不匹配')
    review, ci = approval['review'], approval['ci']
    require(approval.get('operator') and approval.get('candidate') and approval.get('main')
            and review.get('reviewer') and review['reviewer'] != approval['operator']
            and all(r.get('passed') is True and r.get('evidence')
                    and r.get('head') == approval['candidate'] for r in (review, ci)),
            '缺少独立复核或主干交付依据')
    order = approval['projects']
    require(order and len(order) == len(set(order)) and approval['pilot'] == order[0]
            and all(str(UUID(k)) == k for k in order)
            and state['project'] in order and set(state['switched']) <= set(order), '项目清单或试点范围异常')
    require(set(order) <= state['owners'].keys(), '目标范围包含未登记的项目')
    if action != 'publish':
        require(state['pin'] == manifest(approval, state), '候选、试点或项目顺序偏离首次批准范围')
    if action == 'rollback':
        previous = approval['switch_receipt']
        require(previous['action'] == 'switch' and previous['after']['project'] == state['project']
                and previous['after']['target_flow'] == state['source']
                and previous['before']['source'] == state['previous_flow']
                and previous['after']['owner'] == state['owner']
                and previous['after']['spec'] == state['spec']
                and previous['after']['workspace'] == state['workspace']
                and previous['after']['protection'] == state['protection']
                and approval.get('side_effects_checked') is True, '原绑定、执行副作用或身份待核实')
        return
    earlier = order[:order.index(state['project'])]
    require(set(earlier) == set(state['switched']), '须按批准顺序先完成试点，再逐项目切换')
    validate_proofs(approval, state, earlier)


def validate_proofs(approval, state, earlier):
    seen_runs = set()
    seen_issues = set()
    for number, project in enumerate(earlier):
        proof = approval['accepted'][project]
        cases = set(CASES) if number == 0 else {'delivery', 'isolation'}
        require(proof['environment'] == 'cloud' and proof['spec'] == state['spec']
                and proof['candidate'] == approval['candidate']
                and proof['workflow'] == state['target_flow'] and proof['project'] == project
                and proof.get('unchanged') is True and proof.get('passed') is True
                and cases <= proof['evidence'].keys(), '缺少同版线上验收回执')
        rows = proof['evidence']
        linked = {'feedback': 'stage', 'return': 'hold', 'accept': 'hold',
                  'old_decision': 'hold', 'check_resume': 'checks', 'resume': 'external',
                  'stale': 'external', 'duplicate': 'delivery'}
        for case in sorted(cases):
            row = rows[case]
            status, count = CASES[case]
            require(row.get('issue') and row.get('artifact') and row.get('owner')
                    and row['owner'] == row.get('expected_owner') == state['owners'][project]
                    and row.get('expected') == row.get('actual') == status
                    and type(row.get('runs')) is list and type(row.get('expected_runs')) is int
                    and all(isinstance(r, str) and r.strip() for r in row['runs'])
                    and len(set(row['runs'])) == len(row['runs']) == row['expected_runs'] == count,
                    f'{case} 验收缺少证据或状态、负责人、运行次数不符')
            require(str(UUID(row['issue'])) == row['issue']
                    and all(str(UUID(r)) == r for r in row['runs'])
                    and seen_runs.isdisjoint(row['runs']), '工单或 Run 标识无效，或重复使用回执')
            seen_runs.update(row['runs'])
            if case in linked:
                require(row['issue'] == rows[linked[case]]['issue'], '必须在同一原卡核对连续场景')
            else:
                require(row['issue'] not in seen_issues, '独立场景不得共用原卡')
                seen_issues.add(row['issue'])


def release_key(plan, approval, previous=None):
    """与既有任务账本兼容，创建操作按同一版本和范围去重。"""
    state, action = plan['before'], plan['action']
    target = manifest(approval, state) if action == 'publish' else plan['expected']
    intent = [state['workspace'], definition()['key'], action, target]
    if previous:
        intent.append(previous['operation'])
    return fingerprint(intent)


def execute(client, plan, approval, *, journal=None):
    """按已复核的独立差异执行，项目关联只允许零卡迁移。"""
    action, state = plan['action'], plan['before']
    require(action in ('publish', 'switch', 'rollback'), '已是目标配置')
    gate(plan, approval)
    pid = state['project']
    if journal and journal.saved is not None:
        require(journal.key == release_key(plan, approval), '原发布操作不符')
        return journal.finish(receipt(plan, approval, observe(client, pid)))

    def reserve():
        if journal:
            journal.reserve(plan, operation=release_key(plan, approval))

    require(preview(client, pid, action == 'rollback') == plan, '确认后前态变化')
    if action == 'publish':
        spec = pinned(definition(), manifest(approval, state))

        def publish(*args, **options):
            require(args[:2] in (('workflow', 'create'), ('workflow', 'get')), '禁止附带其他写入')
            if args[1] == 'create':
                reserve()
            return client(*args, **options)

        publish.workspace = client.workspace
        apply_workflow(publish, {}, spec, None)
    else:
        dest = state['previous_flow'] if action == 'rollback' else state['target_flow']
        # 原生 dry-run 不预留项目。重新核对迁移计划之后才可能发生的变化。
        project = client('project', 'get', pid)
        agent = client('agent', 'get', state['owner'])
        resources = client('project', 'resource', 'list', pid)
        require(project['id'] == pid and project['workspace_id'] == client.workspace
                and project['workflow_id'] == state['source'] and agent['status'] == 'idle'
                and protected(project, agent, resources) == state['protection']
                and fingerprint(issues(client, pid)) == state['cards'], '迁移预览后目标发生变化')
        for field in ('previous_flow', 'target_flow'):
            flow = client('workflow', 'get', state[field])
            require(flow['workspace_id'] == client.workspace and flow['id'] == state[field],
                    '流程归属发生变化')
            if field == 'target_flow':
                validate_flow(flow, definition())
                require(scope_pin(flow) == state['pin']
                        and sorted(flow.get('project_ids') or []) == state['switched'],
                        '迁移预览后批准范围或项目引用变化')
        require(preview(client, pid, action == 'rollback') == plan, '切换前又发生变化')
        reserve()
        try:
            client('project', 'workflow', 'set', pid, dest)
        except (ValueError, OSError, subprocess.SubprocessError):
            # 可能已生效，只能读回，不能重发。
            pass
    result = receipt(plan, approval, observe(client, pid))
    return journal.finish(result) if journal else result


def receipt(plan, approval, after):
    action, state = plan['action'], plan['before']
    pid = state['project']
    dest = state['previous_flow'] if action == 'rollback' else state['target_flow']
    expected = {**state}
    if action == 'publish':
        require(after['target_flow'] and after['target_flow'] != state['previous_flow'], '独立定义未创建')
        expected['target_flow'] = after['target_flow']
        expected['pin'] = manifest(approval, state)
    else:
        expected['source'] = dest
        refs = set(state['switched'])
        (refs.add if action == 'switch' else refs.remove)(pid)
        expected['switched'] = sorted(refs)
    require(after == expected, '读回不符，停批并核对已发生的操作，禁止盲目重试')
    return dict(**plan, after=after)
