"""只读核对工程交接，按授权记录独立验收或核实合入。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote

DEFINITION = json.loads((Path(__file__).resolve().parents[1] / 'assets/engineering-fields.json').read_text(encoding='utf-8'))
FIELDS = DEFINITION['fields']


class CommandError(ValueError):
    pass


def run_json(command, *, output=True):
    result = subprocess.run(command, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise CommandError(f'{Path(command[0]).name} 命令失败（退出码 {result.returncode}）')
    return json.loads(result.stdout) if output else None


def client(*args, output=True):
    return run_json([os.environ.get('MULTICA_CLI_PATH') or 'multica', *args, '--output', 'json'],
                    output=output)


def context_fields(issue):
    rows = client('issue', 'property', 'list', issue)
    return {key: row['value'] for key, field in FIELDS.items() for row in rows
            if row['name'] == field['name'] and row['type'] == 'text' and not row.get('archived')}


def delivery_context(issue):
    workspace, agent = os.environ.get('MULTICA_WORKSPACE_ID'), os.environ.get('MULTICA_AGENT_ID')
    if not workspace or not agent:
        raise CommandError('工程交付须能核对工单的工作区与执行人')
    current = client('issue', 'get', issue)
    if not current.get('project_id') or current['workspace_id'] != workspace:
        raise CommandError('工单与当前 Run 的工作区不符')
    if current.get('assignee_id') != agent:
        raise CommandError('工单已交给其他角色')
    linkage = client('issue', 'pull-requests', current['id'])
    if linkage.get('auto_complete', {}).get('issue_disabled') is not True:
        raise CommandError('代码卡须先关闭单卡的 PR 自动结卡')
    fields = context_fields(current['id'])
    if not all(isinstance(fields.get(key), str) and fields[key].strip() for key in ('repository', 'base')):
        raise CommandError('缺少工单的工程交付仓库或目标分支')
    ready = [r for r in client('issue-status', 'list') if not r.get('archived_at')
             and (r['key'] == 'delivery' or r['name'].casefold() == 'delivery')]
    if (len(ready) != 1 or ready[0]['key'] != 'delivery' or ready[0]['name'] != DEFINITION['ready_status_name']
            or ready[0]['category'] not in ('started', 'in_progress') or ready[0].get('is_system')):
        raise CommandError('工作区缺少唯一的 delivery / Delivery 交付列')
    return current, fields, 'delivery'


SHA = re.compile(r'[0-9a-f]{40}')
REPO = re.compile(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+')


def read_candidate(repo_name, pr_number, base_name, head_sha):
    if not REPO.fullmatch(repo_name) or not SHA.fullmatch(head_sha) or pr_number < 1 or not base_name.strip():
        raise CommandError('合入核对需要 OWNER/REPO、正整数 PR 号、明确目标分支及完整已验 head SHA')
    if repo_name.split('/')[-1] in ('.', '..'):
        raise CommandError('仓库名无效')
    repo = f'repos/{repo_name}'
    pr = run_json(['gh', 'api', f'{repo}/pulls/{pr_number}'])
    base = pr['base']
    if base['repo']['full_name'].casefold() != repo_name.casefold() or base['ref'] != base_name:
        raise CommandError(f'PR 目标不匹配：{base["repo"]["full_name"]}:{base["ref"]}')
    if pr['head']['sha'] != head_sha:
        raise CommandError('PR head 与独立验收的候选不一致')
    return repo, pr


def merge_evidence(repo_name, pr_number, base_name, head_sha):
    repo, pr = read_candidate(repo_name, pr_number, base_name, head_sha)
    merge = pr.get('merge_commit_sha')
    if pr.get('merged') is not True or not merge or not SHA.fullmatch(merge):
        raise CommandError('PR 尚无实际合入提交')
    target = quote(base_name, safe='/')
    ref = run_json(['gh', 'api', f'{repo}/git/ref/heads/{target}'])
    tip = ref['object']['sha']
    if not SHA.fullmatch(tip):
        raise CommandError('远端目标分支 SHA 无效')
    if tip != merge:
        comparison = run_json(['gh', 'api', f'{repo}/compare/{merge}...{tip}'])
        if comparison.get('status') not in ('ahead', 'identical'):
            raise CommandError('从当前远端目标分支无法到达合入提交')
    return {'repo': repo_name, 'pr': pr_number, 'base': base_name, 'head': head_sha,
                'merge_commit': merge, 'target_head': tip}


def fetch_attachment(root, index, item):
    """仅在独占的新目录中取回原件，避免同名附件彼此覆盖。"""
    folder = root / str(index)
    folder.mkdir(mode=0o700)
    name, identifier = item['filename'], item['id']
    if not name or name in ('.', '..') or Path(name).name != name or not identifier or identifier.startswith('-'):
        raise CommandError('验证附件标识或名称异常')
    run_json([os.environ.get('MULTICA_CLI_PATH') or 'multica', 'attachment', 'download',
              identifier, '--output-dir', str(folder)], output=False)
    path = folder / name
    if path.is_symlink() or not path.is_file() or path.stat().st_size != item['size_bytes']:
        raise CommandError('下载原件名称或大小与原帖不符')
    digest = sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(65536), b''):
            digest.update(block)
    return dict(path=str(path), sha256=digest.hexdigest())


def evidence(args):
    """只定位本轮原件。调用者从实际交付对象取得候选，逐项核验内容。"""
    current = client('issue', 'get', args.issue)
    issue, workspace = current['id'], current['workspace_id']
    if not workspace or workspace != os.environ.get('MULTICA_WORKSPACE_ID', workspace):
        raise CommandError('工单与当前工作区不符')
    if current['status'] != 'delivery':
        raise CommandError('只在 Delivery 核对当前交接')
    with ThreadPoolExecutor(max_workers=3) as pool:
        history = pool.submit(client, 'issue', 'timeline', issue, '--action', 'status_changed', '--tail', '2')
        thread = pool.submit(client, 'issue', 'comment', 'list', issue, '--thread', args.comment, '--tail', '0')
        runs = pool.submit(client, 'issue', 'runs', issue)
    events = history.result()
    if len(events) != 2 or len(thread.result()) != 1:
        raise CommandError('缺少本轮换列或唯一验证原帖')
    start, finish = events
    (post,) = thread.result()
    for source in (start, finish, post):
        if (source.get('issue_id', issue) != issue or source.get('workspace_id', workspace) != workspace
                or source.get('deleted_at')):
            raise CommandError('换列或原帖来源不符，请回查当前工单')
    reviewer = finish['actor_id']
    for event, before, after in ((start, 'in_progress', 'in_review'), (finish, 'in_review', 'delivery')):
        if (event['action'] != 'status_changed' or event['actor_type'] != 'agent' or not event['actor_id']
                or (event['details']['from'], event['details']['to']) != (before, after)):
            raise CommandError('需要回查本轮实现与验证的换列记录')
    if (reviewer == start['actor_id'] or start['details'].get('handoff_to_type') != 'agent'
            or start['details'].get('handoff_to_id') != reviewer):
        raise CommandError('未核实本轮独立验证身份')
    if (post['id'] != args.comment or post['issue_id'] != issue or post.get('parent_id') or post.get('content_truncated')
            or post['author_type'] != 'agent' or post['author_id'] != reviewer or post['revision'] != 1):
        raise CommandError('验证原帖的归属或修订需回查')
    run_id = post.get('source_task_id')
    matches = [r for r in runs.result() if r['id'] == run_id and run_id and r['issue_id'] == issue
               and r['workspace_id'] == workspace and r['agent_id'] == reviewer and r['status'] in ('running', 'completed')]
    if len(matches) != 1:
        raise CommandError('未核实验证原帖对应的 Run')
    run = matches[0]
    stamps = [start['created_at'], run['started_at'], post['created_at'], finish['created_at']]
    if run.get('completed_at') is not None:
        stamps.append(run['completed_at'])
    if not all(isinstance(t, str) for t in stamps):
        raise CommandError('缺少本轮验证的时间记录')
    times = [datetime.fromisoformat(t.replace('Z', '+00:00')) for t in stamps]
    if any(t.tzinfo is None for t in times) or times != sorted(times):
        raise CommandError('验证原帖或 Run 不在本轮时间范围内')
    candidates = re.findall(r'^- \*\*实测对象\*\* `([^`\n]+)`[ \t]*$', post['content'], re.M)
    if not args.candidate.strip() or candidates != [args.candidate]:
        raise CommandError('未找到唯一匹配的实测对象，请核对原件和实际候选')
    files, identifiers = [], set()
    for item in post.get('attachments') or []:
        if not item.get('id') or item['id'] in identifiers or item.get('deleted_at'):
            raise CommandError('验证附件缺标识、重复或已删除')
        identifiers.add(item['id'])
        if (item['workspace_id'], item['issue_id'], item['comment_id'], item['uploader_type'], item['uploader_id']) != (
                workspace, issue, post['id'], 'agent', reviewer):
            raise CommandError('附件来源与验证原帖不符')
        files.append(dict(id=item['id'], filename=item['filename']))
    if getattr(args, 'output_dir', None) and files:
        root = Path(args.output_dir)
        root.mkdir(mode=0o700)
        for index, (item, ref) in enumerate(zip(post['attachments'], files), 1):
            ref.update(fetch_attachment(root, index, item))
    print(json.dumps(dict(issue=issue, candidate=args.candidate, implementer=start['actor_id'], reviewer=reviewer,
                          run=run_id, comment=post['id'], revision=post['revision'], content=post['content'],
                          attachments=files, scope='只核对来源与对象，仍须核原件、覆盖范围及放行条件'), ensure_ascii=False))


def review(args):
    current, fields, ready = delivery_context(args.issue)
    repo, base = fields['repository'], fields['base']
    issue = current['id']
    if current['status'] != 'in_review':
        raise CommandError('只有审核中工单可以提交独立验收回执')
    workflow = client('project', 'workflow', 'get', current['project_id'])['workflow']
    if not any(row['status_key'] == 'in_review' and row.get('next_status_key') == ready
               for row in workflow['steps']):
        raise CommandError('项目未显式配置审核到 Delivery 的接力')
    _, pr = read_candidate(repo, args.pr, base, args.head)
    if pr.get('state') != 'open' and pr.get('merged') is not True:
        raise CommandError('候选 PR 已关闭且未合入')
    evidence = {'repo': repo, 'pr': args.pr, 'base': base, 'head': args.head}
    encoded = json.dumps(evidence, ensure_ascii=False)
    client('issue', 'property', 'set', issue, '--name', FIELDS['review']['name'],
           '--value', encoded, output=False)
    if context_fields(issue).get('review') != encoded:
        raise CommandError('验收回执写入读回不一致，未换列')
    client('issue', 'status', issue, ready, output=False)
    if client('issue', 'get', issue)['status'] not in (ready, 'done'):
        raise CommandError('未读回 Delivery 或已完成状态')
    print(json.dumps({**evidence, 'status': ready}, ensure_ascii=False))


def close(args):
    current, fields, ready = delivery_context(args.issue)
    issue = current['id']
    if current['status'] not in (ready, 'done'):
        raise CommandError('代码卡须先经独立验收进入Delivery')
    project_workflow = client('project', 'workflow', 'get', current['project_id'])['workflow']
    if not any(row['status_key'] == ready and row.get('next_status_key') == 'done'
               for row in project_workflow['steps']):
        raise CommandError('项目未配置 Delivery 到 Done 的工程接力')
    if not fields.get('review'):
        raise CommandError('缺少工单的独立验收回执')
    receipt = json.loads(fields['review'])
    if (receipt['repo'].casefold(), receipt['base']) != (fields['repository'].casefold(), fields['base']):
        raise CommandError('工单目标与独立验收回执不符')
    evidence = merge_evidence(receipt['repo'], receipt['pr'], receipt['base'], receipt['head'])
    # 发布卡还要核对正式交付，普通 PR 的原路径保持不变。
    version = (current.get('metadata') or {}).get('kit_release_ship')
    if version:
        from release import finish
        release_scope = client, current['workspace_id'], current['project_id'], version, issue
        if current['status'] != 'done':
            finish(*release_scope, preflight=True, head=receipt['head'])
    if current['status'] != 'done':
        latest = client('issue', 'get', issue)
        if (latest['status'] != ready or (latest.get('metadata') or {}).get('kit_release_ship') != version
                or context_fields(issue) != fields):
            raise CommandError('合入核对期间工单状态或交付证据已变化，未结卡')
        client('issue', 'status', issue, 'done', '--no-start', output=False)
        if client('issue', 'get', issue)['status'] != 'done':
            raise CommandError('未读回工单 Done 状态')
    if version:
        evidence['release'] = finish(*release_scope, head=receipt['head'])
    print(json.dumps({**evidence, 'issue_id': issue, 'status': 'done'}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description='用工程证据推进 Multica 工单')
    commands = parser.add_subparsers(required=True)
    check = commands.add_parser('evidence', help='只读核对本轮验证原帖的来源与对象')
    check.add_argument('--issue', required=True)
    check.add_argument('--comment', required=True, help='验证原帖 ID')
    check.add_argument('--candidate', required=True, help='从实际交付入口取得的对象标识')
    check.add_argument('--output-dir', type=Path, help='在新的任务目录取回验证原件，附路径与本地指纹')
    check.set_defaults(run=evidence)
    review_command = commands.add_parser('review', help='提交独立验收回执')
    review_command.add_argument('--issue', required=True)
    review_command.add_argument('--pr', type=int, required=True)
    review_command.add_argument('--head', required=True)
    review_command.set_defaults(run=review)
    close_command = commands.add_parser('close', help='核实合入后结卡')
    close_command.add_argument('--issue', required=True)
    close_command.set_defaults(run=close)
    args = parser.parse_args()
    try:
        args.run(args)
    except (ValueError, TypeError, OSError, KeyError, subprocess.SubprocessError) as error:
        print(f'工程交付失败：{error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
