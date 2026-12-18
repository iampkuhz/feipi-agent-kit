"""General 的本地仓库交付。项目在独立副本外绑定目录、源码范围与测试入口。"""
import argparse
from contextlib import contextmanager, ExitStack
import fcntl
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
from runpy import run_path
import secrets
import stat
import subprocess
import tempfile
import unicodedata
from urllib.parse import unquote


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


@lru_cache(maxsize=256)
def pattern(rule):
    """仓库根相对。单星只匹配一段内的字符，双星匹配零个或多个目录。"""
    parts = rule.split('/')
    pieces = []
    for i, part in enumerate(parts):
        if part == '**':
            pieces.append('(?:[^/]+/)*' if i + 1 < len(parts) else '.*')
        else:
            require('**' not in part, '双星必须独占一段路径')
            pieces.append('[^/]*'.join(re.escape(piece) for piece in part.split('*')))
            if i + 1 < len(parts):
                pieces.append('/')
    return re.compile(''.join(pieces))


def allowed(config, name, *, inputs=False):
    # 在大小写不敏感和 Unicode 等价的卷上也不能绕过保护范围。
    normalized = unicodedata.normalize('NFC', name).casefold()
    if any(pattern(unicodedata.normalize('NFC', rule).casefold()).fullmatch(normalized)
           for rule in config.get('exclude', [])):
        return False
    if inputs and 'inputs' in config:
        return any(name == p or name.startswith(p + '/') for p in config['inputs'])
    return (any(name == p or name.startswith(p + '/') for p in config.get('paths', []))
            or any(pattern(rule).fullmatch(name) for rule in config.get('patterns', [])))


def private(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077, '缺少私有绑定或回执，核对文件属主及权限')
    return json.loads(path.read_text())


def installation(repo):
    root = repo.parent
    path = root / 'project-run'
    require(root.stat().st_uid == os.getuid()
            and not root.stat().st_mode & 0o022, '项目目录权限异常')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as script:
        info = os.fstat(script.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
                and stat.S_IMODE(info.st_mode) == 0o700, '项目入口须为当前属主的独立 0700 文件')
        raw = script.read()
        require(os.path.samestat(info, path.lstat()), '读取期间入口已替换')
    content, marker, checksum = raw.rpartition(b'\n# FeiPi sha256 ')
    line, _, body = content.partition(b'\n')
    require(marker and body.strip() and checksum == sha(content).encode() + b'\n',
            '项目入口不完整或版本不符，须核对受管安装')
    prefix = b'# FeiPi project-run '
    require(line.startswith(prefix), '缺少项目入口')
    version, _, data = line[len(prefix):].partition(b' ')
    identity = json.loads(data)
    require((version == b'v1' and 'launch' not in identity)
            or (version == b'v2' and re.fullmatch('[a-f0-9]{64}', identity.get('launch', ''))),
            '项目入口版本与隔离绑定不符')
    return identity, sha(raw)


def project_identity(repo):
    return installation(repo)[0]


def matches_workdir(repo, installed, raw):
    if 'launch' in installed:
        return raw == str(repo.with_name('run'))
    # 同 project-run.checkout_path。直绑允许尾斜杠，不解析 .. 或链接别名。
    return (isinstance(raw, str) and Path(raw) == repo and repo.is_absolute()
            and repo.resolve(strict=True) == repo)


