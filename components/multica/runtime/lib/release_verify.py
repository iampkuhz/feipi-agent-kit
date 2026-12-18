"""只读全量验收。在用项目、共享声明和实际发布内容必须同时一致。"""
from runpy import run_path
from types import SimpleNamespace

from lib.agents import agent_identity, description_with_release, runtime_skill_changes
from lib.bindings import require
from lib.config import AGENT_FIELDS
from lib.engineering_check import runtime_problem
from lib.maintenance_recovery import SKILL, WAIT_HISTORY
from lib.maintenance_release import index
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
    for name, row in by_name.items():
        sid = row['id']
        if sid not in checks.packages:
            checks.packages[sid] = checks.package(name, row)
    errors = [checks.packages[r['id']] for r in by_name.values() if checks.packages[r['id']]]
    require(not errors, '；'.join(errors))
    return {name: (row['id'], row['updated_at']) for name, row in by_name.items()}


def project_identity(items):
    fields = ('workspace_id', 'title', 'workflow_id', 'lead_id', 'lead_type', 'visibility', 'resource_count')
    return {uid: tuple(p[k] for k in fields) for uid, p in items.items()}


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
    seen = set()
    while True:
        page = client('issue', 'list', '--status', 'blocked', '--limit', '100', '--offset', str(len(seen)),
                      '--fields', 'id,workspace_id,project_id,status,revision,metadata')
        batch = index(client, page['issues'] or [])
        require(page['offset'] == len(seen) and not seen.intersection(batch), '等待分页不一致')
        for uid, row in batch.items():
            pid = row['project_id']
            require(row['status'] == 'blocked', '等待阶段不符')
            if pid in projects and any(k.startswith('kit_external_wait.') for k in row['metadata']):
                card = client('issue', 'get', uid)
                require(all(card[k] == row[k] for k in row), '等待原卡有变化')
                verify_wait(client, card, projects[pid])
        seen.update(batch)
        if not page['has_more']:
            require(len(seen) == page['total'], '等待清单不完整')
            return
        require(batch, '等待清单分页为空')


def verify_release(checks, items, agents, flows, rows, squad):
    """复用项目核对本次从 Cloud 获取的文件哈希。缺失、仅展示、未核实均不能通过。"""
    from lib.projects import scoped
    client = checks.client
    require(items and len(rows) == len(items) and all(row[-1] == '一致' for row in rows),
            '在用项目未全部核实，不能通过发布验收')
    general = {}
    for project in items.values():
        binding = client('project', 'workflow', 'get', project['id'])
        flow = flows[project['workflow_id']]
        require(binding['project_id'] == project['id'] and not binding['uses_default']
                and binding['workflow'] == flow and project['id'] in flow['project_ids']
                and not any(step.get('route_by_instructions') or step.get('new_status') for step in flow['steps']),
                '项目绑定、受管流程或固定路由不一致')
        if (flow.get('description') or '').endswith('[workbench workflow key: kit-general]'):
            general[project['id']] = flow
    verify_waits(client, general)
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
    baseline = verify_packages(checks, catalog.values())
    # 排除工作状态、在线时间等瞬时字段，复查发布身份，防止前后读取来自不同配置。
    def settings(records):
        return {uid: {k: r.get(k) for k in ('updated_at', 'skills', 'runtime_id', 'disabled_runtime_skills',
                                            'max_concurrent_tasks', 'archived_at', 'instructions', 'description')}
                for uid, r in records.items()}
    require(project_identity(items) == project_identity(scoped(client, client('project', 'list')))
            and flows == scoped(client, client('workflow', 'list'))
            and settings(agents) == settings(scoped(client, client('agent', 'list')))
            and baseline == verify_packages(checks, scoped(client, client('skill', 'list')).values()),
            '核对期间配置发生变化，请重新验收')
    print(f'发布验收通过，{len(items)} 个在用项目、{len(ids)} 个共享角色、{len(baseline)} 个受管 Skill 与声明一致。')
