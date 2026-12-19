"""只读全量验收。在用项目、共享声明和实际发布内容必须同时一致。"""
from runpy import run_path
from types import SimpleNamespace

from lib.agents import agent_identity, description_with_release, runtime_skill_changes
from lib.bindings import require
from lib.config import AGENT_FIELDS
from lib.engineering_check import runtime_problem
from lib.maintenance_recovery import SKILL, WAIT_HISTORY
from lib.maintenance_release import index
from lib.release_reads import batch, parallel, stage
from lib.squads import resolve_squad, squad_identity, squad_members


def agent_differences(row, key, role):
    differences = []
    if agent_identity(row) != (key, role['version']) or row.get('archived_at') or row.get('status') == 'disabled':
        differences.append('版本或启用状态')
    for field in sorted((set(AGENT_FIELDS) | {'instructions', 'permission_mode'}) & role.keys()):
        value = row.get(field)
        expected = role[field]
        if field == 'description':
            expected = description_with_release(role, row, key, role['version'])
        if field == 'conversation_starters':
            # CLI 会去掉 YAML 多行提示末尾的换行。
            expected = [dict(item, prompt=item['prompt'].rstrip('\n')) for item in expected]
        if value != expected:
            differences.append(field)
    return differences


def verify_squad(client, spec, ids):
    row = resolve_squad(client, spec)
    check_squad(row, squad_members(client, row['id']) if row else {}, spec, ids)


def check_squad(row, members, spec, ids):
    require(row and squad_identity(row) == (spec['key'], spec['version'])
            and all(row[field] == spec[field] for field in ('name', 'instructions', 'handoff_mode'))
            and row['leader_id'] == ids[spec['leader']]
            and members == {('agent', ids[k]): v for k, v in spec['members'].items()},
            '工程协作小队、角色或分工不符')


def verify_packages(checks, rows):
    by_name = {}
    for row in rows:
        if row['name'] in checks.sources:
            require(row['name'] not in by_name, '受管 Skill 重名')
            by_name[row['name']] = row
    require(by_name.keys() == checks.sources.keys(), '声明中的 Skill 未全部安装')
    pending = [row for row in by_name.values() if row['id'] not in checks.packages]
    if pending:
        results = batch(getattr(checks, 'client', None), '比对 Skill 文件哈希', pending,
                        lambda row: checks.package(row['name'], row))
        checks.packages.update((row['id'], result) for row, result in zip(pending, results))
    errors = [checks.packages[r['id']] for r in by_name.values() if checks.packages[r['id']]]
    require(not errors, '；'.join(errors))
    return {name: (row['id'], row['updated_at']) for name, row in by_name.items()}


def project_identity(items):
    fields = ('workspace_id', 'title', 'workflow_id', 'lead_id', 'lead_type', 'visibility', 'resource_count')
    return {uid: tuple(p[k] for k in fields) + (p.get('status'), p.get('archived_at')) for uid, p in items.items()}


def verify_wait(client, card, flow):
    history = SimpleNamespace(**WAIT_HISTORY)
    uid = card['id']
    pending = history.pending(client, card, client('issue', 'runs', uid))
    if pending:
        key, row = pending
        if row['digest'] != history.wait_digest(history.context_digests(card, flow)[0], row):
            bridge = run_path(str(SKILL / 'scripts/general_wait.py'), init_globals={'history': history})
            posts = client('issue', 'comment', 'list', uid, '--thread', row['source'], '--full')
            require(bridge['installed'](client, card, flow, key, row) and bridge['original'](posts, uid, row),
                    'General 接管凭据或原帖来源不符')
    require(card == client('issue', 'get', uid), '验收期间等待卡已变化')


def verify_waits(client, projects):
    if not projects:
        return
    # 流程说明中即使没有指纹也检查，防止凭据被整个删除后仍通过。
    seen, waiting = set(), []
    while True:
        page = client('issue', 'list', '--status', 'blocked', '--limit', '100', '--offset', str(len(seen)),
                      '--fields', 'id,workspace_id,project_id,status,revision,metadata')
        batch = index(client, page['issues'] or [])
        require(page['offset'] == len(seen) and not seen.intersection(batch), '等待分页不一致')
        for uid, row in batch.items():
            pid = row['project_id']
            require(row['status'] == 'blocked', '等待阶段不符')
            if pid in projects and any(k.startswith('kit_external_wait.') for k in row['metadata']):
                waiting.append(row)
        seen.update(batch)
        if not page['has_more']:
            require(len(seen) == page['total'], '等待清单不完整')
            break
        require(batch, '等待清单分页为空')

    def confirm(row):
        card = client('issue', 'get', row['id'])
        require(all(card[k] == row[k] for k in row), '等待原卡有变化')
        verify_wait(client, card, projects[row['project_id']])

    parallel(confirm, waiting, limit=8)


