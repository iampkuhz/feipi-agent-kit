"""workbench multica workflow。"""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from lib.agents import resolve_agents
from lib.cli import CommandError, Multica, add_target_options, select
from lib.config import agent_configs, workflow_steps


def resolve_statuses(client, steps, preview):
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
            actual = key
            if not preview:
                created = client('issue-status', 'create', '--name', name, '--key', key,
                                 '--category', category, '--color', status['color'])
                actual = created['key']
        aliases[key] = actual
        step['status_key'] = actual
    for step in steps:
        for field in ('next_status_key', 'back_status_key'):
            if step.get(field) in aliases:
                step[field] = aliases[step[field]]


def run(args):
    if os.environ.get('MULTICA_TASK_ID') or os.environ.get('MULTICA_TOKEN', '').startswith('mat_'):
        raise CommandError('Workflow 配置应在管理员终端发布')
    name = args.name.strip()
    if not name or name.casefold() == 'default':
        raise CommandError('请填写独立的 Workflow 名称')
    steps = workflow_steps(args.definition)
    references = {step['handler']['id'] for step in steps if step.get('handler')}
    client = Multica(args)
    available = agent_configs(client.runtime['provider'], args.name_prefix)
    if references - available.keys():
        raise CommandError('Workflow 引用了当前 runtime 未声明的角色')
    agents = resolve_agents(client, {key: available[key] for key in sorted(references)}, {})
    for step in steps:
        if handler := step.get('handler'):
            handler['id'] = agents[handler['id']]['id']

    project = None
    if args.project:
        project = str(UUID(args.project))
        actual = client('project', 'get', project)
        if actual.get('id') != project or actual.get('workspace_id') != client.workspace:
            raise CommandError('项目与目标工作区不一致')
    rows = client('workflow', 'list')
    current = (select(rows, name, ('name',), 'Workflow')
               if any(row['name'].casefold() == name.casefold() for row in rows) else None)
    if current and (current.get('is_default') or set(current.get('project_ids') or []) - {project}):
        raise CommandError('Workflow 已在使用。指定其唯一绑定项目，或使用独立 Workflow 名称')
    print(f'{"更新" if current else "创建"}工程 Workflow：{name}')
    if project:
        print(f'绑定项目：{project}')
    resolve_statuses(client, steps, args.preview)
    if args.preview:
        return
    with TemporaryDirectory(prefix='multica-workflow-') as directory:
        path = Path(directory) / 'steps.json'
        path.write_text(json.dumps(steps, ensure_ascii=False), encoding='utf-8')
        if current:
            workflow_id = current['id']
            client('workflow', 'update', workflow_id, '--steps-file', str(path), output=False)
        else:
            created = client('workflow', 'create', '--name', name, '--steps-file', str(path))
            workflow_id = str(UUID(created['id']))
    if project:
        client('project', 'workflow', 'set', project, workflow_id, output=False)
    print(f'Workflow 应用成功：{workflow_id}')


def register(commands):
    entry = commands.add_parser('workflow', help='管理工程 Workflow 和项目绑定')
    parser = entry.add_subparsers(dest='operation', required=True).add_parser('apply', help='安装 Workflow 并可绑定项目')
    add_target_options(parser)
    parser.add_argument('--definition', default='engineering', help='配置文件键，默认 engineering')
    parser.add_argument('--name', required=True, help='线上 Workflow 名称')
    parser.add_argument('--project', help='绑定到指定项目 UUID')
    parser.set_defaults(run=run)