def check_resource(repo, installed, query):
    """目录模式由已安装入口确定。任务外同步与任务内交付使用同一份资源证据。"""
    resources = query('project', 'resource', 'list', installed['project'])
    require(len(resources) == 1 and resources[0].get('id'), '须核对唯一项目资源')
    resource = resources[0]
    ref = resource['resource_ref']
    require(installed['daemon'] and resource['workspace_id'] == installed['workspace']
            and resource['project_id'] == installed['project']
            and resource['resource_type'] == 'local_directory' and ref['execution_mode'] == 'in_place'
            and ref['daemon_id'] == installed['daemon'] and matches_workdir(repo, installed, ref['local_path'])
            and project_identity(repo) == installed,
            '交付运行目录、资源或固定副本已变化')
    if 'launch' in installed:
        # 与独立安装的 project-run v2 的 launch_id 使用同一摘要格式。
        work = repo.with_name('run')
        info = work.lstat()
        ids = [(s.st_dev, s.st_ino) for s in (repo.stat(), (repo / '.git').lstat())]
        expected = sha(json.dumps([resource['id'], info.st_dev, info.st_ino, ids]).encode())
        require(work.resolve(strict=True) == work and work.is_dir() and not work.samefile(repo)
                and info.st_uid == os.getuid() and info.st_mode & 0o7777 == 0o700
                and installed['launch'] == expected, '隔离运行目录或固定副本已变化')
    return resource['id']


def check_launch(repo, installed, active, query):
    """任务内额外核对本轮实际工作目录，独立终端不构造 Run。"""
    require(active.get('workspace_id') == installed['workspace']
            and matches_workdir(repo, installed, active.get('work_dir')),
            '交付运行的实际目录不符')
    return check_resource(repo, installed, query)


def binding(repo, policy=None):
    root = repo.parent
    config = private(policy or root / 'local-delivery.json')
    identity = project_identity(repo)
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
    require(config.get('paths') or config.get('patterns'), '缺少项目源码范围')
    for key in ('paths', 'inputs', 'patterns', 'exclude'):
        if key in config:
            for rule in paths(config[key]):
                if key in ('patterns', 'exclude'):
                    pattern(rule)
    require(isinstance(config['check'], list) and config['check']
            and all(isinstance(arg, str) and arg for arg in config['check']), '缺少项目测试命令')
    return config


def tree(repo, rev, names, include=None):
    entries = {}
    for row in git(repo, 'ls-tree', '-rz', rev, '--', *names).split(b'\0'):
        if row:
            meta, name = row.decode().split('\t', 1)
            if include and not include(name):
                continue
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