def effective_flow(project, binding, flows):
    pid = project['id']
    observed = binding.get('workflow') or {}
    flow = flows.get(observed.get('id'))
    require(binding.get('project_id') == pid and flow and observed == flow, '项目实际流程与工作区清单不一致')
    if binding.get('uses_default') is True:
        require(flow.get('is_default') and project.get('workflow_id') in (None, flow['id'])
                and flow.get('steps') and all(not s.get('route_by_instructions')
                    and (s.get('handler') or {}).get('type', 'none') == 'none' for s in flow['steps']),
                '默认流程包含自动指派或绑定已改变，请核对项目工作流')
    else:
        require(binding.get('uses_default') is False and project.get('workflow_id') == flow['id']
                and pid in flow['project_ids'], '项目未明确关联原流程')
    return flow


def verify_release(checks, items, agents, flows, rows, squad, *, routes=None):
    """复用项目核对本次从 Cloud 获取的文件哈希。缺失、仅展示、未核实均不能通过。"""
    client = checks.client
    require(items and len(rows) == len(items) and all(row[-1] in ('一致', '手动指派') for row in rows),
            '在用项目未全部核实，不能通过发布验收')
    general = {}
    bindings = batch(client, '核对项目绑定', items, lambda pid: client('project', 'workflow', 'get', pid))
    for project, binding, row in zip(items.values(), bindings, rows):
        flow = effective_flow(project, binding, flows)
        require((row[-1] == '手动指派') == binding['uses_default']
                and not any(step.get('route_by_instructions') or step.get('new_status') for step in flow['steps']),
                '项目绑定、受管流程或固定路由不一致')
        if (flow.get('description') or '').endswith('[workbench workflow key: kit-general]'):
            general[project['id']] = flow
    with stage(client, '核对历史等待与原帖'):
        verify_waits(client, general)
    with stage(client, '核对角色、执行机与小队'):
        ids = verify_roles(checks, agents, squad)
    baseline = verify_packages(checks, checks.inventory[2].values())
    with stage(client, '复核工作区配置'):
        current = confirm_settings(client, checks, items, agents, flows, baseline)
    # 路由函数只读取这两份原件。只交给紧邻的只读测试，不跨分步确认。
    if routes is not None:
        for pid, binding in zip(items, bindings):
            routes[pid] = {('project', 'workflow', 'get', pid): binding}
            if {'archived_at', 'status'} <= current[pid].keys():
                routes[pid]['project', 'get', pid] = current[pid]
    print(f'配置一致 · {len(items)} 个在用项目 · {len(ids)} 个共享角色 · {len(baseline)} 个受管 Skill', flush=True)


def verify_roles(checks, agents, squad):
    client = checks.client
    devices, runtimes, catalog = checks.inventory
    ids, inventories = {}, {}
    for key, role in checks.roles.items():
        matches = [a for a in agents.values() if agent_identity(a)[0] == key and not a.get('archived_at')]
        require(len(matches) == 1, f'{key} 缺失或身份重复')
        row, = matches
        ids[key] = row['id']
        problems = agent_differences(row, key, role)
        if (row['visibility'] != 'private' or row['permission_mode'] != role.get('permission_mode', 'private')
                or row.get('invocation_targets') or row.get('custom_env_key_count')):
            problems.append('权限或调用范围')
        runtime = runtime_problem(row, runtimes, devices, '', set())
        require(not runtime, f'{key} {runtime}')
        rid = row['runtime_id']
        if rid not in inventories:
            inventories[rid] = client.for_runtime(rid).runtime_skills(rid)
        if runtime_skill_changes(role, row, rid, inventories[rid]):
            problems.append('本机 Skill 策略')
        problems.extend(checks.skill_problems(row, role['workspace_skills'], catalog))
        require(not problems, f'{key} 与声明不符，{"、".join(problems)}')
    verify_squad(client, squad, ids)
    return ids


def confirm_settings(client, checks, items, agents, flows, baseline):
    from lib.projects import scoped
    # 排除工作状态、在线时间等瞬时字段，复查发布身份，防止前后读取来自不同配置。
    def settings(records):
        return {uid: {k: r.get(k) for k in ('updated_at', 'skills', 'runtime_id', 'disabled_runtime_skills',
                                            'max_concurrent_tasks', 'archived_at', 'instructions', 'description')}
                for uid, r in records.items()}
    current, workflows, roles, skills = parallel(lambda kind: scoped(client, client(kind, 'list')),
                                                 ['project', 'workflow', 'agent', 'skill'])
    require(project_identity(items) == project_identity(current) and flows == workflows
            and settings(agents) == settings(roles) and baseline == verify_packages(checks, skills.values()),
            '核对期间配置发生变化，请重新验收')
    return current
