"""发布工作区工程 Workflow。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from lib.cli import CommandError, select
from lib.config import workflow_steps


def resolve_statuses(client, steps):
    custom = [step for step in steps if step.get('new_status')]
    if not custom:
        return
    catalog = client('issue-status', 'list')
    aliases = {}
    for step in custom:
        status = step.pop('new_status')
        key, name, category = status['key'], status['name'], status['category']
        matches = [row for row in catalog if row.get('name') == name and not row.get('archived_at')]
        allowed_categories = {category, 'in_progress'} if category == 'started' else {category}
        if len(matches) > 1 or (matches and matches[0]['category'] not in allowed_categories):
            raise CommandError(f'状态目录中的名称或类别冲突：{name}')
        if matches:
            actual = matches[0]['key']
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


def apply_workflow(client, agents, workflows):
    name = 'Feipi Agent Kit · 原生审查与交付'
    description = 'Kit 工程四席通过原生状态接力，按工单协作 Skill 核实交付目标和合入证据。'
    steps = workflow_steps()
    for step in steps:
        if handler := step.get('handler'):
            handler['id'] = agents[handler['id']]
    resolve_statuses(client, steps)
    rows = [row for row in workflows if row['name'].casefold() == name.casefold()]
    current = select(rows, name, ('name',), 'Workflow') if rows else None
    if current and current.get('is_default'):
        raise CommandError('工程 Workflow 不得覆盖平台 Default')
    if current:
        saved = client('workflow', 'get', current['id'])
        if saved.get('description') == description and step_settings(saved['steps']) == step_settings(steps):
            print(f'工程 Workflow 已同步：{name}（{current["id"]}）')
            return
    with TemporaryDirectory(prefix='multica-workflow-') as directory:
        path = Path(directory) / 'steps.json'
        path.write_text(json.dumps(steps, ensure_ascii=False), encoding='utf-8')
        if current:
            workflow_id = current['id']
            client('workflow', 'update', workflow_id, '--description', description,
                   '--steps-file', str(path), output=False)
        else:
            created = client('workflow', 'create', '--name', name, '--description', description,
                             '--steps-file', str(path))
            workflow_id = str(UUID(created['id']))
    saved = client('workflow', 'get', workflow_id)
    if (saved['workspace_id'] != client.workspace or saved.get('description') != description
            or step_settings(saved['steps']) != step_settings(steps)):
        raise CommandError('工程 Workflow 读回结果与声明不符')
    print(f'工程 Workflow 已应用：{name}（{workflow_id}）')
