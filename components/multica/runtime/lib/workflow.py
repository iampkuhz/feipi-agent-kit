"""发布工作区工程 Workflow。"""
from copy import deepcopy
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import UUID

from lib.cli import CommandError

WORKFLOW_KEY_PREFIX = '[workbench workflow key: '
VERSION_MARKER = re.compile(r'\[workbench workflow version: ([1-9][0-9]*)\]')
LEGACY_NAMES = {'kit-engineering': 'Feipi Agent Kit · 原生审查与交付'}
LEGACY_DELIVERY_KEYS = {'started_2', 'engineering_merge_ready'}
DELIVERY_KEYS = LEGACY_DELIVERY_KEYS | {'delivery'}
ROUTE_FIELDS = ('next_status_key', 'back_status_key')


def check_delivery_route(current, steps, actual):
    # 旧工程声明和 v4 的四席路由一致。指令文本随版本变化，不用它判断归属。
    def routes(items, aliases):
        result = []
        for step in items:
            key = step.get('status_key') or step['new_status']['key']
            handler = step.get('handler') or {}
            kind = handler.get('type', 'none')
            if step.get('route_by_instructions') or (kind == 'agent' and not handler.get('id')):
                raise CommandError('无法核实工程 Workflow 的固定路由和接手人')
            links = [aliases.get(step.get(k), step.get(k)) for k in ROUTE_FIELDS]
            result.append((aliases.get(key, key), kind, handler.get('id'), *links))
        return result

    if routes(current['steps'], {}) != routes(steps, {'delivery': actual}):
        raise CommandError('原工程 Workflow 的步骤、路由或接手人不符')


def check_status_references(flows, current, actual):
    if [f['steps'] for f in flows if f['id'] == current['id']] != [current['steps']]:
        raise CommandError('无法核实原工程 Workflow，请重新运行 apply')
    for flow in flows:
        if flow['id'] == current['id']:
            continue
        for step in flow['steps']:
            # 平台创建状态时会把空列加入 Default。有接手人、指令或路由的列仍需保护。
            if (flow.get('is_default') and step['status_key'] == actual
                    and (step.get('handler') or {}).get('type', 'none') == 'none'
                    and not step.get('instructions') and not step.get('route_by_instructions')
                    and not any(step.get(field) for field in ROUTE_FIELDS)):
                continue
            if any(step.get(field) == actual for field in ('status_key', *ROUTE_FIELDS)):
                raise CommandError('其他 Workflow 正在使用待合入状态，不能自动改名')


def visible_projects(flow):
    ids = flow.get('project_ids')
    if (not isinstance(ids, list) or not all(isinstance(key, str) and key.strip() for key in ids)
            or len(set(ids)) != len(ids)):
        raise CommandError('工程 Workflow 项目关联回读不完整，请先核对可见项目，勿重绑')
    return sorted(ids)


def check_projects(current, flows, *details):
    # v0.15.0 的详情查询在可见性查询失败时可能少报项目，用列表独立查回。
    listed = [flow for flow in flows if flow['id'] == current['id']]
    before = visible_projects(current)
    if len(listed) != 1:
        raise CommandError('无法从列表核实工程 Workflow 项目关联，请先查回')
    for item in (listed[0], *details):
        if (not isinstance(item, dict) or item.get('id') != current['id']
                or item.get('workspace_id') != current.get('workspace_id')
                or visible_projects(item) != before):
            raise CommandError('无法确认工程 Workflow 项目关联未变，已停止发布，请先核对可见项目，勿重绑')


def check_delivery_status(client, current, steps, catalog, row):
    flows = client('workflow', 'list') if current else []
    if current:
        check_projects(current, flows)
    existing = (current or {}).get('steps', [])
    if row is None:
        if existing:
            raise CommandError('状态目录缺少原工程 Workflow 的交付列')
        return
    actual = row['key']
    if (actual not in DELIVERY_KEYS or row.get('is_system')
            or sum(item['key'] == actual for item in catalog) != 1):
        raise CommandError('状态目录与原工程 Workflow 的交付键冲突')
    if existing:
        check_delivery_route(current, steps, actual)
    if row['name'] == 'Delivery':
        return
    if (row['name'] != '待合入' or actual not in LEGACY_DELIVERY_KEYS or not existing
            or any(item['name'].casefold() == actual for item in catalog)):
        raise CommandError('状态标识已被其他阶段占用')
    check_status_references(flows, current, actual)


def plan_statuses(client, steps, current, expected=None):
    custom = [step['new_status'] for step in steps if step.get('new_status')]
    if not custom:
        return {}
    catalog = client('issue-status', 'list', '--include-archived')
    plan = {}
    for status in custom:
        key, name, category = status['key'], status['name'], status['category']
        delivery = key == 'delivery' and name == 'Delivery'
        names = {name.casefold(), '待合入'} if delivery else {name.casefold()}
        matches = [row for row in catalog if row['key'] == key or
                   (not row.get('archived_at') and row['name'].casefold() in names)]
        allowed = {category, 'in_progress'} if category == 'started' else {category}
        row = matches[0] if matches else None
        if len(matches) > 1 or (row and (row.get('archived_at') or row['category'] not in allowed)):
            raise CommandError(f'状态目录中的名称或类别冲突：{name}')
        if delivery:
            check_delivery_status(client, current, steps, catalog, row)
        elif row and row['name'] != name:
            raise CommandError('状态标识已被其他阶段占用')
        plan[key] = row
    if expected is not None and plan != expected:
        raise CommandError('状态目录在确认后发生变化，请重新运行 apply')
    return plan


