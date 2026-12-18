"""根据独立验收和 GitHub 合入证据推进本轮 Multica 工单。"""
import argparse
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
