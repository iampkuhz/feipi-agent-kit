"""原子建卡和按实际 Git 合入证据结卡。"""
import json
import os
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from commands.verify import REPO, merge_evidence, read_candidate
from lib.cli import CommandError, Multica, add_connection_options, run_json, select
from lib.config import CONFIG, load_json

FIELDS = ('repository', 'base', 'review')


def configure(args):
    if os.environ.get('MULTICA_TASK_ID'):
        raise CommandError('工单字段由管理员发布')
    client = Multica(args)
    config = load_json(CONFIG / 'delivery.json')
    properties = client('property', 'list')
    for key in FIELDS:
        field = config[key]
        matches = [item for item in properties if item['name'].casefold() == field['name'].casefold()]
        if matches:
            item = select(matches, field['name'], ('name',), '工单字段')
            if item.get('archived') or item['type'] != field['type']:
                raise CommandError(f'工单字段冲突：{field["name"]}')
            print(f'工单字段已存在：{field["name"]}')
        else:
            print(f'创建工单字段：{field["name"]}')
            if not args.preview:
                client('property', 'create', '--name', field['name'], '--type', field['type'],
                       '--description', field['description'])


def context_fields(client, issue, config):
    rows = client('issue', 'property', 'list', issue)
    return {key: row['value'] for key in FIELDS for row in rows
            if row['name'] == config[key]['name'] and row['type'] == 'text' and not row.get('archived')}


def create(args):
    client = Multica(args)
    project = str(UUID(args.project))
    if client('project', 'get', project)['workspace_id'] != client.workspace:
        raise CommandError('建卡项目与工作区不符')
    if not REPO.fullmatch(args.repo) or args.repo.split('/')[-1] in ('.', '..'):
        raise CommandError('交付仓库须为 GitHub OWNER/REPO')
    repo = run_json(['gh', 'api', f'repos/{args.repo}'])
    base = args.base or repo['default_branch']
    run_json(['gh', 'api', f'repos/{repo["full_name"]}/git/ref/heads/{quote(base, safe="/")}'])
    name = repo['full_name']
    description = Path(args.description_file).read_text(encoding='utf-8')
    if not description.strip() or not args.title.strip():
        raise CommandError('须提供明确的工单标题和验收说明')
    if args.preview:
        print(json.dumps({'project': project, 'repo': name, 'base': base, 'start': args.start}, ensure_ascii=False))
        return
    config = load_json(CONFIG / 'delivery.json')
    created = client('issue', 'create', '--project', project, '--title', args.title,
                     '--description-stdin', '--status', 'todo' if args.start else 'backlog',
                     '--pr-auto-complete', 'off',
                     '--property', f'{config["repository"]["name"]}={name}',
                     '--property', f'{config["base"]["name"]}={base}', data=description)
    print(json.dumps({'id': created['id'], 'identifier': created.get('identifier'),
                      'project': project, 'repo': name, 'base': base, 'status': created.get('status')},
                     ensure_ascii=False))


def delivery_context(client, args, config):
    current = client('issue', 'get', args.issue)
    if not current.get('project_id') or current['workspace_id'] != client.workspace:
        raise CommandError('验收需要属于当前工作区项目的工单')
    fields = context_fields(client, current['id'], config)
    if (fields.get('repository', args.repo).casefold() != args.repo.casefold()
            or (args.base and fields.get('base', args.base) != args.base)):
        raise CommandError('交付仓库或目标分支与工单记录不符')
    base = fields.get('base') or args.base
    if not base:
        raise CommandError('旧工单须传入已经确认的 --base')
    ready = select(client('issue-status', 'list'), config['ready_status_name'], ('name',), '待合入状态')['key']
    return current, fields, base, ready


