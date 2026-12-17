"""General 的本地仓库交付。项目在独立副本外绑定目录、源码范围与测试入口。"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(repo, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_REPLACE_OBJECTS='1', GIT_OPTIONAL_LOCKS='0', GIT_ALLOW_PROTOCOL='file',
               GIT_TERMINAL_PROMPT='0', GIT_LITERAL_PATHSPECS='1')
    result = subprocess.run(['git', '-C', repo, *args], env=env, capture_output=True)
    require(not result.returncode, f'Git {args[0]} 失败，保留现场核实仓库、分支和冲突')
    return result.stdout


def value(repo, *args):
    return git(repo, *args).decode().rstrip('\n')


def paths(items):
    require(isinstance(items, list) and items and len(items) == len(set(items)), '路径清单缺失或重复')
    for name in items:
        require(isinstance(name, str) and name and not name.startswith(('/', '-'))
                and all(part and part not in ('.', '..') and part.casefold() != '.git'
                        for part in name.split('/')) and not any(ord(c) < 32 for c in name), '须用仓库相对路径')
    return sorted(items)


def private(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077, '缺少私有绑定或回执，核对文件属主及权限')
    return json.loads(path.read_text())


def binding(repo, policy=None):
    root = repo.parent
    config = private(policy or root / 'local-delivery.json')
    require(not (root / 'project-run').is_symlink() and root.stat().st_uid == os.getuid()
            and not root.stat().st_mode & 0o022, '项目目录权限异常')
    with (root / 'project-run').open() as script:
        prefix = '# FeiPi project-run v1 '
        line = script.readline()
        require(line.startswith(prefix), '缺少项目入口')
        identity = json.loads(line[len(prefix):])
    target = Path(config['target'])
    require(repo == Path(config['source']) and repo.is_absolute() and repo == repo.resolve(strict=True)
            and repo.name == 'repo' and target.is_absolute() and target == target.resolve(strict=True)
            and target != repo and target not in repo.parents and root not in target.parents and target != root
            and all(config[k] == identity[k] for k in ('project', 'workspace')), '项目或固定仓库位置不符')
    for folder in (repo, target):
        require((folder / '.git').is_dir() and not (folder / '.git').is_symlink()
                and value(folder, 'rev-parse', '--show-toplevel') == str(folder)
                and sha(value(folder, 'remote', 'get-url', 'origin').encode()) == identity['origin'],
                '仓库根目录或来源不符')
    require(value(target, 'symbolic-ref', 'HEAD') == 'refs/heads/' + config['branch'], '目标分支不符')
    paths(config['paths'])
    require(isinstance(config['check'], list) and config['check']
            and all(isinstance(arg, str) and arg for arg in config['check']), '缺少项目测试命令')
    return config


def tree(repo, rev, names):
    entries = {}
    for row in git(repo, 'ls-tree', '-rz', rev, '--', *names).split(b'\0'):
        if row:
            meta, name = row.decode().split('\t', 1)
            mode, kind, oid = meta.split()
            require(mode in ('100644', '100755') and kind == 'blob', '只支持普通源码文件')
            entries[name] = mode, oid
    return entries


def compare(repo, rev, names):
    """不遍历业务目录。逐个检查受影响路径，包括忽略项和索引隐藏的修改。"""
    tracked = tree(repo, rev, names)
    require(tracked.keys() <= set(names), '不支持目录与文件互换')
    git(repo, 'diff', '--cached', '--quiet', rev, '--', *names)
    for name in names:
        path = repo / name
        require(path.resolve() == path, '交付路径含符号链接')
        if name not in tracked:
            require(not os.path.lexists(path), '新增或已删除的路径被占用，保留原文件')
            continue
        mode, oid = tracked[name]
        require(path.is_file() and not path.is_symlink()
                and bool(path.stat().st_mode & 0o100) == (mode == '100755')
                and value(repo, 'hash-object', '--no-filters', '--', name) == oid, '源码内容或权限与提交不符')


def manifest(repo, config, base, head, files):
    names = paths(files)
    require(all(re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', v) for v in (base, head)), '需要完整提交号')
    git(repo, 'merge-base', '--is-ancestor', base, head)
    changed = git(repo, 'diff', '--no-renames', '--name-only', '-z', base, head, '--').decode().split('\0')[:-1]
    require(sorted(changed) == names, '提交差异与本次清单不一致')
    require(all(any(n == p or n.startswith(p + '/') for p in config['paths']) for n in names), '超出项目源码范围')
    # 快进同时引入中间提交。禁止夹带已撤销的清单外文件，合并提交只计自身引入的差异。
    history = git(repo, 'log', '--format=', '--no-renames', '-c', '--name-only', '-z', base + '..' + head)
    require(set(history.decode().split('\0')) - {''} <= set(names), '中间提交含清单外文件')
    tree(repo, head, names)
    return names


def inspect(repo, config, base, head, files):
    names = manifest(repo, config, base, head, files)
    # 独立仓库及其关联工作树都能提供候选，拒绝漏交的源码。
    worktrees = git(repo, 'worktree', 'list', '--porcelain', '-z').decode().split('\0\0')
    candidates = [Path(t.split('\0')[0].removeprefix('worktree ')) for t in worktrees
                  if 'HEAD ' + head in t.split('\0')]
    require(candidates, '候选必须来自当前项目检出的提交')
    for source in candidates:
        require(value(source, 'rev-parse', 'HEAD') == head
                and not git(source, 'status', '--porcelain', '-z', '--untracked-files=all', '--', *config['paths']),
                '允许范围仍有未提交源码，核对新增、修改和删除')
        compare(source, head, names)
    target = Path(config['target'])
    current = value(target, 'rev-parse', 'HEAD')
    require(current in (base, head), '目标主干已变化，需整合并重新验证')
    for marker in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply', 'index.lock'):
        require(not (target / '.git' / marker).exists(), '目标仓库有进行中的 Git 操作')
    compare(target, current, names)
    return current


def test_commit(repo, config, head, files):
    """只提取绑定允许的测试输入和本次文件。不给测试进程继承任务凭据。"""
    inputs = paths(config.get('inputs', config['paths']))
    with tempfile.TemporaryDirectory(dir=repo.parent / 'tmp') as folder:
        work = Path(folder) / 'src'
        work.mkdir()
        for name, (mode, oid) in tree(repo, head, sorted(set(inputs + files))).items():
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as out:
                out.write(git(repo, 'cat-file', 'blob', oid))
            path.chmod(int(mode, 8) & 0o777)
        env = dict(HOME=folder, TMPDIR=folder, PATH=os.environ['PATH'], LANG='en_US.UTF-8',
                   GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL='file',
                   GIT_TERMINAL_PROMPT='0', PYTHONDONTWRITEBYTECODE='1', DELIVERY_HEAD=head)
        result = subprocess.run(config['check'], cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        require(not result.returncode, '候选提交在独立目录测试失败，未交付')
        return sha(result.stdout)


def evidence(config, card, base, head, files):
    require(card['project_id'] == config['project'] and card['workspace_id'] == config['workspace']
            and re.fullmatch('[a-zA-Z0-9_-]+', card['id']), '原卡归属不符')
    return dict(project=config['project'], issue=card['id'], revision=card['revision'], stage=card.get('status'),
                scope=sha(json.dumps({k: v for k, v in card.items() if k not in (
                    'revision', 'updated_at', 'last_activity_at', 'status', 'status_name',
                    'status_category', 'stage', 'position')}, sort_keys=True).encode()),
                branch=config['branch'], binding=sha(json.dumps(config, sort_keys=True).encode()),
                base=base, head=head, files=paths(files))


def receipt(repo, card):
    return repo.parent / ('delivery-' + card['id'] + '.json')


def verify(repo, card, *, posted=False):
    config = binding(repo)
    proof = private(receipt(repo, card))
    # 原生结果评论及其后的换列各推进一次修订。只有 gate 会消费评论这一步。
    if proof.get('stage') == 'in_review' and card.get('status') == 'done':
        card = dict(card, status='in_review', revision=card['revision'] - 2)
    elif posted:
        require(card.get('status') == 'in_review', '须在原卡验收阶段核实结果')
        card = dict(card, revision=card['revision'] - 1)
    expected = evidence(config, card, proof['base'], proof['head'], proof['files'])
    require(proof == dict(expected, test=proof['test'], receipt=proof['receipt'])
            and re.fullmatch('[a-f0-9]{64}', proof['test']) and re.fullmatch('[a-f0-9]{24}', proof['receipt']),
            '回执、绑定或原卡修订已变化')
    target = Path(config['target'])
    require(value(target, 'rev-parse', 'HEAD') == proof['head'], '目标主干尚未交付或已变化')
    manifest(target, config, proof['base'], proof['head'], proof['files'])
    compare(target, proof['head'], proof['files'])
    return proof


def deliver(repo, card, base, head, files, recheck):
    config = binding(repo)
    proof = evidence(config, card, base, head, files)
    target = Path(config['target'])
    lock = os.open(target / '.git', os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = inspect(repo, config, base, head, files)
        if current == head and receipt(repo, card).exists() and private(receipt(repo, card)).get('revision') == card['revision']:
            previous = verify(repo, card)
            require(previous == dict(proof, test=previous['test'], receipt=previous['receipt']),
                    '已有回执的交付范围不同')
            return previous
        proof['receipt'] = secrets.token_hex(12)
        proof['test'] = test_commit(repo, config, head, files)
        if current != head:
            git(target, 'fetch', '--no-write-fetch-head', '--no-tags', '--no-recurse-submodules', str(repo), head)
        require(recheck() == card and binding(repo) == config
                and inspect(repo, config, base, head, files) == current, '测试期间工单、绑定或目标已变化')
        if current != head:
            git(target, 'merge', '--ff-only', '--no-overwrite-ignore', '--no-autostash', '--no-edit', head)
        require(binding(repo) == config and value(target, 'rev-parse', 'HEAD') == head, '交付后目标不符')
        compare(target, head, files)
        with tempfile.NamedTemporaryFile('w', dir=repo.parent, delete=False) as out:
            json.dump(proof, out)
        os.replace(out.name, receipt(repo, card))
        return verify(repo, card)
    finally:
        os.close(lock)


def gate(repo, card, run, query):
    proof = verify(repo, card, posted=True)
    posts = query('issue', 'comment', 'list', card['id'])
    require(any(p.get('issue_id') == card['id'] and p.get('source_task_id') == run
                and p.get('author_id') == card['assignee_id'] and p.get('author_type') == 'agent'
                and p.get('revision') == 1 and not p.get('deleted_at')
                and proof['head'] in p['content'] and proof['receipt'] in p['content'] for p in posts),
            '缺少同卡本轮交付结果，先回写并读回完整提交号和回执号')
    return proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('plan', 'apply', 'recover', 'verify', 'finish'):
        command = sub.add_parser(action)
        if action == 'plan':
            command.add_argument('--policy', type=Path, help='只读预检的私有绑定')
        else:
            command.add_argument('issue')
        if action in ('recover', 'verify'):
            command.add_argument('--profile', help='仅限非任务终端')
        if action in ('plan', 'apply', 'recover'):
            command.add_argument('base')
            command.add_argument('head')
            command.add_argument('files', nargs='+')
    args = parser.parse_args()
    repo = Path.cwd()
    task = os.getenv('MULTICA_TASK_ID')
    active = any(os.getenv(k) for k in ('MULTICA_TASK_ENV_FILE', 'MULTICA_TOKEN', 'MULTICA_TASK_ID',
                                        'MULTICA_AGENT_ID', 'MULTICA_TASK_CONFIG_ROOT'))
    profile = getattr(args, 'profile', None)
    policy = getattr(args, 'policy', None)
    require(not active or (not profile and not policy and args.action != 'recover'
                           and task and os.getenv('FEIPI_PROJECT_REPO') == str(repo)), '须走当前项目独立入口')
    config = binding(repo, policy)
    if active:
        require(os.environ['MULTICA_WORKSPACE_ID'] == config['workspace'], '任务工作区不符')
    if args.action == 'plan':
        current = inspect(repo, config, args.base, args.head, args.files)
        return dict(current=current, head=args.head, files=len(args.files), branch=config['branch'], dry_run=True)
    cli = os.environ['MULTICA_CLI_PATH']
    require(os.path.isabs(cli) and re.fullmatch('[a-zA-Z0-9_][a-zA-Z0-9_-]*', args.issue), 'CLI 或工单标识不符')
    options = ['--profile', profile, '--workspace-id', config['workspace']] if profile else []

    def query(*params):
        result = subprocess.run([cli, *options, *params, '--output', 'json'], capture_output=True, timeout=90)
        require(not result.returncode, '平台调用失败，先核实原卡和已生效动作，禁止盲重发')
        return json.loads(result.stdout)

    def read():
        card = query('issue', 'get', args.issue)
        require(card['project_id'] == config['project'] and card['workspace_id'] == config['workspace']
                and args.issue in (card['id'], card.get('identifier')), '原卡项目或身份不符')
        runs = query('issue', 'runs', card['id'], '--active')
        if active:
            agent = os.environ['MULTICA_AGENT_ID']
            require(card['status'] == 'in_review' and not card['blocked_count'] and card['assignee_type'] == 'agent'
                    and card['assignee_id'] == agent and len(runs) == 1 and runs[0]['id'] == task
                    and runs[0]['agent_id'] == agent and runs[0]['issue_id'] == card['id']
                    and runs[0]['status'] == 'running', '须在原卡验收阶段由当前唯一运行交付')
        else:
            require(args.action in ('recover', 'verify') and card['status'] == 'done' and runs == [],
                    '仅允许在受权终端补交或核对无在途运行的历史完成卡')
        return card

    card = read()
    if args.action == 'verify':
        return verify(repo, card)
    if args.action == 'finish':
        proof = gate(repo, card, task, query)
        require(read() == card and verify(repo, card, posted=True) == proof, '结卡前原卡或交付状态已变化')
        query('issue', 'status', card['id'], 'done', '--no-start')
        after = query('issue', 'get', card['id'])
        require(after['status'] == 'done' and after['revision'] == card['revision'] + 1
                and all(after[k] == card[k] for k in ('id', 'project_id', 'workspace_id', 'assignee_id', 'description')),
                '原卡回读不符，核查状态且不重发')
        return dict(proof, status='done')
    return deliver(repo, card, args.base, args.head, args.files, read)


if __name__ == '__main__':
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f'本地交付未确认，保留现场核实。{error}') from None
