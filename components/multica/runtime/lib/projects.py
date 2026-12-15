"""通过工作区原生接口预览、逐项目切换及恢复。"""
from copy import deepcopy
from dataclasses import dataclass
from fcntl import flock, LOCK_EX, LOCK_NB

from lib.agents import agent_identity, skill_bindings_match
from lib.bindings import (MAINTAINER, OPERATOR, SKILL, adopt, agent_fields, check_current, check_route,
                          declarations, digest, identity, load_state, render, require, save_state, state_file)
from lib.cli import select
from lib.plan import read_selection
from lib.project_display import changes, checking, summary
from lib.skills import resolve_skill, skill_receipts
from lib.workflow import (apply_workflow, resolve_workflow, step_settings, workflow_marker,
                          workflow_version)


def scoped(client, rows):
    require(all(x['workspace_id'] == client.workspace for x in rows), '查询返回了其他工作区的数据')
    result = {x['id']: x for x in rows}
    require(len(result) == len(rows), '工作区存在重复对象')
    return result


def idle(client):
    daemon = client('daemon', 'status')
    require(daemon['status'] == 'running' and not any(daemon[k] for k in (
        'active_task_count', 'resource_wait_task_count', 'failed_terminal_report_count',
        'pending_terminal_report_count')), '执行机仍有任务或回报待处理，排空后重试')
    require(all(a['status'] == 'idle' for a in client('agent', 'list')), '工作区有非空闲 Agent，停止本批')
    return daemon['daemon_id']


def check_shared(saved, definition):
    if saved:
        require(not saved['is_default'], '不得替换默认流程')
        check_route(saved)
        require(workflow_version(saved) == definition['version'] and saved['name'] == definition['name']
                and step_settings(saved['steps']) == step_settings(definition['steps']),
                '共享维护流程版本或内容不符，须单独复核共享定义')


def issues(client, pid):
    rows = {}
    while True:
        page = client('issue', 'list', '--project', pid, '--limit', '100', '--offset', str(len(rows)),
                      '--fields', 'id,status,assignee_type,assignee_id')
        for issue in page['issues'] or []:
            require(issue['id'] not in rows, '工单分页发生漂移')
            rows[issue['id']] = issue
        if not page['has_more']:
            require(len(rows) == page['total'], '工单清单不完整')
            return digest(rows)
        require(page['issues'], '工单分页为空')


def migration(client, pid, target):
    dry = client('project', 'workflow', 'set', pid, target, '--dry-run')
    plan = dry['plan']
    require(dry['dry_run'] is True and plan['affected_issues'] == 0 and plan['required'] == []
            and sum(x['issue_count'] for x in plan['unchanged']) == plan['total_issues'],
            '切换会迁移工单或预览不完整，已停止')
    return plan


def set_skills(client, aid, ids):
    client('agent', 'skills', 'set', aid, '--skill-ids=' + ','.join(ids), output=False)
    require(skill_bindings_match(client('agent', 'skills', 'list', aid), ids), '工作区技能读回不一致')


def update_agent(client, aid, before, after, guard):
    both = sorted(set(before['skills'] + after['skills']))
    if both != before['skills']:
        set_skills(client, aid, both)
    if any(before[k] != after[k] for k in ('instructions', 'description')):
        if both != before['skills']:
            guard({**before, 'skills': both})
        client('agent', 'update', aid, '--instructions', after['instructions'],
               '--description', after['description'], output=False)
    if both != after['skills']:
        guard({**after, 'skills': both})
        set_skills(client, aid, after['skills'])


@dataclass
class Target:
    project: dict
    item: dict
    before: dict
    after: dict
    destination: str | None

    @property
    def changed(self):
        return self.before != self.after or self.project['workflow_id'] != self.destination