def manifest(repo, config, base, head, files=None):
    require(all(re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', v) for v in (base, head)), '需要完整提交号')
    git(repo, 'merge-base', '--is-ancestor', base, head)
    changed = git(repo, 'diff', '--no-renames', '--name-only', '-z', base, head, '--').decode().split('\0')[:-1]
    names = paths(changed)
    require(files is None or paths(files) == names, '提交差异与本次清单不一致')
    require(all(allowed(config, n) for n in names), '超出项目源码范围或命中保护规则')
    # 快进同时引入中间提交。禁止夹带已撤销的清单外文件，合并提交只计自身引入的差异。
    history = git(repo, 'log', '--format=', '--no-renames', '-c', '--name-only', '-z', base + '..' + head)
    require(set(history.decode().split('\0')) - {''} <= set(names), '中间提交含清单外文件')
    tree(repo, head, names)
    return names


def distinct_target(prior, location, identity):
    # 旧回执可能只有路径或组合摘要。缺证不能排除改名，也不按现状补签。
    recorded = prior.get('target_object')
    if not isinstance(recorded, dict):
        return False
    pairs = [(prior.get('target'), location), (recorded.get('root'), identity['root']),
             (recorded.get('git'), identity['git'])]
    return all(isinstance(old, str) and re.fullmatch('[a-f0-9]{64}', old) and old != new
               for old, new in pairs)


def check_delivered(repo, config, current):
    """回执只限制重放。更换区间或原卡不能撤销同一目标分支已交付的历史。"""
    target = Path(config['target'])
    location = sha(str(target).encode())
    reason = '目标已回退或已交付历史无法确认，保留回执，禁止扩大区间重发'
    identity = local_identity(target)
    require(identity and identity['root'] and identity['git'], reason)
    tips = set()
    for saved in repo.parent.glob('delivery-*.json'):
        prior = private(saved)
        require(prior.get('project') == config['project'] and prior.get('branch'), reason)
        if prior['branch'] != config['branch'] or distinct_target(prior, location, identity):
            continue
        require(re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}', prior.get('head', '')), reason)
        tips.add(prior['head'])
    if tips:
        require(not os.path.lexists(target / '.git/info/grafts')
                and value(target, 'rev-parse', '--is-shallow-repository') == 'false', reason)
        for tip in tips - {current}:
            try:
                git(target, 'merge-base', '--is-ancestor', tip, current)
            except ValueError:
                raise ValueError(reason) from None


def inspect(repo, config, base, head, files):
    names = manifest(repo, config, base, head, files)
    # 独立仓库及其关联工作树都能提供候选，拒绝漏交的源码。
    worktrees = git(repo, 'worktree', 'list', '--porcelain', '-z').decode().split('\0\0')
    candidates = [Path(t.split('\0')[0].removeprefix('worktree ')) for t in worktrees
                  if 'HEAD ' + head in t.split('\0')]
    require(candidates, '候选必须来自当前项目检出的提交')
    for source in candidates:
        pending = git(source, 'status', '--porcelain', '-z', '--no-renames', '--untracked-files=all')
        require(value(source, 'rev-parse', 'HEAD') == head
                and not any(allowed(config, row[3:]) for row in pending.decode().split('\0') if row),
                '允许范围仍有未提交源码，核对新增、修改和删除')
        compare(source, head, names)
    target = Path(config['target'])
    current = value(target, 'rev-parse', 'HEAD')
    require(current in (base, head), '目标主干已变化，需整合并重新验证')
    check_delivered(repo, config, current)
    for marker in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply', 'index.lock'):
        require(not (target / '.git' / marker).exists(), '目标仓库有进行中的 Git 操作')
    compare(target, current, names)
    return current, names


def test_commit(repo, config, head, files):
    """只提取绑定允许的测试输入和本次文件。不给测试进程继承任务凭据。"""
    def include(name):
        return name in files or allowed(config, name, inputs=True)

    with tempfile.TemporaryDirectory(dir=repo.parent / 'tmp') as folder:
        work = Path(folder) / 'src'
        work.mkdir()
        inventory = Path(folder) / 'changes.json'
        inventory.write_text(json.dumps(files, ensure_ascii=False))
        for name, (mode, oid) in tree(repo, head, [], include).items():
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as out:
                out.write(git(repo, 'cat-file', 'blob', oid))
            path.chmod(int(mode, 8) & 0o777)
        env = dict(HOME=folder, TMPDIR=folder, PATH=os.environ['PATH'], LANG='en_US.UTF-8',
                   GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL='file',
                   GIT_TERMINAL_PROMPT='0', PYTHONDONTWRITEBYTECODE='1', DELIVERY_HEAD=head, DELIVERY_FILES=str(inventory))
        result = subprocess.run(config['check'], cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        require(not result.returncode, '候选提交在独立目录测试失败，未交付')
        return sha(result.stdout)


# 操作包和独立安装的 project-run 分开发布。地址判定须按相同格式计算。
def directory_id(folder):
    if not folder.is_dir():
        return None
    info = folder.stat()
    return sha(json.dumps([info.st_dev, info.st_ino, getattr(info, 'st_birthtime', None)]).encode())


def local_identity(folder):
    # 本地快进总是明确的工作仓，直接核对两级目录，不作 URL 解析或后缀推断。
    if folder.is_absolute() and (folder / '.git').is_dir() and not (folder / '.git').is_symlink():
        return dict(git=directory_id(folder / '.git'), root=directory_id(folder))


def push_identity(url):
    """只接受本机明确仓根或网络地址，不用父仓、补后缀或远端别名猜测对象。"""
    address = os.fsdecode(url)
    if address.startswith('file://'):
        # Git 按文件路径处理尾部的 ? 和 #。只接受规范 file:/// URI，拒绝不同解析。
        path = unquote(address[len('file://'):], errors='strict')
        if (not path.startswith('/') or path.startswith(('/~', '//')) or '\0' in path
                or Path(path).as_uri() != address):
            return None
        address = path
    elif re.match(r'^(?:https?|ssh|git)://|^[^/:]+:(?!:)', address):
        return dict(network=True)
    folder = Path(address)
    if not folder.is_absolute() or not folder.is_dir():
        return None
    # 只支持普通独立仓和裸仓。拒绝 gitfile、非标准共享目录及歧义缩写。
    meta = folder / '.git'
    if not os.path.lexists(meta):
        meta = folder
    if not meta.is_dir() or os.path.lexists(meta / 'commondir'):
        return None
    # 让 Git 严格判定该目录本身。独立的 x 和 x.git 可以并存，不能借用相邻仓或父仓。
    resolved = subprocess.run(['git', 'rev-parse', '--resolve-git-dir', str(meta)],
                              env={k: v for k, v in os.environ.items() if not k.startswith('GIT_')},
                              capture_output=True, timeout=30)
    if resolved.returncode or resolved.stderr:
        return None
    # 比较实际对象，覆盖大小写不敏感卷上的 .GIT 和指向元数据目录的别名。
    actual = meta.resolve(strict=True)
    dotgit = actual.parent / '.git'
    root = actual.parent if dotgit.is_dir() and actual.samefile(dotgit) else folder
    return dict(git=directory_id(meta), root=directory_id(root))


def push_destination(repo):
    urls = git(repo, 'remote', 'get-url', '--all', '--push', 'origin').splitlines()
    require(len(urls) == 1 and git(repo, 'ls-remote', '--get-url', '--', os.fsdecode(urls[0])) == urls[0] + b'\n',
            '须核对唯一、无歧义的推送地址')
    endpoint = push_identity(urls[0])
    require(endpoint, '无法核实推送端的实际仓库')
    return sha(urls[0]), endpoint


def check_history(repo, card, base, head, current, *, reserve=False, reserved=None):
    """校验 project-run v2 交接记录。任务外授权的历史补交沿用各自的终端入口。"""
    if card['status'] in ('sync', 'done'):
        return
    reason = '交付范围含其他工单或来源不明的提交，保留现场，由原卡核实历史和绑定'
    path = repo.with_name('.project-run.json')
    marker = repo.with_name('.project-run.pgid')
    require(path.exists() and not marker.is_symlink() and marker.is_file()
            and marker.read_text() == str(os.getpgrp()), reason)
    record = private(path)
    checksum = record.pop('checksum')
    history = record.get('history')
    policy = repo.with_name('local-delivery.json')
    target_id = local_identity(Path(private(policy)['target']))
    ids = [(info.st_dev, info.st_ino) for info in (repo.stat(), (repo / '.git').lstat())]
    revision = card.get('description_revision', card.get('revision'))
    scope = [project_identity(repo), card['assignee_id'], revision, card.get('description'), ids]
    owner = dict(issue=card['id'], scope=sha(json.dumps(scope, sort_keys=True).encode()),
                 resource=card['delivery_resource'])
    require(record['version'] == 2 and checksum == sha(json.dumps(record, sort_keys=True).encode())
            and path.stat().st_nlink == 1 and record['pending'] is True and record['sending'] is False
            and record['owner'] == owner and history and history['owner'] == owner
            and record['state']['head'] == history['head'] == head
            and history['targets'] == record['destinations']
            and (history['targets']['push'], history['targets']['endpoint']) == push_destination(repo)
            and history['targets']['local'] == sha(policy.read_bytes())
            and target_id and target_id.get('git') and history['targets']['target'] == target_id
            and target_id['git'] != history['targets']['endpoint'].get('git')
            and not os.path.lexists(repo / '.git/info/grafts')
            and value(repo, 'rev-parse', '--is-shallow-repository') == 'false'
            and history['base'] == value(repo, 'merge-base', history['base'], base)
            and history['base'] == value(repo, 'merge-base', history['base'], history['local_floor']), reason)
    if reserved is not None:
        # 仅本次调用在 fetch 后可以凭刚刚保存在内存的摘要继续快进。
        require(checksum == reserved and history['local_floor'] == head, reason)
        return
    require(history['local_floor'] == value(repo, 'merge-base', history['local_floor'], current), reason)
    if reserve and history['local_floor'] != head:
        # 在任何传输前独立占用整个区间。仅表示禁止重发，不能代替目标读回。
        updated = dict(record, history=dict(history, local_floor=head))
        updated['checksum'] = sha(json.dumps(updated, sort_keys=True).encode())
        with tempfile.TemporaryDirectory(dir=repo.parent) as folder:
            staged = Path(folder) / path.name
            persist_intent(staged, updated)
            require(private(path) == dict(record, checksum=checksum), '交接记录已变化，保留现场')
            staged.replace(path)
            sync_directory(repo.parent)
        require(private(path) == updated, '本地交付下限读回失败')
        return updated['checksum']
    return checksum


def evidence(config, card, base, head, files):
    require(card['project_id'] == config['project'] and card['workspace_id'] == config['workspace']
            and re.fullmatch('[a-zA-Z0-9_-]+', card['id']), '原卡归属不符')
    version = {}
    if card.get('status') in ('in_review', 'sync', 'done'):
        # 回执、核验和两条结卡路径都必须指向交付时的仓库，不能沿用同路径的副本。
        repo = Path(config['source'])
        target = Path(config['target'])
        destination = push_destination(repo)
        ids = [local_identity(folder) for folder in (repo, target)]
        require(ids[0] and ids[1] and ids[1]['root'] and ids[1]['git']
                and ids[1]['git'] != destination[1].get('git'),
                '本地目标须独立于推送端')
        resource = card['resource'] if card['status'] == 'sync' else card['delivery_resource']
        require(resource, '缺少本次资源标识')
        # 只用独立的目标摘要判断历史连续性。计划、恢复和结卡仍校验完整绑定。
        version = dict(history_version=2, target=sha(str(target).encode()), target_object=ids[1],
                       checkout=sha(json.dumps([installation(repo), resource, ids, destination],
                                               sort_keys=True).encode()))
    return dict(**version, project=config['project'], issue=card['id'],
                revision=card['revision'], stage=card.get('status'),
                scope=sha(json.dumps({k: v for k, v in card.items() if k not in (
                    'revision', 'updated_at', 'last_activity_at', 'status', 'status_name',
                    'status_category', 'stage', 'position')}, sort_keys=True).encode()),
                branch=config['branch'], binding=sha(json.dumps(config, sort_keys=True).encode()),
                base=base, head=head, files=paths(files))


def receipt(repo, card):
    return repo.parent / ('delivery-' + card['id'] + '.json')


def verify(repo, card, *, posted=False):
    config = binding(repo)
    saved = receipt(repo, card)
    require(not os.path.lexists(saved.with_suffix('.pending')), '已有待核交付，请先用原卡回查目标')
    proof = private(saved)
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
    check_delivered(repo, config, proof['head'])
    manifest(target, config, proof['base'], proof['head'], proof['files'])
    compare(target, proof['head'], proof['files'])
    return proof


def persist_intent(pending, proof):
    # 与最终回执同目录。独占创建，进程中断留下的残缺记录也须先核实。
    with pending.open('x') as stream:
        os.fchmod(stream.fileno(), 0o600)
        json.dump(proof, stream)
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(pending.parent)
    require(private(pending) == proof, '交付待核记录读回不符')


def sync_directory(folder):
    directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def deliver(repo, card, base, head, files, recheck, *, expected_config=None):
    config = binding(repo)
    require(expected_config is None or config == expected_config, '预检后交付绑定已变化')
    target = Path(config['target'])
    lock = os.open(target / '.git', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def unchanged():
            return (recheck() == card and binding(repo) == config
                    and os.path.samestat(os.fstat(lock), (target / '.git').lstat()))

        current, files = inspect(repo, config, base, head, files)
        check_history(repo, card, base, head, current)
        proof = evidence(config, card, base, head, files)
        saved = receipt(repo, card)
        pending = saved.with_suffix('.pending')
        require(not any(p != pending for p in repo.parent.glob('delivery-*.pending')),
                '其他交付仍待核实，禁止替换范围')
        old = private(saved) if os.path.lexists(saved) else None
        if old is not None:
            # 即使目标回到本次 base，也不能重发旧区间或用更长的区间覆盖旧回执。
            require(old['issue'] == card['id'] and old['binding'] == proof['binding']
                    and old.get('stage') == proof['stage']
                    and old.get('checkout') == proof.get('checkout')
                    and re.fullmatch('[0-9a-f]{40}|[0-9a-f]{64}', old['head'])
                    and (old['head'] == current or
                         (old['head'] != head and value(repo, 'merge-base', old['head'], current) == old['head'])),
                    '目标与已有交付回执不符，保留现场，禁止重新交付')
        recovering = os.path.lexists(pending)
        if recovering:
            # 请求结果未知时只有回查路径，不重跑测试或传输，也不替换未确认的范围。
            prior = private(pending)
            require(current == head and prior == dict(proof, test=prior['test'], receipt=prior['receipt'])
                    and re.fullmatch('[a-f0-9]{64}', prior['test'])
                    and re.fullmatch('[a-f0-9]{24}', prior['receipt']),
                    '上次本地交付未确认，核对原卡、绑定与目标，禁止重发')
            proof = prior
        elif current == head and old and old['revision'] == card['revision']:
            previous = verify(repo, card)
            require(previous == dict(proof, test=previous['test'], receipt=previous['receipt']) and unchanged(),
                    '已有回执的交付范围不同')
            return previous
        else:
            require(card['status'] != 'sync' or (current == base and old is None),
                    '目标已有候选或区间回执，不能重新认领')
            proof['receipt'] = secrets.token_hex(12)
            proof['test'] = test_commit(repo, config, head, files)
        require(unchanged()
                and inspect(repo, config, base, head, files) == (current, files), '测试期间工单、绑定或目标已变化')
        if current != head:
            require(value(target, 'ls-remote', '--get-url', '--', str(repo)) == str(repo),
                    '目标仓库改写了本地取回地址，暂停交付')
        if not recovering:
            persist_intent(pending, proof)
        reserved = check_history(repo, card, base, head, current, reserve=True)
        if current != head:
            # fetch 即可把对象带到目标，取回前和快进前分别重核。
            git(target, 'fetch', '--no-write-fetch-head', '--no-tags', '--no-recurse-submodules', str(repo), head)
            require(unchanged()
                    and inspect(repo, config, base, head, files) == (current, files), '取回期间原卡或目标已变化')
            check_history(repo, card, base, head, current, reserved=reserved)
            require(private(pending) == proof, '待核记录已变化，暂停快进')
            git(target, 'merge', '--ff-only', '--no-overwrite-ignore', '--no-autostash', '--no-edit', head)
        require(unchanged() and value(target, 'rev-parse', 'HEAD') == head, '交付后目标不符')
        compare(target, head, files)
        check_history(repo, card, base, head, head, reserved=reserved)
        require(private(pending) == proof and (private(saved) if os.path.lexists(saved) else None) == old,
                '本地交付记录发生变化，保留现场')
        os.replace(pending, saved)
        sync_directory(saved.parent)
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


@contextmanager
def terminal_domain(repo, installed):
    """与 project-run 占用相同的目录对象，不接管或清理任务的进程记录。"""
    folders = [repo.parent, repo, repo / '.git']
    if 'launch' in installed:
        folders.append(repo.with_name('run'))
    with ExitStack() as stack:
        opened = {}
        for path in folders:
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            stack.callback(os.close, fd)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            opened[path] = os.fstat(fd)

        def check():
            require(all(os.path.samestat(info, path.lstat()) for path, info in opened.items())
                    and not os.path.lexists(repo.with_name('.project-run.pgid')), '项目在用或目录已变化')
            path = repo.with_name('.project-run.json')
            if os.path.lexists(path):
                prior = private(path)
                checksum = prior.pop('checksum')
                require(checksum == sha(json.dumps(prior, sort_keys=True).encode())
                        and prior['version'] in (1, 2) and prior['pending'] is False
                        and not prior.get('sending') and not prior['state']['changes'],
                        '上次项目命令仍待核实，请先由原卡核对')
        check()
        yield check


def sync_history(repo, config, installed, query, args):
    """只读项目接口。摘要固定本次核过的区间和绑定，不授予额外权限。"""
    pid = config['project']
    target = Path(config['target'])
    with terminal_domain(repo, installed) as check:
        def project():
            item = query('project', 'get', pid)
            resource = check_resource(repo, installed, query)
            check()
            require(item['id'] == pid and item['workspace_id'] == config['workspace']
                    and not item.get('archived_at') and binding(repo) == config
                    and value(repo, 'symbolic-ref', 'HEAD') == 'refs/heads/main'
                    and value(repo, 'rev-parse', 'HEAD') == args.head
                    and all(not os.path.lexists(folder / '.git/info/grafts')
                            and value(folder, 'rev-parse', '--is-shallow-repository') == 'false'
                            for folder in (repo, target)), '须核对项目、固定副本 main 和完整历史')
            return dict(id='range-' + sha((args.base + '..' + args.head).encode()), project_id=pid,
                        workspace_id=config['workspace'], resource=resource, daemon=installed['daemon'],
                        status='sync', revision=None)

        card = project()
        current, files = inspect(repo, config, args.base, args.head, args.files or None)

        def snapshot(row):
            proof = evidence(config, row, args.base, args.head, files)
            return sha(json.dumps(proof, sort_keys=True).encode())

        plan = snapshot(card)
        if args.action == 'plan':
            return dict(plan=plan, current=current, base=args.base, head=args.head, files=len(files),
                        paths=files, branch=config['branch'], dry_run=True)
        require(args.plan == plan or ('launch' not in installed and args.plan is None),
                '须使用同一授权区间及绑定的 plan --sync 摘要')

        def recheck():
            row = project()
            require(snapshot(row) == plan, '同步范围或目录对象已变化')
            return row

        return deliver(repo, card, args.base, args.head, files, recheck, expected_config=config)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('plan', 'apply', 'recover', 'verify', 'finish', 'sync'):
        command = sub.add_parser(action)
        if action == 'plan':
            mode = command.add_mutually_exclusive_group()
            mode.add_argument('--policy', type=Path, help='只读预检的私有绑定')
            mode.add_argument('--sync', action='store_true', help='在授权终端核实项目资源和历史同步范围')
        elif action == 'sync':
            command.add_argument('--plan', help='历史同步预检摘要，隔离入口必填')
        else:
            command.add_argument('issue')
        if action in ('plan', 'recover', 'verify', 'sync'):
            command.add_argument('--profile', help='仅限非任务终端')
        if action in ('plan', 'apply', 'recover', 'sync'):
            command.add_argument('base')
            command.add_argument('head')
            command.add_argument('files', nargs='*', help='可选的独立清单，只作一致性断言')
    args = parser.parse_args()
    repo = Path.cwd()
    # 在 python -I 模式按包路径加载共享入口，不把业务目录加入模块搜索路径。
    platform = run_path(str(Path(__file__).resolve().with_name('project.py')))
    active = platform['in_task']()
    task_identity = platform['task_identity']
    profile = getattr(args, 'profile', None)
    policy = getattr(args, 'policy', None)
    syncing = args.action == 'sync' or getattr(args, 'sync', False)
    require(args.action != 'plan' or syncing or not profile, '仅历史同步预检可指定终端身份')
    require(not active or (not profile and not policy and not syncing and args.action != 'recover'
                           and os.getenv('FEIPI_PROJECT_REPO') == str(repo)), '须走当前项目独立入口')
    config = binding(repo, policy)
    if active:
        require(os.environ['MULTICA_WORKSPACE_ID'] == config['workspace'], '任务工作区不符')
    if args.action == 'plan' and not syncing:
        current, files = inspect(repo, config, args.base, args.head, args.files or None)
        return dict(current=current, head=args.head, files=len(files), paths=files, branch=config['branch'], dry_run=True)
    cli = platform['binary_path']()
    if active:
        require(os.path.isabs(cli), '本地仓库写入只允许使用执行机指定的 CLI')
    identity = task_identity() if active else None
    task = identity[2] if identity else None
    options = ['--profile', profile, '--workspace-id', config['workspace']] if profile else []

    def query(*params):
        result = subprocess.run([cli, *options, *params, '--output', 'json'], capture_output=True, timeout=90)
        require(not result.returncode, '平台调用失败，先核实原卡和已生效动作，禁止盲重发')
        return json.loads(result.stdout)

    installed, entry = installation(repo)
    if syncing:
        return sync_history(repo, config, installed, query, args)

    require(re.fullmatch('[a-zA-Z0-9_][a-zA-Z0-9_-]*', args.issue), '工单标识不符')
    if args.action == 'recover':
        require('launch' not in installed, '隔离项目的历史只允许另行授权后按区间同步')

    resource_id = None

    def read():
        nonlocal resource_id
        card = query('issue', 'get', args.issue)
        require(card['project_id'] == config['project'] and card['workspace_id'] == config['workspace']
                and args.issue in (card['id'], card.get('identifier')), '原卡项目或身份不符')
        runs = query('issue', 'runs', card['id'], '--active')
        if active:
            require(task_identity() == identity, '交付期间 Run 已切换')
            agent = identity[1]
            require(card['status'] == 'in_review' and not card['blocked_count'] and card['assignee_type'] == 'agent'
                    and card['assignee_id'] == agent and len(runs) == 1 and runs[0]['id'] == task
                    and runs[0]['agent_id'] == agent and runs[0]['issue_id'] == card['id']
                    and runs[0]['status'] == 'running', '须在原卡验收阶段由当前唯一运行交付')
            current = check_launch(repo, installed, runs[0], query)
            require(task_identity() == identity, '检查项目资源期间 Run 已切换')
        else:
            require(args.action in ('recover', 'verify') and card['status'] == 'done' and runs == [],
                    '仅允许在受权终端补交或核对无在途运行的历史完成卡')
            current = check_resource(repo, installed, query)
        require((resource_id is None or current == resource_id) and installation(repo) == (installed, entry),
                '项目资源或入口已切换')
        resource_id = current
        return dict(card, delivery_resource=current)

    card = read()
    if args.action == 'verify':
        return verify(repo, card)
    if args.action == 'finish':
        proof = gate(repo, card, task, query)
        require(verify(repo, card, posted=True) == proof and read() == card, '结卡前原卡或交付状态已变化')
        query('issue', 'status', card['id'], 'done', '--no-start')
        after = query('issue', 'get', card['id'])
        require(after['status'] == 'done' and after['revision'] == card['revision'] + 1
                and all(after[k] == card[k] for k in ('id', 'project_id', 'workspace_id', 'assignee_id', 'description')),
                '原卡回读不符，核查状态且不重发')
        return dict(proof, status='done')
    if args.action == 'recover':
        with terminal_domain(repo, installed) as check:
            def recheck():
                row = read()
                check()
                return row
            return deliver(repo, card, args.base, args.head, args.files or None, recheck, expected_config=config)
    return deliver(repo, card, args.base, args.head, args.files or None, read, expected_config=config)


if __name__ == '__main__':
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f'本地交付未确认，保留现场核实。{error}') from None
