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
    route = {s['status_key']: s for s in current['steps']}
    if len(route) != len(current['steps']) or not {'in_progress', 'done'} <= route.keys():
        raise CommandError('原工程 Workflow 缺少步骤或有重复步骤')
    handlers = {s.get('status_key') or s['new_status']['key']: s.get('handler') for s in steps}
    for key, role, target, back in (('in_review', 'in_review', actual, 'in_progress'),
                                    (actual, 'delivery', 'done', 'in_review')):
        saved = route.get(key, {})
        handler = handlers.get(role) or {}
        if (not handler.get('id') or saved.get('handler') != handler or saved.get('route_by_instructions')
                or saved.get('next_status_key') != target or saved.get('back_status_key') != back):
            raise CommandError('原工程 Workflow 的交付路由或接手人不符')
    if any(s['status_key'] != 'in_review' and actual in (s.get(k) for k in ROUTE_FIELDS)
           for s in current['steps']):
        raise CommandError('原工程 Workflow 有其他步骤指向交付列')


def check_status_references(client, current, actual):
    flows = client('workflow', 'list')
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


def check_delivery_status(client, current, steps, catalog, row):
    occupied = {s['status_key'] for s in (current or {}).get('steps', [])} & DELIVERY_KEYS
    if row is None:
        if occupied:
            raise CommandError('状态目录缺少原工程 Workflow 的交付列')
        return
    actual = row['key']
    if (actual not in DELIVERY_KEYS or occupied - {actual} or row.get('is_system')
            or sum(item['key'] == actual for item in catalog) != 1):
        raise CommandError('状态目录与原工程 Workflow 的交付键冲突')
    if actual in LEGACY_DELIVERY_KEYS and occupied:
        check_delivery_route(current, steps, actual)
    if row['name'] == 'Delivery':
        return
    if (row['name'] != '待合入' or actual not in LEGACY_DELIVERY_KEYS or not occupied
            or any(item['name'].casefold() == actual for item in catalog)):
        raise CommandError('状态标识已被其他阶段占用')
    check_status_references(client, current, actual)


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


def resolve_workflow(client, definition):
    workflows = client('workflow', 'list')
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
    if (saved.get('id') != workflow_id or saved.get('workspace_id') != client.workspace
            or saved.get('is_default')):
        raise CommandError(f'无法核实此工作区的工程 Workflow：{definition["name"]}')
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
    if status_plan and resolve_workflow(client, definition) != current:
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
    if (saved.get('id') != workflow_id or saved['workspace_id'] != client.workspace
            or saved.get('name') != name or saved.get('description') != description
            or step_settings(saved['steps']) != step_settings(steps)):
        raise CommandError(f'{name} Workflow 读回结果与声明不符')
