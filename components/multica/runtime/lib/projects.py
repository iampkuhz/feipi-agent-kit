"""只读观察平台路由。选定单个项目时可准备其本机执行入口。"""
from lib.agents import agent_identity, resolve_agent
from lib.bindings import (MAINTAINER, OPERATOR, SKILL, agent_fields, declarations, identity,
                          load_state, render, require)
from lib.cli import CommandError, select
from lib.config import concurrency_problem, maintainer_limit
from lib.engineering_check import READ_ERRORS, EngineeringCheck, engineering_tag, runtime_problem
from lib.local_project import local_plan, local_resource, prepare
from lib.maintenance_release import validate_flow
from lib.project_display import checking, summary
from lib.skills import resolve_skill
from lib.workflow import last_description_line, step_settings, workflow_marker, workflow_version


def scoped(client, rows):
    require(all(x['workspace_id'] == client.workspace for x in rows), '查询返回了其他工作区的数据')
    result = {x['id']: x for x in rows}
    require(len(result) == len(rows), '工作区存在重复对象')
    return result


def existing_row(p, flow, agents):
    if flow['is_default']:
        lead = agents.get(p.get('lead_id'))
        receiver = lead['name'] if lead else ('其他负责人' if p.get('lead_id') else '手动指派')
        manual = all((x.get('handler') or {}).get('type', 'none') == 'none' for x in flow['steps'])
        return (p['title'], flow['name'], receiver, '平台默认', '手动指派' if manual else '请核对')
    lead = agents.get(p.get('lead_id'), {}).get('name', '见平台')
    return p['title'], flow['name'], lead, '自定义', '仅展示'


def operation_package(checks):
    """版本和绑定分别核对，版本不同也保留实际技能 ID。"""
    try:
        catalog = checks.inventory[2]
        skill, receipt = resolve_skill(checks.client, catalog.values(), SKILL, {})
        if not skill or not skill.get('id') or skill.get('workspace_id') != checks.client.workspace:
            return None, '平台操作包缺失，请核对工作区发布记录'
        expected = checks.versions[SKILL]
        actual = receipt['version']
        if type(actual) is not int:
            reason = '平台操作包版本未知，请复查发布回执'
        elif actual != expected:
            reason = f'平台操作包版本不同（Kit v{expected}，Cloud v{actual}），请核对发布批次'
        else:
            reason = checks.package(SKILL, skill)
        return skill['id'], reason
    except READ_ERRORS:
        return None, '无法核实平台操作包，请复查版本和发布回执'


def general_problems(checks, agent, resources, key, package):
    skill_id, problem = package
    problems = [problem] if problem else []
    attached = agent.get('skills') or []
    single = key != 'general-task-executor'
    if ((single and len(attached) != 1)
            or not any(s.get('name') == SKILL and s.get('enabled') is True
                       and (not skill_id or s.get('id') == skill_id) for s in attached)):
        problems.append('操作包绑定异常，请核对技能身份和启用状态')
    devices, runtimes, _ = checks.inventory
    required = {r['resource_ref']['daemon_id'] for r in resources if r['resource_type'] == 'local_directory'}
    runtime = runtime_problem(agent, runtimes, devices, '', required)
    if not runtime and single and not any(
            connection.daemon_id == runtimes[agent['runtime_id']]['daemon_id']
            and agent['runtime_id'] in connection.runtime_ids for connection in checks.client.connections):
        runtime = '执行机初始绑定与当前回执不符'
    if runtime:
        problems.append(runtime + '，请核对执行机回执')
    if (agent.get('visibility') != 'private' or agent.get('permission_mode') != 'private'
            or agent.get('invocation_targets')):
        problems.append('权限异常，请核对私有范围和调用对象')
    if single:
        limit = maintainer_limit(checks.roles[key]) if key == MAINTAINER else 1
        if issue := concurrency_problem(agent, limit):
            problems.append(issue + '，请复核现场设置')
    return problems


def maintenance_route(client, p, flow, agents, checks, templates, definition, package):
    roles = checks.roles
    skill_id, _ = package
    pid = p['id']
    agent = agents.get(p.get('lead_id'))
    require(agent and p['lead_type'] == 'agent', '请在平台核对负责人')
    if '[maintenance scope:' in flow['description']:
        validate_flow(flow, definition)
    require(not flow['is_default'] and workflow_version(flow) == definition['version']
            and flow['name'] == definition['name']
            and step_settings(flow['steps']) == step_settings(definition['steps']), '维护流程有差异')
    key, version = agent_identity(agent)
    if key not in (MAINTAINER, f'{OPERATOR}-{pid}', 'general-task-executor'):
        return None, None
    resources = client('project', 'resource', 'list', pid)
    problems = general_problems(checks, agent, resources, key, package)
    require(not problems, '；'.join(problems))
    if key == 'general-task-executor':
        from lib.routes import executor
        executor(client, p, agent, resources, 'daily' if resources else 'news')
        return f'{key} v{version}', None
    if key == MAINTAINER:
        role = roles[key]
        shared = resolve_agent(client, list(agents.values()), key, role)
        require(shared and shared['id'] == agent['id'], '项目负责人须匹配唯一的共享维护员')
        require(not agent.get('archived_at') and version == role['version'] and agent['name'] == role['name']
                and role['workspace_skills'] == [SKILL] and not agent.get('custom_env_key_count')
                and agent['instructions'] == role['instructions'], '共享角色有差异')
        daemon = checks.inventory[1][agent['runtime_id']]['daemon_id']
        local_resource(client, p, resources, daemon)
        return f"{role['name']} v{version}", (resources, daemon)
    # 运维角色的专属约束仍从受保护的记录核验。业务项目不读历史登记。
    role = templates[OPERATOR]
    pin = identity(p, agent, resources, role)
    item = load_state(client)['projects'].get(pid)
    require(item and item['role'] == OPERATOR and not item.get('pending')
            and all(item[k] == v for k, v in pin.items())
            and agent_fields(agent) == item['installed'] == render(pid, item, role, skill_id),
            '运维保护字段或指令有差异')
    return f"{role['name']} v{version}", None


