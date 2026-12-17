"""只读观察平台路由。选定单个项目时可准备其本机执行入口。"""
from copy import deepcopy
import subprocess

from lib.agents import agent_identity, resolve_agent
from lib.bindings import (MAINTAINER, OPERATOR, SKILL, agent_fields, declarations, identity,
                          load_state, render, require)
from lib.cli import CommandError, select
from lib.local_project import local_plan, prepare
from lib.maintenance_release import validate_flow
from lib.project_display import checking, summary
from lib.skills import resolve_skill, skill_receipts
from lib.workflow import last_description_line, step_settings, workflow_marker, workflow_version


def scoped(client, rows):
    require(all(x['workspace_id'] == client.workspace for x in rows), '查询返回了其他工作区的数据')
    result = {x['id']: x for x in rows}
    require(len(result) == len(rows), '工作区存在重复对象')
    return result


def existing_row(p, flow, agents, roles, engineering, statuses):
    if flow['is_default']:
        lead = agents.get(p.get('lead_id'))
        receiver = lead['name'] if lead else ('其他负责人' if p.get('lead_id') else '手动指派')
        manual = all((x.get('handler') or {}).get('type', 'none') == 'none' for x in flow['steps'])
        return (p['title'], flow['name'], receiver, '平台默认', '手动指派' if manual else '请核对')
    elif last_description_line(flow) == workflow_marker(engineering):
        keys = [s['handler']['id'] for s in engineering['steps'] if s.get('handler')]
        receiver, label = '按阶段分派', '工程四席'
    else:
        return (p['title'], flow['name'], agents.get(p.get('lead_id'), {}).get('name', '见平台'), '自定义', '仅展示')
    ids = {}
    ready = True
    for k in keys:
        matches = [a for a in agents.values() if agent_identity(a)[0] == k]
        require(len(matches) == 1, f'未找到唯一的 {k}，请先运行 multica apply')
        a = matches[0]
        ids[k] = a['id']
        ready &= (agent_identity(a)[1] == roles[k]['version'] and a['instructions'] == roles[k]['instructions']
                  and {s['name'] for s in a['skills'] if s['enabled']} == set(roles[k]['workspace_skills']))
    expected = deepcopy(engineering['steps'])
    for step in expected:
        if step.get('handler'):
            step['handler']['id'] = ids[step['handler']['id']]
        if step.get('new_status'):
            row = select(statuses, step['new_status']['name'], ('name',), '工程状态')
            # 仅解析已有状态，预览不得调用建状态接口。
            alias = step.pop('new_status')['key']
            step['status_key'] = row['key']
            for other in expected:
                for field in ('next_status_key', 'back_status_key'):
                    if other.get(field) == alias:
                        other[field] = row['key']
    ready &= (workflow_version(flow) == engineering['version']
              and step_settings(expected) == step_settings(flow['steps']))
    return (p['title'], flow['name'], receiver, label, '一致' if ready else '待发布')


def maintenance_row(client, p, flow, agents, roles, templates, definition, daemon, skill_id):
    pid = p['id']
    agent = agents.get(p.get('lead_id'))
    require(agent and p['lead_type'] == 'agent', '请在平台核对负责人')
    require(not flow['is_default'] and workflow_version(flow) == definition['version']
            and flow['name'] == definition['name']
            and step_settings(flow['steps']) == step_settings(definition['steps']), '维护流程有差异')
    key, version = agent_identity(agent)
    if key == 'general-task-executor':
        from lib.routes import executor
        resources = client('project', 'resource', 'list', pid)
        executor(client, p, agent, resources, 'daily' if resources else 'news')
        require(skill_id and any(s['id'] == skill_id for s in agent['skills']), '平台操作包待更新')
        return p['title'], flow['name'], agent['name'], f'{key} v{version}', '一致'
    if key != MAINTAINER and key != f'{OPERATOR}-{pid}':
        return p['title'], flow['name'], agent['name'], '其他负责人', '仅展示'
    require(skill_id and agent['runtime_id'] in client.runtime_candidates and agent['runtime_bound']
            and agent['runtime_mode'] == 'local' and agent['visibility'] == agent['permission_mode'] == 'private'
            and agent['max_concurrent_tasks'] == 1 and not agent.get('invocation_targets')
            and len(agent['skills']) == 1 and agent['skills'][0]['enabled']
            and agent['skills'][0]['id'] == skill_id, '执行机、权限或技能异常')
    resources = client('project', 'resource', 'list', pid)
    if key == MAINTAINER:
        role = roles[key]
        shared = resolve_agent(client, list(agents.values()), key, role)
        require(shared and shared['id'] == agent['id'], '项目负责人须匹配唯一的共享维护员')
        require(version == role['version'] and agent['name'] == role['name']
                and role['workspace_skills'] == [SKILL] and not agent.get('custom_env_key_count')
                and agent['instructions'] == role['instructions'], '共享角色有差异')
        _, current, content = local_plan(client, p, resources, daemon)
        require(current == content, '本机入口待准备')
    else:
        # 运维角色的专属约束仍从受保护的记录核验。业务项目不读历史登记。
        role = templates[OPERATOR]
        pin = identity(p, agent, resources, role)
        item = load_state(client)['projects'].get(pid)
        require(item and item['role'] == OPERATOR and not item.get('pending')
                and all(item[k] == v for k, v in pin.items())
                and agent_fields(agent) == item['installed'] == render(pid, item, role, skill_id),
                '运维保护字段或指令有差异')
    return p['title'], flow['name'], agent['name'], f"{role['name']} v{version}", '一致'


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
    statuses, daemon, skill_id = None, None, None
    scope = chosen or list(items.values())
    print(f'正在核对 {len(scope)} 个项目的实际关联…', flush=True)
    rows = []
    for index, p in enumerate(scope, 1):
        checking(index, len(scope), p['title'])
        flow = flows.get(p['workflow_id']) if p['workflow_id'] else default
        try:
            require(flow, '工作流不可见')
            marker = last_description_line(flow)
            if marker == workflow_marker(definition):
                actual = definition
                if '[maintenance scope:' in flow['description']:
                    validate_flow(flow, definition)
                if daemon is None:
                    daemon = client('daemon', 'status')['daemon_id']
                    client.load_runtimes()
                    skill, receipt = resolve_skill(client, client('skill', 'list'), SKILL, skill_receipts(client)[1])
                    if skill and skill['workspace_id'] == client.workspace and receipt['version'] == versions[SKILL]:
                        skill_id = skill['id']
                row = maintenance_row(client, p, flow, agents, roles, templates, actual, daemon, skill_id)
            else:
                if statuses is None and last_description_line(flow) == workflow_marker(engineering):
                    statuses = client('issue-status', 'list')
                row = existing_row(p, flow, agents, roles, engineering, statuses)
        except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            reason = str(exc) if type(exc) in (ValueError, CommandError) else '数据或本机目录异常'
            lead = agents.get(p.get('lead_id'), {}).get('name', '见平台')
            row = p['title'], (flow or {}).get('name', '未知'), lead, '待核对', reason
        rows.append(row)
    summary(rows)
    return int(any(row[-1] not in ('一致', '手动指派', '仅展示') for row in rows))
