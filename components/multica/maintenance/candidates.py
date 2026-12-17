"""运维候选只读预检。只计算各自相对同一主干的试合并树，不执行候选代码。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.agents import agent_identity
from lib.bindings import OPERATOR, declarations, operator_limits, require
from lib.cli import run_json
from lib.config import CONFIG, concurrency_problem, load_json
from lib.maintenance_recovery import ACTIVE


def policy():
    role = declarations()[0][OPERATOR]
    tasks, checks = operator_limits(role)
    return dict(role=OPERATOR, version=role['version'], max_concurrent_tasks=tasks,
                candidate_checks=checks, dispatch=False, write=False)


def window(agent, runs):
    """当前页不足以证明空闲时只报告未知。原席自己的 Run 也要计入。"""
    plan = policy()
    key, version = agent_identity(agent)
    require((key or '').startswith(OPERATOR + '-') and version == plan['version']
            and not agent.get('archived_at') and agent['runtime_bound'] is True
            and not concurrency_problem(agent, plan['max_concurrent_tasks']), '运维身份、版本或现场上限不符')
    require(isinstance(runs, list) and all(r['agent_id'] == agent['id']
            and r['workspace_id'] == agent['workspace_id'] and r['id'] for r in runs)
            and len({r['id'] for r in runs}) == len(runs), '运行清单归属异常或重复')
    counts = Counter(r['status'] for r in runs)
    unknown = set(counts) - ACTIVE - {'completed', 'cancelled', 'failed'}
    busy = {key: counts[key] for key in sorted(ACTIVE) if counts[key]}
    state = 'busy' if busy else ('unknown' if unknown or len(runs) >= 200 else 'idle')
    return dict(**plan, observed=now(), window=state, active=busy)


def live_window():
    cli, actor = os.environ['MULTICA_CLI_PATH'], os.environ['MULTICA_AGENT_ID']
    agent = run_json([cli, 'agent', 'get', actor, '--output', 'json'])
    require(agent['workspace_id'] == os.environ['MULTICA_WORKSPACE_ID'] and agent['id'] == actor,
            '运维工作区或身份不符')
    runs = run_json([cli, 'agent', 'tasks', actor, '--limit', '200', '--output', 'json'])
    return window(agent, runs)


def git(directory, *args, env=None):
    result = subprocess.run(['git', '--no-replace-objects', '-C', str(directory), *args],
                            env=env, capture_output=True, timeout=90, stdin=subprocess.DEVNULL)
    require(not result.returncode, f'Git {args[0]} 失败，核对已取回的对象、版本和冲突')
    return result.stdout


def remote(root, refs):
    url = git(root, 'remote', 'get-url', 'origin').decode().strip().removesuffix('.git')
    require(url in ('https://github.com/iampkuhz/feipi-agent-kit',
                    'git@github.com:iampkuhz/feipi-agent-kit'), '仅接受 Kit 原仓库')
    lines = git(root, 'ls-remote', '--refs', 'origin', *refs).decode().splitlines()
    require(len(lines) == len(refs) and {ref: sha for sha, ref in
            (line.split('\t') for line in lines)} == refs, '远端主干或候选变化，须重新取回并复验')


def now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def check_one(objects, base, item, temporary):
    with TemporaryDirectory(dir=temporary, prefix='candidate-') as name:
        folder = Path(name)
        env = dict(PATH=os.environ['PATH'], HOME=name, TMPDIR=name, GIT_CONFIG_NOSYSTEM='1',
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='',
                   GIT_TERMINAL_PROMPT='0', GIT_ATTR_NOSYSTEM='1')
        started = now()
        git(folder, 'init', '--bare', '--template=', '--quiet', env=env)
        # 只借用已取回的 Git 对象。合并产生的对象、配置及引用只在独立裸库中。
        (folder / 'objects/info/alternates').write_text(str(objects) + '\n', encoding='utf-8')

        def run(*args):
            return git(folder, *args, env=env)

        head = item['head']
        for sha in (base, head):
            require(run('cat-file', '-t', sha).strip() == b'commit', '仅允许完整提交')
        common = run('merge-base', '--all', base, head).decode().strip()
        require(re.fullmatch('[0-9a-f]{40}', common), '存在多个共同基线，须先核对分支历史')
        require(common != head, '候选已经进入主干')
        paths = set(run('diff', '--no-renames', '--name-only', '-z', common, head).split(b'\0')) - {b''}
        require(paths, '候选没有改动')
        tree = run('merge-tree', '--write-tree', base, head).decode().strip()
        require(re.fullmatch('[0-9a-f]{40}', tree), '试合并树无效')
        require(tree != run('rev-parse', base + '^{tree}').decode().strip(), '试合并没有新增差异')
        run('diff', '--check', '--no-ext-diff', base, tree)
        return dict(**item, base=base, tree=tree, changed=len(paths), isolation=folder.name,
                    started=started, finished=now(), delivered=False), paths


def check_batch(root, request, temporary):
    plan = policy()
    require(isinstance(request, dict) and set(request) == {'base', 'candidates'}, '只接受只读候选清单')
    base, items = request['base'], request['candidates']
    require(isinstance(items, list) and 1 <= len(items) <= 2, '每批仅核对一到两个候选')
    refs = {'refs/heads/main': base}
    for row in items:
        require(isinstance(row, dict) and set(row) == {'issue', 'run', 'branch', 'head'}
                and all(isinstance(s, str) and s.strip() == s and s for s in row.values()),
                '候选须包含原卡、来源 Run、分支和提交')
        require(all(re.fullmatch(r'[a-zA-Z0-9_-]+', row[k]) for k in ('issue', 'run')),
                '来源标识不符')
        ref = 'refs/heads/' + row['branch']
        git(root, 'check-ref-format', ref)
        require(ref not in refs, '禁止使用主干或重复分支')
        refs[ref] = row['head']
    require(all(isinstance(s, str) and re.fullmatch('[0-9a-f]{40}', s) for s in refs.values()),
            '需要完整的 base 和 head')
    for key in ('issue', 'run', 'head'):
        require(len({row[key].casefold() for row in items}) == len(items), '原卡、Run 或候选重复')
    remote(root, refs)
    objects = Path(git(root, 'rev-parse', '--path-format=absolute', '--git-path', 'objects')
                   .decode().rstrip('\n'))
    require(objects.is_dir() and '\n' not in str(objects), '无法定位对象库')
    with ThreadPoolExecutor(max_workers=plan['candidate_checks']) as pool:
        results = list(pool.map(lambda x: check_one(objects, base, x, temporary), items))
    remote(root, refs)
    overlap = len(results[0][1] & results[1][1]) if len(results) == 2 else 0
    return dict(**plan, overlap_paths=overlap, checked=[result for result, _ in results])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('request', nargs='?', type=Path, help='私有 JSON 清单，省略时离线预览')
    mode.add_argument('--window', action='store_true', help='仅用本轮身份查看运维席在途情况')
    args = parser.parse_args()
    if args.window:
        return live_window()
    if args.request is None:
        return policy()
    tmp = Path(os.environ.get('FEIPI_TMP_ROOT', ''))
    require(tmp.is_absolute() and tmp.is_dir() and not tmp.is_symlink()
            and tmp.stat().st_uid == os.getuid(), '须提供运维项目临时目录')
    require(args.request.is_file() and not args.request.is_symlink()
            and args.request.stat().st_uid == os.getuid() and not args.request.stat().st_mode & 0o077,
            '清单须为本人私有文件')
    return check_batch(CONFIG.parents[3], load_json(args.request), tmp)


if __name__ == '__main__':
    try:
        print(json.dumps(main(), indent=2, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        sys.exit(f'候选预检未完成（{error}）')