def read_reason(exc):
    if isinstance(exc, PermissionError):
        return '访问权限不足'
    if isinstance(exc, FileNotFoundError):
        return '所需文件或目录缺失'
    if type(exc) in (ValueError, CommandError) and str(exc):
        return str(exc)
    return '数据或本机目录异常'


def maintenance_row(client, p, flow, agents, checks, templates, definition, package, details):
    skill_id, problem = package
    lead = agents.get(p.get('lead_id'), {}).get('name', '见平台')
    row = p['title'], flow['name'], lead
    # 版本与内容差异不影响绑定身份。缺少可信 ID 时不能仅凭名称通过路由核对。
    binding = skill_id, None if skill_id else '操作包身份无法核实'
    reasons = ['共享操作包 · ' + problem if problem else f'共享操作包一致（v{checks.versions[SKILL]}）']
    try:
        role, local = maintenance_route(client, p, flow, agents, checks, templates, definition, binding)
    except READ_ERRORS as exc:
        reason = read_reason(exc)
        reasons.extend(['项目路由待核对 · ' + reason, '本机入口跳过，项目路由未通过'])
        result = (*row, '待核对', reason)
    else:
        if not role:
            return *row, '其他负责人', '仅展示'
        reasons.append('项目路由一致')
        difference = ''
        if local:
            try:
                plan = local_plan(client, p, *local)
                difference = plan.difference()
                reasons.append(f'本机入口 {plan.version} {difference or "一致"}')
            except READ_ERRORS as exc:
                difference = read_reason(exc)
                reasons.append('本机入口跳过 · ' + difference)
        else:
            reasons.append('本机入口不适用')
        result = (*row, role, '待核对' if problem or difference else '一致')
    details.setdefault(tuple(reasons), []).append(p['title'])
    return result


def check_operators(items, agents, flows, saved):
    for pid, item in saved.items():
        if item['role'] == OPERATOR:
            agent = agents.get(item['agent'])
            require(agent and agent_identity(agent)[0] == f'{OPERATOR}-{pid}', '已登记的运维维护员身份异常')
    for aid, agent in agents.items():
        key, _ = agent_identity(agent)
        if not (key or '').startswith(OPERATOR + '-'):
            continue
        pid = key.removeprefix(OPERATOR + '-')
        leads = {p['id'] for p in items.values() if p.get('lead_id') == aid}
        require(leads == {pid}, '运维维护员须独立负责原运维项目')
        project = items[pid]
        actual = flows.get(project.get('workflow_id'))
        require(project.get('lead_type') == 'agent' and actual and not actual['is_default']
                and [(s['status_key'], s['handler']) for s in actual['steps']
                     if (s.get('handler') or {}).get('type', 'none') != 'none']
                == [('todo', {'type': 'project_lead'})], '运维流程须仅在待办时交给本项目负责人')
        for flow in flows.values():
            if flow['is_default'] or set(flow.get('project_ids') or []) - {pid}:
                require(not any((step.get('handler') or {}).get('id') == aid for step in flow['steps']),
                        '其他项目的流程引用了独立运维维护员')


def projects(client, args, roles, engineering, versions):
    items = scoped(client, client('project', 'list'))
    chosen = [select(items.values(), n, ('id', 'title'), '项目') for n in args.names]
    require(len({p['id'] for p in chosen}) == len(chosen), '项目重复')
    if args.prepare:
        require(len(chosen) == 1, '请指定一个项目准备本机入口')
        p = chosen[0]
        return prepare(client, p, client('project', 'resource', 'list', p['id']),
                       client('daemon', 'status')['daemon_id'])
    templates, definition = declarations()
    agents = scoped(client, client('agent', 'list'))
    flows = scoped(client, client('workflow', 'list'))
    check_operators(items, agents, flows, load_state(client)['projects'])
    default = next((w for w in flows.values() if w['is_default']), None)
    package = None
    checks = EngineeringCheck(client, roles, engineering, versions)
    scope = chosen or list(items.values())
    print(f'正在核对 {len(scope)} 个项目的实际关联…', flush=True)
    rows, general = [], {}
    for index, p in enumerate(scope, 1):
        checking(index, len(scope), p['title'])
        flow = flows.get(p['workflow_id']) if p['workflow_id'] else default
        try:
            require(flow, '工作流不可见')
            marker = last_description_line(flow)
            if marker == workflow_marker(definition):
                if package is None:
                    package = operation_package(checks)
                row = maintenance_row(client, p, flow, agents, checks, templates, definition, package, general)
            else:
                tag = engineering_tag(flow, engineering)
                if tag is None:
                    row = existing_row(p, flow, agents)
                else:
                    row = checks.row(p, flow, agents, tag)
        except READ_ERRORS as exc:
            reason = read_reason(exc)
            lead = agents.get(p.get('lead_id'), {}).get('name', '见平台')
            row = p['title'], (flow or {}).get('name', '未知'), lead, '待核对', reason
        rows.append(row)
    summary(rows, checks.details, general)
    return int(any(row[-1] not in ('一致', '手动指派', '仅展示') for row in rows))