def review(args):
    client = Multica(args)
    config = load_json(CONFIG / 'delivery.json')
    current, _, base, ready = delivery_context(client, args, config)
    issue = current['id']
    if current['status'] != 'in_review':
        raise CommandError('只有审核中工单可以提交独立验收回执')
    if (agent := os.environ.get('MULTICA_AGENT_ID')) and current.get('assignee_id') != agent:
        raise CommandError('工单已交给其他角色，不能写验收回执')
    workflow = client('project', 'workflow', 'get', current['project_id'])['workflow']
    if not any(row['status_key'] == 'in_review' and row.get('next_status_key') == ready
               for row in workflow['steps']):
        raise CommandError('项目未显式配置审核到待合入的接力')
    _, pr = read_candidate(args.repo, args.pr, base, args.head)
    if pr.get('state') != 'open' and pr.get('merged') is not True:
        raise CommandError('候选 PR 已关闭且未合入')
    evidence = {'repo': args.repo, 'pr': args.pr, 'base': base, 'head': args.head}
    if not args.preview:
        encoded = json.dumps(evidence, ensure_ascii=False)
        client('issue', 'property', 'set', issue, '--name', config['review']['name'],
               '--value', encoded, output=False)
        if context_fields(client, issue, config).get('review') != encoded:
            raise CommandError('验收回执写入读回不一致，未换列')
        client('issue', 'status', issue, ready, output=False)
        readback = client('issue', 'get', issue)
        if readback['status'] != ready and readback['status'] != 'done':
            raise CommandError('未读回待合入或协调席已结卡状态')
    print(json.dumps({**evidence, 'status': ready}, ensure_ascii=False))


def close(args):
    client = Multica(args)
    config = load_json(CONFIG / 'delivery.json')
    current, fields, base, ready = delivery_context(client, args, config)
    issue = current['id']
    if current['status'] not in (ready, 'done'):
        raise CommandError('代码卡须先经独立验收进入待合入')
    project_workflow = client('project', 'workflow', 'get', current['project_id'])['workflow']
    if not any(row['status_key'] == ready and row.get('next_status_key') == 'done'
               for row in project_workflow['steps']):
        raise CommandError('项目未配置待合入到 Done 的工程接力')
    linkage = client('issue', 'pull-requests', issue)
    if linkage.get('auto_complete', {}).get('issue_disabled') is not True:
        raise CommandError('代码卡须先关闭单卡的 PR 自动结卡')
    if fields.get('review'):
        receipt = json.loads(fields['review'])
        if (receipt['repo'].casefold(), receipt['pr'], receipt['base'], receipt['head']) != (
                args.repo.casefold(), args.pr, base, args.head):
            raise CommandError('仓库、PR、目标或 head 与独立验收回执不符')
    elif fields.get('repository') or not any(
            f'{row["repo_owner"]}/{row["repo_name"]}'.casefold() == args.repo.casefold()
            and row['number'] == args.pr and row.get('provider', 'github') == 'github'
            for row in linkage['pull_requests']):
        raise CommandError('缺少工单的独立验收回执')
    evidence = merge_evidence(args.repo, args.pr, base, args.head)
    if current['status'] != 'done' and not args.preview:
        if client('issue', 'get', issue)['status'] != ready:
            raise CommandError('合入核对期间卡片已换列，未结卡')
        client('issue', 'status', issue, 'done', '--no-start', output=False)
        if client('issue', 'get', issue)['status'] != 'done':
            raise CommandError('未读回工单 Done 状态')
    print(json.dumps({**evidence, 'issue_id': issue,
                      'status': current['status'] if args.preview else 'done'}, ensure_ascii=False))


def register(commands):
    entry = commands.add_parser('issue', help='按工程交付目标建卡和结卡')
    actions = entry.add_subparsers(dest='operation', required=True)
    installer = actions.add_parser('configure', help='安装原生工程交付字段')
    add_connection_options(installer)
    installer.set_defaults(run=configure)
    create_parser = actions.add_parser('create', help='原子设置分支和关闭 PR 自动结卡')
    add_connection_options(create_parser)
    create_parser.add_argument('--project', required=True)
    create_parser.add_argument('--repo', required=True, help='GitHub OWNER/REPO')
    create_parser.add_argument('--base', help='目标分支，默认使用仓库主干')
    create_parser.add_argument('--title', required=True)
    create_parser.add_argument('--description-file', required=True)
    create_parser.add_argument('--start', action='store_true', help='建为 Todo 并启动需求席')
    create_parser.set_defaults(run=create)
    for name, help_text, handler in (
        ('review', '保存独立验收回执并接力待合入', review),
        ('close', '核实工单的实际合入并结卡', close),
    ):
        delivery = actions.add_parser(name, help=help_text)
        add_connection_options(delivery)
        delivery.add_argument('issue')
        delivery.add_argument('--repo', required=True, help='GitHub OWNER/REPO')
        delivery.add_argument('--base', help='旧工单已经确认的目标分支')
        delivery.add_argument('--pr', required=True, type=int)
        delivery.add_argument('--head', required=True, help='独立验收确认的完整 SHA')
        delivery.set_defaults(run=handler)