def plan_target(project, item, agent, resources, flows, roles, shared, skill, daemon, restore):
    pid = project['id']
    key = item['role'] if item else (OPERATOR if resources and resources[0]['resource_type'] == 'github_repo'
                                     else MAINTAINER)
    role = roles[key]
    pin = identity(project, agent, resources, role, daemon)
    current = flows[project['workflow_id']]
    if not item:
        require(not restore, '没有本机恢复记录')
        item = adopt(project, agent, current, key, pin)
    require(all(item[k] == v for k, v in pin.items()), '负责人、项目身份、资源或受保护字段已变更')
    original = flows[item['old_flow']]
    check_route(original, agent['id'])
    require(not original['is_default'] and set(original['project_ids'] or []) <= {pid}
            and digest(original['steps']) == item['old_steps'], '原流程已被修改或复用')
    require(current['id'] == item['old_flow'] or (shared and current['id'] == shared['id']), '线上项目已选择其他流程')
    before = agent_fields(agent)
    intended = render(pid, item, role, skill)
    check_current(item, before)
    if item.get('pending') and not restore and not item['pending']['restore']:
        require(item['pending']['after'] == intended,
                '上次恢复或变更未完成，请指定本项目执行 --restore')
    require((agent_identity(agent)[1] or 0) <= role['version'], '线上角色版本更高，禁止覆盖')
    dest = item['old_flow'] if restore else (shared or {}).get('id')
    return Target(project, item, before, item['original'] if restore else intended, dest)


def read_target(client, target, role, resource, daemon, expected, wid):
    pid, aid = target.project['id'], target.item['agent']
    p = client('project', 'get', pid)
    a = client('agent', 'get', aid)
    scoped(client, [p, a])
    require(p['id'] == pid and p['workflow_id'] == wid and a['id'] == aid and a['status'] == 'idle'
            and agent_fields(a) == expected, '项目或 Agent 与预期不符')
    pin = identity(p, a, resource, role, daemon)
    require(all(target.item[k] == v for k, v in pin.items()), '项目或受保护字段发生变化')


def exclusive(projects, flows, pid, aid):
    require({p['id'] for p in projects.values() if p['lead_id'] == aid} == {pid}, '维护员被多个项目共用')
    for flow in flows.values():
        if set(flow.get('project_ids') or []) - {pid}:
            require(not any((s.get('handler') or {}).get('id') == aid for s in flow['steps']),
                    '其他项目的流程也指向此维护员')


def execute(client, target, role, daemon, restore, state, shared, skill_map):
    p, item = target.project, target.item
    pid, aid = p['id'], item['agent']
    old, new = p['workflow_id'], target.destination
    prior_issues = issues(client, pid)
    dry = migration(client, pid, new) if old != new else None

    def guard(expected):
        # dry-run 可能耗时，写入时重读实际路由、项目约束和空闲状态。
        latest = scoped(client, client('workflow', 'list'))
        exclusive(scoped(client, client('project', 'list')), latest, pid, aid)
        require(digest(latest[item['old_flow']]['steps']) == item['old_steps'], '原流程在预览后发生变化')
        if shared:
            shared_now = latest[shared['id']]
            check_shared(shared_now, declarations()[1])
            require(set(shared_now.get('project_ids') or []) <= state['projects'].keys(), '共享流程出现未登记项目')
        now = scoped(client, client('skill', 'list'))
        require(all(now.get(sid) == skill_map[sid] for sid in set(target.before['skills'] + target.after['skills'])),
                '新旧技能在预览后发生变化')
        resources = client('project', 'resource', 'list', pid)
        require(idle(client) == daemon, '执行机身份已变更')
        read_target(client, target, role, resources, daemon, expected, old)

    guard(target.before)
    state['projects'][pid] = item
    item['pending'] = dict(before=target.before, after=target.after, restore=restore)
    save_state(client, state)
    update_agent(client, aid, target.before, target.after, guard)
    if dry is not None:
        require(migration(client, pid, new) == dry and issues(client, pid) == prior_issues, '工单清单已有变化')
        guard(target.after)
        client('project', 'workflow', 'set', pid, new, output=False)
    saved = client('project', 'workflow', 'get', pid)
    flow = saved['workflow']
    require(saved['project_id'] == pid and flow['workspace_id'] == client.workspace
            and flow['id'] == new and not saved['uses_default'], '项目流程读回不一致')
    check_route(flow, aid if restore else None)
    if restore:
        require(digest(flow['steps']) == item['old_steps'], '原工作流步骤发生变化')
    else:
        check_shared(flow, declarations()[1])
    read_target(client, target, role, client('project', 'resource', 'list', pid), daemon, target.after, new)
    require(issues(client, pid) == prior_issues, '项目工单状态或分派发生变化，停止后续批次')
    require(idle(client) == daemon, '执行机身份已变更')
    print(f"  ✓ {p['title']} · {flow['name']} · 负责人和挂载一致 · 迁移 0 项", flush=True)



