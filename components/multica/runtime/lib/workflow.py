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


def resolve_statuses(client, steps, current=None):
    custom = [step for step in steps if step.get('new_status')]
    if not custom:
        return
    catalog = client('issue-status', 'list')
    aliases = {}
    for step in custom:
        status = step.pop('new_status')
        key, name, category = status['key'], status['name'], status['category']
        matches = [row for row in catalog if not row.get('archived_at') and
                   (row.get('name') == name or row.get('key') == key or
                    (key == 'delivery' and row.get('name') == '待合入'))]
        allowed_categories = {category, 'in_progress'} if category == 'started' else {category}
        if len(matches) > 1 or (matches and matches[0]['category'] not in allowed_categories):
            raise CommandError(f'状态目录中的名称或类别冲突：{name}')
        if matches:
            actual = matches[0]['key']
            if matches[0]['name'] != name:
                route = {s['status_key']: s for s in (current or {}).get('steps', [])}
                if (key != 'delivery' or matches[0]['name'] != '待合入' or actual != 'started_2'
                        or route.get('in_review', {}).get('next_status_key') != actual
                        or route.get(actual, {}).get('next_status_key') != 'done'
                        or route[actual].get('handler') != step.get('handler')):
                    raise CommandError('状态标识已被其他阶段占用')
                client('issue-status', 'update', actual, '--name', name, output=False)
                saved = [row for row in client('issue-status', 'list')
                         if row['key'] == actual and row['name'] == name and not row.get('archived_at')]
                if len(saved) != 1:
                    raise CommandError('Delivery 改名未核实')
        else:
            if any(row['key'] == key for row in catalog):
                raise CommandError(f'状态目录中已使用此状态键：{key}')
            print(f'创建工作区状态：{name}（{key}）')
            created = client('issue-status', 'create', '--name', name, '--key', key,
                             '--category', category, '--color', status['color'])
            actual = created['key']
        aliases[key] = actual
        step['status_key'] = actual
    for step in steps:
        for field in ('next_status_key', 'back_status_key'):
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


def apply_workflow(client, agents, definition, current):
    name = definition['name']
    description = (f'{definition["description"]}\n\n[workbench workflow version: {definition["version"]}]\n'
                   f'{workflow_marker(definition)}')
    steps = deepcopy(definition['steps'])
    for step in steps:
        handler = step.get('handler')
        if handler and handler['type'] == 'agent':
            handler['id'] = agents[handler['id']]
    resolve_statuses(client, steps, current)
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