def resolve_statuses(client, steps, current=None, expected=None):
    plan = plan_statuses(client, steps, current, expected)
    aliases = {}
    for step in steps:
        status = step.pop('new_status', None)
        if not status:
            continue
        key, name = status['key'], status['name']
        row = plan[key]
        if row:
            actual = row['key']
            if row['name'] != name:
                client('issue-status', 'update', actual, '--name', name, output=False)
                saved = [item for item in client('issue-status', 'list')
                         if not item.get('archived_at') and (item['key'] == actual or item['name'] == name)]
                if (len(saved) != 1 or saved[0]['name'] != name
                        or any(saved[0].get(k) != row.get(k) for k in ('id', 'key', 'category'))):
                    raise CommandError('Delivery 改名未核实')
        else:
            print(f'创建工作区状态：{name}（{key}）')
            created = client('issue-status', 'create', '--name', name, '--key', key,
                             '--category', status['category'], '--color', status['color'])
            if created['key'] != key:
                raise CommandError(f'创建的工作区状态键与声明不符：{key}')
            actual = key
        aliases[key] = actual
        step['status_key'] = actual
    for step in steps:
        for field in ROUTE_FIELDS:
            if step.get(field) in aliases:
                step[field] = aliases[step[field]]


def step_settings(steps):
    return [(step['status_key'], (step.get('handler') or {}).get('type', 'none'),
             (step.get('handler') or {}).get('id'), step.get('instructions') or '',
             step.get('next_status_key') or '', step.get('back_status_key') or '') for step in steps]


def workflow_marker(definition):
    return f'{WORKFLOW_KEY_PREFIX}{definition["key"]}]'


def last_description_line(workflow):
    lines = (workflow.get('description') or '').rstrip().splitlines()
    return lines[-1] if lines else ''


def workflow_version(workflow):
    lines = (workflow.get('description') or '').rstrip().splitlines()
    marker = VERSION_MARKER.fullmatch(lines[-2]) if len(lines) > 1 else None
    return int(marker[1]) if marker and lines[-1].startswith(WORKFLOW_KEY_PREFIX) else None


def resolve_workflow(client, definition, workflows=None, *, project_baseline=None):
    if workflows is None:
        workflows = client('workflow', 'list')
    if project_baseline is not None:
        check_projects(project_baseline, workflows)
    marker = workflow_marker(definition)
    matches = [row for row in workflows if last_description_line(row) == marker]
    legacy_name = LEGACY_NAMES.get(definition['key'], '').casefold()
    if not matches and legacy_name:
        # 迁移旧版 apply 发布的对象，首次改声明名称时也沿用原 UUID。
        matches = [row for row in workflows if row['name'].casefold() == legacy_name
                   and not last_description_line(row).startswith(WORKFLOW_KEY_PREFIX)]
    if len(matches) > 1:
        raise CommandError(f'工作区中有多个 Workflow 对应 {definition["key"]}')
    workflow_id = str(UUID(matches[0]['id'])) if matches else None
    if any(row['name'].casefold() == definition['name'].casefold() and row['id'] != workflow_id
           for row in workflows):
        raise CommandError(f'工作区已有同名 Workflow：{definition["name"]}')
    if workflow_id is None:
        return None
    saved = client('workflow', 'get', workflow_id)
    if (not isinstance(saved, dict) or saved.get('id') != workflow_id
            or saved.get('workspace_id') != client.workspace
            or saved.get('is_default')):
        raise CommandError(f'无法核实此工作区的工程 Workflow：{definition["name"]}')
    projects = saved.get('project_ids')
    if (definition['key'] == 'kit-engineering' and isinstance(projects, list)
            and all(isinstance(i, str) for i in projects)):
        saved = dict(saved, project_ids=sorted(projects))
    return saved


def workflow_steps(definition, agents, *, planning=False):
    steps = deepcopy(definition['steps'])
    for step in steps:
        handler = step.get('handler')
        if handler and handler['type'] == 'agent':
            role = handler['id']
            handler['id'] = agents.get(role) if planning else agents[role]
    return steps


def apply_workflow(client, agents, definition, current, *, status_plan=None):
    name = definition['name']
    description = (f'{definition["description"]}\n\n[workbench workflow version: {definition["version"]}]\n'
                   f'{workflow_marker(definition)}')
    steps = workflow_steps(definition, agents)
    if status_plan and resolve_workflow(client, definition, project_baseline=current) != current:
        raise CommandError('Workflow 在确认后发生变化，请重新运行 apply')
    resolve_statuses(client, steps, current, status_plan)
    if (current and current['name'] == name and current.get('description') == description
            and step_settings(current['steps']) == step_settings(steps)):
        return
    with TemporaryDirectory(prefix='multica-workflow-') as directory:
        path = Path(directory) / 'steps.json'
        path.write_text(json.dumps(steps, ensure_ascii=False), encoding='utf-8')
        if current:
            workflow_id = current['id']
            client('workflow', 'update', workflow_id, '--name', name, '--description', description,
                   '--steps-file', str(path), output=False)
        else:
            created = client('workflow', 'create', '--name', name, '--description', description,
                             '--steps-file', str(path))
            workflow_id = str(UUID(created['id']))
    saved = client('workflow', 'get', workflow_id)
    if current and definition['key'] == 'kit-engineering':
        check_projects(current, client('workflow', 'list'), saved)
    if (saved.get('id') != workflow_id or saved['workspace_id'] != client.workspace
            or saved.get('name') != name or saved.get('description') != description
            or step_settings(saved['steps']) != step_settings(steps)):
        raise CommandError(f'{name} Workflow 读回结果与声明不符')