def existing_row(p, flow, agents, roles, engineering, statuses):
    if flow['is_default']:
        require(not p.get('lead_id') and all(x['handler']['type'] == 'none' for x in flow['steps']),
                'Default 项目存在接手人，请复核')
        keys = ['general-task-executor']
        receiver, label = '手动指派', '通用执行员'
    elif (flow.get('description') or '').endswith(workflow_marker(engineering)):
        keys = [s['handler']['id'] for s in engineering['steps'] if s.get('handler')]
        receiver, label = '按阶段分派', '工程四席'
    else:
        return (p['title'], flow['name'], '未检查', '未管理', '跳过')
    ids = {}
    ready = True
    for k in keys:
        matches = [a for a in agents.values() if agent_identity(a)[0] == k]
        require(len(matches) == 1, f'未找到唯一的 {k}，请先运行 multica apply')
        a = matches[0]
        ids[k] = a['id']
        ready &= (agent_identity(a)[1] == roles[k]['version'] and a['instructions'] == roles[k]['instructions']
                  and {s['name'] for s in a['skills'] if s['enabled']} == set(roles[k]['workspace_skills']))
    if not flow['is_default']:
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


def projects(client, args, roles, engineering, versions):
    templates, definition = declarations()
    state = load_state(client)
    pins = state['projects']
    all_projects = scoped(client, client('project', 'list'))
    catalog = scoped(client, client('agent', 'list', '--include-archived'))
    agents = {k: a for k, a in catalog.items() if not a.get('archived_at')}
    flows = scoped(client, client('workflow', 'list'))
    default = next(w for w in flows.values() if w['is_default'])
    shared = resolve_workflow(client, definition)
    check_shared(shared, definition)
    require(not shared or set(shared.get('project_ids') or []) <= pins.keys(), '共享维护流程存在未登记项目，请先核查')
    require(pins.keys() <= all_projects.keys(), '已登记的项目缺失或已归档，请先核查')
    skills = client('skill', 'list')
    skill_map = scoped(client, skills)
    skill, receipt = resolve_skill(client, skills, SKILL, skill_receipts(client)[1])
    skill_ready = skill and receipt['version'] == versions[SKILL] and skill['workspace_id'] == client.workspace
    daemon = client('daemon', 'status')['daemon_id']
    client.load_runtimes()
    chosen = [select(all_projects.values(), s, ('id', 'title'), '项目') for s in args.names]
    require(len({p['id'] for p in chosen}) == len(chosen), '项目重复')
    require(not args.restore or len(chosen) == 1, '恢复时请指定一个项目')
    batch, candidates = [], []
    rows, statuses = [], None
    scope = chosen or list(all_projects.values())
    if args.restore:
        require(chosen[0]['id'] in pins, '该项目没有本机登记记录，无法恢复')
    print(f'正在比对 {len(scope)} 个项目的工作流、Agent 和技能绑定…', flush=True)
    for index, p in enumerate(scope, 1):
        checking(index, len(scope), p['title'])
        pid = p['id']
        flow = flows[p['workflow_id']] if p['workflow_id'] else default
        if pid not in pins and (flow['is_default'] or p['visibility'] != 'private'):
            if not flow['is_default'] and statuses is None:
                statuses = client('issue-status', 'list')
            rows.append(existing_row(p, flow, agents, roles, engineering, statuses))
            continue
        agent = agents.get(p['lead_id'])
        require(agent and agent['runtime_id'] in client.runtime_candidates, f"{p['title']} 缺少本机在线负责人")
        exclusive(all_projects, flows, pid, agent['id'])
        resources = client('project', 'resource', 'list', pid)
        target = plan_target(p, pins.get(pid), agent, resources, flows, templates, shared,
                             (skill or {}).get('id', SKILL), daemon, args.restore)
        key = target.item['role']
        require(not any(a['id'] != agent['id'] and (
                a['name'].casefold() == agent['name'].casefold() or agent_identity(a)[0] == f'{key}-{pid}')
                        for a in catalog.values()), '有同名或同键的其他 Agent，含归档对象')
        require(all(x in skill_map for x in target.item['original']['skills']), '原技能缺失，无法保障恢复')
        role_label = f"{templates[key]['name']} v{templates[key]['version']}"
        info = (p['title'], flow['name'], agent['name'], role_label)
        action = '拟回退' if args.restore else ('待更新' if pid in pins else '待登记')
        if target.item.get('pending') and not chosen:
            rows.append((*info, '待续办'))
            continue
        require(args.restore or not target.item.get('pending', {}).get('restore'), '恢复中断，请使用 --restore 继续')
        if not target.changed and not args.restore and not target.item.get('pending'):
            action = '一致'
        elif not chosen and pid not in pins:
            candidates.append(target)
            action = f'可登记 [{len(candidates)}]'
        rows.append((*info, action))
        if (target.changed or args.restore or target.item.get('pending')) and (chosen or pid in pins):
            batch.append(target)
    summary(rows, applying=args.apply)
    if not skill_ready:
        print(f'前置步骤  ./workbench multica apply 发布 {SKILL} v{versions[SKILL]}')
    if getattr(args, 'preview', False) or not (args.apply or args.restore):
        changes(batch + candidates, flows, definition, skill_map, args.restore)
        print('本次只读，未写入任何配置。')
        return
    require(not any(row[-1] == '待发布' for row in rows), '共享角色仍待发布，请先运行 ./workbench multica apply')
    if candidates and args.apply:
        selection = read_selection('新增登记序号（用空格分隔，回车仅更新已登记项目）：')
        if selection is None:
            print('已取消。')
            return
        numbers = selection.replace(',', ' ').replace('，', ' ').split()
        options = {str(i): item for i, item in enumerate(candidates, 1)}
        require(len(set(numbers)) == len(numbers) and set(numbers) <= options.keys(), '请选择有效且不重复的序号')
        batch.extend(options[number] for number in numbers)
    if not batch:
        print('没有需要写入的项目。')
        return
    require(skill_ready, '操作技能尚未就绪')
    batch.sort(key=lambda t: t.item['role'] == OPERATOR)
    changes(batch, flows, definition, skill_map, args.restore)
    if len(batch) > 1:
        print('执行顺序  ' + ' → '.join(t.project['title'] for t in batch))
    print('如需迁移工单，工具会停止。')
    print(f'本机私有配置  {state_file(client)}')
    if not shared and not args.restore:
        print(f"先创建共享 Workflow「{definition['name']}」v{definition['version']}")
    prompt = '确认恢复登记前的配置并移除本机登记？[y/N] ' if args.restore else '确认执行以上变更？[y/N] '
    if read_selection(prompt) not in ('y', 'yes'):
        print('已取消。')
        return

    with state_file(client).with_suffix('.lock').open('a') as lock:
        flock(lock, LOCK_EX | LOCK_NB)
        require(load_state(client) == state and idle(client) == daemon, '本机配置或执行机已变化')
        require(resolve_workflow(client, definition) == shared, '共享流程在确认后发生变化')
        if not shared and not args.restore:
            apply_workflow(client, {}, definition, None)
            shared = resolve_workflow(client, definition)
            require(shared, '未找到新建的项目维护流程')
            check_shared(shared, definition)
        for n, target in enumerate(batch, 1):
            pid = target.project['id']
            item = target.item
            print(f"[{n}/{len(batch)}] {target.project['title']} · 校验身份和迁移计划", flush=True)
            if not args.restore:
                target.destination = shared['id']
            execute(client, target, templates[item['role']], daemon, args.restore, state, shared, skill_map)
            del item['pending']
            if args.restore:
                del pins[pid]
            else:
                item['installed'] = target.after
            save_state(client, state)
    if args.restore:
        print('已恢复登记前的维护配置，已移除此项目的本机登记和恢复记录。')
    else:
        print(f'完成 {len(batch)} 项。私有配置与恢复记录位于 {state_file(client)}')
