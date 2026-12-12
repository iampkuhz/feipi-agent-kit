"""workbench multica verify。"""
import json
import re
from urllib.parse import quote

from lib.cli import CommandError, run_json

SHA = re.compile(r'[0-9a-f]{40}')
REPO = re.compile(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+')


def run(args):
    if not REPO.fullmatch(args.repo) or not SHA.fullmatch(args.head) or args.pr < 1 or not args.base.strip():
        raise CommandError('合入核对需要 OWNER/REPO、正整数 PR 号、明确目标分支及完整已验 head SHA')
    if args.repo.split('/')[-1] in ('.', '..'):
        raise CommandError('仓库名无效')
    repo = f'repos/{args.repo}'
    pr = run_json(['gh', 'api', f'{repo}/pulls/{args.pr}'])
    base = pr['base']
    if base['repo']['full_name'].casefold() != args.repo.casefold() or base['ref'] != args.base:
        raise CommandError(f'PR 目标不匹配：{base["repo"]["full_name"]}:{base["ref"]}')
    if pr['head']['sha'] != args.head:
        raise CommandError('PR head 与独立验收的候选不一致')
    merge = pr.get('merge_commit_sha')
    if pr.get('merged') is not True or not merge or not SHA.fullmatch(merge):
        raise CommandError('PR 尚无实际合入提交')
    target = quote(args.base, safe='/')
    ref = run_json(['gh', 'api', f'{repo}/git/ref/heads/{target}'])
    tip = ref['object']['sha']
    if not SHA.fullmatch(tip):
        raise CommandError('远端目标分支 SHA 无效')
    if tip != merge:
        comparison = run_json(['gh', 'api', f'{repo}/compare/{merge}...{tip}'])
        if comparison.get('status') not in ('ahead', 'identical'):
            raise CommandError('从当前远端目标分支无法到达合入提交')
    evidence = {'repo': args.repo, 'pr': args.pr, 'base': args.base, 'head': args.head,
                'merge_commit': merge, 'target_head': tip}
    print(json.dumps(evidence, ensure_ascii=False))


def register(commands):
    entry = commands.add_parser('verify', help='核验实际交付证据')
    parser = entry.add_subparsers(dest='operation', required=True).add_parser('merge', help='核验 GitHub PR 已落入实际目标分支')
    parser.add_argument('--repo', required=True, help='GitHub OWNER/REPO')
    parser.add_argument('--pr', type=int, required=True, help='PR 编号')
    parser.add_argument('--base', required=True, help='工单确认的目标分支')
    parser.add_argument('--head', required=True, help='独立验证的完整 head SHA')
    parser.set_defaults(run=run)
