"""Workbench 复制到项目私有目录。仅对通过核对的当前工单子进程设置环境。"""
from contextlib import ExitStack, contextmanager, suppress
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import signal
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import unquote


BINDING = None  # 本机安装时写入无凭据的项目标识和来源摘要
RECHECK_INTERVAL = 15
POLL_INTERVAL = 0.25


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def output(*argv, watch=None):
    # 远端复查和 Git 查询可能很慢。分段排空管道，期间持续核对本地任务与目录。
    deadline = time.monotonic() + 30
    with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
        try:
            while True:
                if watch:
                    watch()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(argv, 30)
                try:
                    stdout, _ = proc.communicate(timeout=min(remaining, POLL_INTERVAL) if watch else remaining)
                    break
                except subprocess.TimeoutExpired:
                    continue
        except BaseException:
            proc.kill()
            raise
    if watch:
        watch()
    require(proc.returncode == 0, f'{argv[0]} 查询失败，核对本轮任务身份和工作目录')
    return stdout.strip()


def origin_hash(repo, watch=None):
    origin = output('git', '-C', str(repo), 'remote', 'get-url', 'origin', watch=watch)
    require(origin.rstrip('/').removesuffix('.git').endswith('/' + repo.parent.name),
            'origin 与项目目录标识不符')
    return hashlib.sha256(origin.encode()).hexdigest()


def environment(repo, origin, watch=None):
    root = repo.parent
    require(not any(os.environ.get(k) for k in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR', 'GIT_INDEX_FILE')),
            '请清除其他 Git 副本的环境覆盖')
    require(repo.name == 'repo' and repo.is_absolute() and repo.resolve(strict=True) == repo
            and root.parent == Path.home() / '.local/share/multica/projects'
            and re.fullmatch('[a-zA-Z0-9_-]+', root.name), '项目副本位置不符')
    require(root.stat().st_uid == os.getuid() and not root.stat().st_mode & 0o022,
            '项目目录属主或权限异常')
    for name in ('.git', 'AGENTS.md'):
        p = repo / name
        require(not p.is_symlink() and (p.is_dir() if name == '.git' else p.is_file()), f'无效的 {name}')
    require(output('git', '-C', str(repo), 'rev-parse', '--show-toplevel', watch=watch) == str(repo)
            and output('git', '-C', str(repo), 'branch', '--show-current', watch=watch) == 'main'
            and origin_hash(repo, watch) == origin, 'Git 副本、main 分支或来源有变化')
    for path in ('cache', 'tmp', 'data'):
        folder = root / path
        require(folder.is_dir() and not folder.is_symlink() and folder.stat().st_uid == os.getuid()
                and not folder.stat().st_mode & 0o077, f'{path} 目录缺失或权限异常')
    cache = root / 'cache'
    paths = dict(FEIPI_PROJECT_REPO=repo, FEIPI_DATA_DIR=root / 'data', FEIPI_TMP_ROOT=root / 'tmp',
                 FEIPI_CACHE_DIR=cache, XDG_CACHE_HOME=cache, MPLCONFIGDIR=cache / 'matplotlib',
                 PIP_CACHE_DIR=cache / 'pip', PYTHONPYCACHEPREFIX=cache / 'pycache',
                 UV_CACHE_DIR=cache / 'uv', npm_config_cache=cache / 'npm')
    require(all(not p.is_symlink() and (not p.exists() or p.is_dir()) for p in paths.values()),
            '环境目录含链接或普通文件')
    return dict(FEIPI_PROJECT_KEY=root.name, **{k: str(v) for k, v in paths.items()})


def current_task():
    env = os.environ
    # 池化 Codex 的每轮任务标识随原生 CLI 的私有覆盖文件更新。
    if env.get('MULTICA_TASK_ENV_FILE'):
        path = Path(env['MULTICA_TASK_ENV_FILE'])
        require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
                and not path.stat().st_mode & 0o077, '任务上下文权限异常')
        data = json.loads(path.read_text())
        require(data.get('active') is True, '任务上下文已失效')
        env = data['env']
    # 这里只跟踪执行租约。凭据由下面的官方 CLI 请求核实。
    require(isinstance(env.get('MULTICA_TASK_ID'), str) and env['MULTICA_TASK_ID'].strip(),
            '任务身份缺少本轮 Run，无法绑定项目写入')
    return env['MULTICA_TASK_ID']


def query(*args, watch=None):
    # 本脚本在可写的项目目录下执行；命令来源不能由该目录的 PATH 决定。
    cli = os.environ.get('MULTICA_CLI_PATH', '')
    require(os.path.isabs(cli), '项目写入只接受执行机指定的绝对路径，禁止回退到 PATH')
    try:
        return json.loads(output(cli, *args, '--output', 'json', watch=watch))
    except (ValueError, OSError, subprocess.SubprocessError):
        if watch:
            watch()
        raise ValueError(f'Multica {args[0]} {args[1]} 查询失败，请核对任务身份和客户端') from None


def context(binding, issue, repo, watch=None):
    task = current_task()
    agent = os.environ.get('MULTICA_AGENT_ID')
    ws, pid = binding['workspace'], binding['project']
    require(agent and ws == os.environ.get('MULTICA_WORKSPACE_ID')
            and binding['server'] == os.environ.get('MULTICA_SERVER_URL', '').rstrip('/'),
            '执行身份、服务或工作区不符')
    require(re.fullmatch(r'[a-zA-Z0-9_-]+', issue) and not issue.startswith('-'), '工单号无效')
    card = query('issue', 'get', issue, watch=watch)
    require(card.get('status') in ('todo', 'in_progress', 'in_review', 'blocked'), '工单不在可执行阶段')
    require(card['workspace_id'] == ws and card['project_id'] == pid
            and card['assignee_type'] == 'agent' and card['assignee_id'] == agent,
            '工单归属或指派不符')
    runs = query('issue', 'runs', card['id'], '--active', watch=watch)
    require(len(runs) == 1 and runs[0]['id'] == task and runs[0]['issue_id'] == card['id']
            and runs[0]['workspace_id'] == ws and runs[0]['agent_id'] == agent and runs[0]['status'] == 'running',
            '当前执行不属于这张工单')
    project = query('project', 'get', pid, watch=watch)
    require(project['workspace_id'] == ws and project['id'] == pid and not project.get('archived_at')
            and project['visibility'] == 'private' and project['lead_type'] == 'agent'
            and project['lead_id'] == agent and (project.get('description') or '').strip(),
            '请核对项目负责人、可见性和项目说明')
    resources = query('project', 'resource', 'list', pid, watch=watch)
    require(len(resources) == 1 and resources[0].get('id')
            and resource_repo(resources[0], ws, pid, binding['daemon']) == repo,
            '执行目录与项目资源不符')
    launch = launch_id(repo, resources[0])
    require(launch == binding.get('launch'), '运行目录、资源或副本已变化，请核对安装版本')
    if launch:
        require(runs[0].get('work_dir') == str(repo.with_name('run')), '本轮执行目录与隔离目录不符')
    require(isinstance(card['id'], str) and re.fullmatch(r'[a-zA-Z0-9_-]+', card['id']), '原卡标识无效')
    # 工单号和 UUID 可指向同一张卡。Run 每次重新核对，不用作跨轮归属。
    revision = card.get('description_revision', card.get('revision'))
    scope = digest([binding, agent, revision, card.get('description'), checkout_id(repo)])
    # 直绑没有 launch。提交归属必须绑定当时实际资源，不能由下次交付补填。
    owner = dict(issue=card['id'], scope=scope, resource=resources[0]['id'])
    return project, environment(repo, binding['origin'], watch), task, owner


def checkout_path(resource):
    raw = resource['resource_ref']['local_path']
    path = Path(raw)
    require(path.is_absolute() and '..' not in path.parts and path.name in ('repo', 'run'),
            '项目目录必须是固定副本或同级运行目录')
    if path.name == 'run':
        require(str(path) == raw and resource.get('id')
                and path.parent.parent.parts[-4:] == ('.local', 'share', 'multica', 'projects')
                and re.fullmatch(r'[a-zA-Z0-9_-]+', path.parent.name), '无法定位隔离目录所属项目')
    return path.with_name('repo')


def resource_repo(resource, workspace, pid, daemon):
    ref = resource['resource_ref']
    require(resource['workspace_id'] == workspace and resource['project_id'] == pid
            and resource['resource_type'] == 'local_directory' and ref['execution_mode'] == 'in_place'
            and daemon and ref['daemon_id'] == daemon, '请核对本机项目资源和执行方式')
    return checkout_path(resource)


def launch_id(repo, resource):
    """只信安装时固定的目录对象。运行目录中的文件不参与授权、Git 检查或交付。"""
    if Path(resource['resource_ref']['local_path']) == repo:
        return None
    work = repo.with_name('run')
    info = work.lstat()
    require(resource.get('id') and resource['resource_ref']['local_path'] == str(work)
            and stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700 and work.resolve(strict=True) == work
            and not work.samefile(repo), '隔离运行目录或资源不符')
    return digest([resource['id'], info.st_dev, info.st_ino, checkout_id(repo)])


def check_separation(repo):
    # 被忽略的同名文件也不能混入副本。先查每一级链接，避免沿目录链接访问外部文件。
    meta = repo / '.multica'
    instructions = (repo / 'AGENTS.md').lstat()
    require(stat.S_ISREG(instructions.st_mode) and instructions.st_nlink == 1
            and not meta.is_symlink() and not (meta / 'project').is_symlink()
            and not os.path.lexists(meta / 'project/resources.json'),
            '副本含链接或同名运行文件，保留现场核实')


@contextmanager
def write_domain(repo, *, isolated=False):
    # 锁住目录对象，入口脚本原子替换或路径别名不会产生第二把锁。
    paths = [repo.parent, repo, *(repo.parent / name for name in ('data', 'cache', 'tmp'))]
    if isolated:
        paths.extend([repo.with_name('run'), repo / '.git'])
    with ExitStack() as stack:
        opened = {}
        for path in paths:
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            stack.callback(os.close, fd)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('项目写入中，请先核对原任务结果，禁止重复派发') from None
            opened[path] = os.fstat(fd)

        def check():
            require(all(os.path.samestat(stat, path.lstat()) for path, stat in opened.items()), '项目目录已切换')
            if isolated:
                require(stat.S_IMODE(repo.with_name('run').lstat().st_mode) == 0o700, '运行目录权限变化')
                check_separation(repo)

        check()
        yield check


def check_previous(repo):
    marker = repo.parent / '.project-run.pgid'
    if marker.is_symlink() or marker.exists():
        require(not marker.is_symlink() and marker.is_file() and marker.stat().st_uid == os.getuid()
                and marker.stat().st_nlink == 1 and not marker.stat().st_mode & 0o077,
                '项目进程记录异常')
        saved = marker.read_text()
        require(re.fullmatch('[1-9][0-9]{0,9}', saved) and 1 < int(saved) < 2**31,
                '项目进程记录损坏，须核实残留进程')
        require(not group_alive(int(saved)), '上次命令仍有残留进程，请核实后再执行')
        marker.unlink()
    return marker


def group_alive(group):
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # 包括进程组退出中的短暂拒绝。未确认消失前仍须保护原写域。
        return True
    return True


GIT = ('git', '--no-pager', '--no-optional-locks', '-c', 'core.fsmonitor=false',
       '-c', 'core.untrackedCache=false', '-c', 'core.filemode=true')
RECOVERY = '请用原卡核对 HEAD、索引和工作区，确认已发生的写入。归属不明时保留现场交运维复核。'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def checkout_id(repo):
    return [(info.st_dev, info.st_ino) for info in (repo.stat(), (repo / '.git').lstat())]


def inspect_git(*args):
    result = subprocess.run([*GIT, *args], capture_output=True, timeout=30)
    require(not result.returncode and not result.stderr, '无法完整检查 Git 现场。' + RECOVERY)
    return result.stdout


def file_digest(name):
    # 保留文件名字节。不能沿已被换成链接的父目录读取仓外内容。
    path = Path(os.fsdecode(name))
    require(not path.is_absolute() and '..' not in path.parts and not any(p.is_symlink() for p in path.parents),
            '变更路径异常。' + RECOVERY)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode):
        content = hashlib.sha256(os.readlink(name))
    else:
        require(stat.S_ISREG(info.st_mode), '非普通文件无法确认归属。' + RECOVERY)
        content = hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                content.update(block)
    require(info.st_ctime_ns == path.lstat().st_ctime_ns, '检查期间文件已变化。' + RECOVERY)
    return info.st_mode, content.hexdigest()


def snapshot(repo, *, refuse_changes=None):
    git = repo / '.git'
    for name in ('index.lock', 'MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-apply',
                 'rebase-merge', 'sequencer', 'BISECT_START'):
        require(not os.path.lexists(git / name), '有未结束的 Git 操作。' + RECOVERY)
    index = inspect_git('ls-files', '--stage', '-v', '-z')
    require(all(row.startswith(b'H ') for row in index.split(b'\0') if row),
            '索引有冲突或隐藏路径。' + RECOVERY)
    status = inspect_git('status', '--porcelain=v2', '-z', '--branch', '--no-renames',
                         '--untracked-files=all', '--ignore-submodules=none')
    oid, branch, *rows = status.split(b'\0')
    require(re.fullmatch(rb'# branch.oid (?:[0-9a-f]{40}|[0-9a-f]{64}|\(initial\))', oid)
            and branch == b'# branch.head main', '无法核实 main 基线。' + RECOVERY)
    paths = []
    for row in rows:
        if not row or row.startswith(b'# '):
            continue
        if refuse_changes:
            raise ValueError(refuse_changes + RECOVERY)
        if row.startswith(b'? '):
            name = row[2:]
        else:
            fields = row.split(b' ', 8)
            require(len(fields) == 9 and fields[0] == b'1' and fields[2] == b'N...',
                    '无法确认冲突或子模块的归属。' + RECOVERY)
            name = fields[-1]
        paths.append((row.hex(), file_digest(name)))
    return dict(head=oid.split()[-1].decode(),
                changes=digest([hashlib.sha256(index).hexdigest(), paths]) if paths else '')


def read_receipt(path):
    if not os.path.lexists(path):
        return None
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o600 and info.st_size <= 4096,
            '交接记录类型或权限异常。' + RECOVERY)
    try:
        data = json.loads(path.read_bytes())
        if (data.pop('checksum') == digest(data) and data['version'] in (1, 2)
                and re.fullmatch(r'[a-zA-Z0-9_-]+', data['owner']['issue'])):
            return data
    except (ValueError, TypeError, AttributeError, KeyError):
        pass
    raise ValueError('交接记录损坏或版本不符。' + RECOVERY)


def save_receipt(path, previous, data):
    with TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder) / path.name
        with staged.open('x') as stream:
            json.dump(dict(data, checksum=digest(data)), stream)
            stream.flush()
            os.fsync(stream.fileno())
        require(read_receipt(path) == previous, '交接记录已变化。' + RECOVERY)
        staged.replace(path)
        require(read_receipt(path) == data, '交接记录读回失败。' + RECOVERY)


MAIN = 'refs/heads/main'
PUSH = ['git', 'push', 'origin', 'HEAD:' + MAIN]
HISTORY_ERROR = ('本次交付含其他工单或无法证明归属的提交，或目标已变化。'
                 '保留现场，原卡核对实际目标与提交范围，禁止重置或补推。')


def directory_id(folder):
    if not folder.is_dir():
        return None
    info = folder.stat()
    return digest([info.st_dev, info.st_ino, getattr(info, 'st_birthtime', None)])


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


def targets(repo):
    # 只存有效 push URL 与私有交付规则的摘要，不把凭据写入记录。
    urls = inspect_git('remote', 'get-url', '--push', '--all', 'origin').splitlines()
    policy = repo.with_name('local-delivery.json')
    local = target = None
    if os.path.lexists(policy):
        info = policy.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and not info.st_mode & 0o077, '本地交付绑定不安全。' + RECOVERY)
        content = policy.read_bytes()
        local = hashlib.sha256(content).hexdigest()
        target = local_identity(Path(json.loads(content)['target']))
    return dict(push=hashlib.sha256(urls[0]).hexdigest() if len(urls) == 1 else None,
                endpoint=push_identity(urls[0]) if len(urls) == 1 else None, local=local, target=target)


def complete_graph(repo):
    require(not os.path.lexists(repo / '.git/info/grafts') and not os.getenv('GIT_GRAFT_FILE')
            and not os.getenv('GIT_SHALLOW_FILE')
            and inspect_git('rev-parse', '--is-shallow-repository') == b'false\n',
            '须核对完整的原始提交历史。' + RECOVERY)


def commit_range(repo, log, old, new, history, owner, destinations):
    # 仅认本命令的 post-commit 逐个观察到的单亲提交。快进到旧对象、合并和改写均不认领。
    if not log.exists() or old == '(initial)' or destinations != targets(repo):
        return None
    complete_graph(repo)
    commits = log.read_text().splitlines()
    parent = old
    for commit in commits:
        if not re.fullmatch('[0-9a-f]{40}|[0-9a-f]{64}', commit):
            return None
        raw = inspect_git('--no-replace-objects', 'cat-file', 'commit', commit).split(b'\n\n', 1)[0]
        if [line for line in raw.splitlines() if line.startswith(b'parent ')] != [b'parent ' + parent.encode()]:
            return None
        parent = commit
    if parent != new:
        return None
    if history and history['owner'] == owner and history['targets'] == destinations:
        return dict(history, head=new)
    return dict(owner=owner, targets=destinations, base=old, head=new, floor=old, local_floor=old)


def remote_head(repo, history, verify):
    live = targets(repo)
    expected = history['targets']
    require(live['push'] and live['endpoint'] and all(live[k] == expected[k] for k in ('push', 'endpoint', 'local')),
            HISTORY_ERROR)
    if live['local']:
        require(live['target'] and live['target'] == expected['target'] and live['target'].get('git'),
                '无法核实本地交付目标，暂停推送')
        require(live['endpoint'].get('git') != live['target']['git'],
                '推送与本地交付指向同一仓库，暂停推送，请核实绑定。')
    url = inspect_git('remote', 'get-url', '--push', 'origin').rstrip(b'\n')
    require(inspect_git('ls-remote', '--get-url', '--', os.fsdecode(url)) == url + b'\n',
            '推送地址存在别名或二次改写，不能核实同一目标')
    try:
        line = output('git', 'ls-remote', '--refs', '--exit-code', '--', os.fsdecode(url), MAIN,
                      watch=verify)
    except (subprocess.SubprocessError, ValueError):
        raise ValueError('无法核实实际推送目标，先查远端 main，禁止盲目补推。') from None
    require(re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})\trefs/heads/main', line), HISTORY_ERROR)
    return line.split()[0]


def push_plan(repo, owner, history, sending, verify):
    if history and history['owner'] != owner:
        raise ValueError(f"当前提交属于原卡 {history['owner']['issue']} 的另一交付范围。" + HISTORY_ERROR)
    require(history, HISTORY_ERROR)
    complete_graph(repo)
    tip = remote_head(repo, history, verify)
    head = history['head']
    if tip == head:
        return None
    require(not sending, '上次推送结果未核实，保留现场，禁止补推。')
    # floor 是本卡起点或上次已核实的推送。远端回退、分叉或缺少前卡历史都不能放行。
    for left, right in ((history['floor'], tip), (tip, head)):
        require(subprocess.run([*GIT, '--no-replace-objects', 'merge-base', '--is-ancestor', left, right],
                               capture_output=True, timeout=30).returncode == 0, HISTORY_ERROR)
    return tip


def run_hook(folder, name, *args):
    """Git 在受管命令中回调。把原钩子的参数和标准输入原样传递。"""
    info = json.loads((Path(folder) / 'hook.json').read_text())
    data = None
    if name == 'pre-push':
        data = sys.stdin.buffer.read()
        rows = data.splitlines()
        history, tip = info['push']
        expected = [history['head'].encode(), MAIN.encode(), tip.encode()]
        if (len(args) != 2 or args[0] != 'origin'
                or hashlib.sha256(os.fsencode(args[1])).hexdigest() != history['targets']['push']
                or push_identity(args[1]) != history['targets']['endpoint']
                or len(rows) != 1 or rows[0].split()[1:] != expected):
            sys.exit('推送目的地、引用或历史已变化，拒绝交付')
    elif (Path.cwd() == Path(info['repo'])
          and inspect_git('branch', '--show-current') == b'main\n'):
        with (Path(folder) / 'commits').open('ab') as stream:
            stream.write(inspect_git('rev-parse', 'HEAD'))
    old = info['previous']
    if os.access(old, os.X_OK):
        sys.exit(subprocess.run([old, *args], input=data).returncode)


def command_hooks(repo, folder, env, push=None):
    """只影响本次子进程。保留已有钩子，推送时核实接收端实际通告的旧值。"""
    original = Path(os.fsdecode(inspect_git('rev-parse', '--path-format=absolute',
                                            '--git-path', 'hooks').rstrip(b'\n')))
    hooks = folder / 'hooks'
    hooks.mkdir()
    name = 'pre-push' if push else 'post-commit'
    if original.is_dir():
        for hook in original.iterdir():
            if hook.name != name:
                (hooks / hook.name).symlink_to(hook)
    info = dict(repo=str(repo), previous=str(original / name), push=push)
    (folder / 'hook.json').write_text(json.dumps(info))
    script = hooks / name
    invoke = shlex.join([sys.executable, '-I', '-c',
                         "import sys, runpy; runpy.run_path(sys.argv[1])['run_hook'](*sys.argv[2:])",
                         str(repo.with_name('project-run')), str(folder), name])
    script.write_text('#!/bin/sh\nexec ' + invoke + ' "$@"\n')
    script.chmod(0o700)
    count = int(env.get('GIT_CONFIG_COUNT', 0))
    env[f'GIT_CONFIG_KEY_{count}'] = 'core.hooksPath'
    env[f'GIT_CONFIG_VALUE_{count}'] = str(hooks)
    env['GIT_CONFIG_COUNT'] = str(count + 1)


def begin_command(repo, owner, command, verify, folder, env):
    path = repo.parent / '.project-run.json'
    previous = read_receipt(path)
    # 记录只覆盖上次实际核实的改动。干净记录不能认领随后出现的任何文件。
    if previous and (previous['pending'] or previous['state']['changes']):
        label = '命令中断，结果未核实' if previous['pending'] else '有未交付改动'
        reason = f"上次工单 {previous['owner']['issue']} {label}，工单归属、版本或现场不符。"
        resume = previous['owner'] == owner and previous['state']['changes']
        state = snapshot(repo, refuse_changes=None if resume else reason)
        require(previous['state'] == state, reason + RECOVERY)
    else:
        state = snapshot(repo, refuse_changes='存在来源不明的改动，未启动命令。')
    key = digest([owner['issue'], command])
    last = previous['commit'] if previous and previous['state'] == state else None
    require(last != key, '该命令已改变 HEAD，拒绝重复提交。' + RECOVERY)
    checkout = checkout_id(repo)
    history = previous.get('history') if previous and previous['version'] == 2 else None
    sending = previous and previous.get('sending')
    if history and history['head'] != state['head']:
        history = None
    if sending:
        require(command == PUSH and history and owner == history['owner'],
                '上次推送结果未核实，请原卡用相同请求核对远端，禁止补推。')
    destinations = targets(repo)
    log = folder / 'commits'
    push = command == PUSH
    if push:
        require(not os.getenv('GIT_CONFIG_PARAMETERS'), '推送前请移除额外的 Git 配置覆盖。')
        require(not state['changes'], '推送前请先核对未提交改动。')
        tip = push_plan(repo, owner, history, sending, verify)
        if tip is None:
            verified = dict(previous, pending=False, sending=False, history=dict(history, floor=state['head']))
            verify()
            save_receipt(path, previous, verified)
            print('已核实目标 main，未重复推送。')
            return None
        command_hooks(repo, folder, env, (history, tip))
        command[:] = ['git', 'push', '--no-follow-tags', '--recurse-submodules=no',
                      'origin', state['head'] + ':' + MAIN]
    else:
        # 普通脚本、别名、嵌套 Git 和 --no-verify 均不能经继承的 Git 传输发送对象。
        env['GIT_ALLOW_PROTOCOL'] = ''
        command_hooks(repo, folder, env)
    pending = dict(version=2, owner=owner, state=state, pending=True, commit=last,
                   history=history, sending=push, destinations=destinations)
    verify()
    save_receipt(path, previous, pending)

    def finish():
        require(checkout == checkout_id(repo), '副本已切换。' + RECOVERY)
        environment(repo, BINDING['origin'])
        after = snapshot(repo)
        commit = last if after == state else None
        # 子进程只能在本卡已核实的范围内把本地交付下限推进到放行时的 HEAD。
        latest = read_receipt(path)
        confirmed = history
        if latest != pending:
            require(not push and history and history['owner'] == owner and
                    latest == dict(pending, history=dict(history, local_floor=state['head'])),
                    '交接记录已变化。' + RECOVERY)
            confirmed = latest['history']
        if push:
            require(after == state and remote_head(repo, history, verify) == state['head'],
                    '推送结果未确认，请原卡核对目标，禁止补推。')
            confirmed = dict(history, floor=state['head'])
        elif after['head'] != state['head']:
            commit = key
            confirmed = commit_range(repo, log, state['head'], after['head'], confirmed, owner, destinations)
        verify()
        save_receipt(path, latest, dict(pending, pending=False, state=after, commit=commit,
                                        history=confirmed, sending=False))

    return finish


# 父进程登记独立进程组后才放行。父进程意外退出时，未放行的子进程读到 EOF。
START = """
import os, sys
fd = int(sys.argv[1])
if os.read(fd, 1) != b'1':
    sys.exit(1)
os.close(fd)
os.execvp(sys.argv[2], sys.argv[2:])
"""


def supervise(marker, command, env, task, issue, check, owner, check_at):
    def verify_local():
        check()
        require(current_task() == task, '任务已失效')

    def verify_due():
        nonlocal check_at
        verify_local()
        if time.monotonic() >= check_at:
            # 归属查询本身也可能卡住。不能把早已读到的指派当作刚刚核实的结果。
            check_at = time.monotonic() + RECHECK_INTERVAL

            def verify_deadline():
                verify_local()
                require(time.monotonic() < check_at, '平台归属复核超时。' + RECOVERY)

            require(context(BINDING, issue, Path.cwd(), verify_deadline)[2:] == (task, owner),
                    '运行归属已变化')
            verify_deadline()

    # 仅允许固定的诊断参数，不把任意脚本、别名或追加参数当成只读。
    diagnostic = (command == ['git', 'rev-parse', 'HEAD'] or
                  (command[:2] == ['git', 'status'] and command[2:] in ([], ['-s'], ['--short'], ['--porcelain'])))
    with ExitStack() as stack:
        if diagnostic:
            command = [*GIT, *command[1:]]
        else:
            folder = stack.enter_context(TemporaryDirectory(dir=env['FEIPI_TMP_ROOT']))
            finish = begin_command(Path.cwd(), owner, command, verify_due, Path(folder), env)
            if finish is None:
                return 0
        read_fd, write_fd = os.pipe()
        reader = stack.enter_context(os.fdopen(read_fd, 'rb'))
        writer = stack.enter_context(os.fdopen(write_fd, 'wb', buffering=0))
        child = subprocess.Popen([sys.executable, '-I', '-c', START, str(read_fd), *command],
                                 start_new_session=True, pass_fds=(read_fd,), env=env)
        try:
            reader.close()
            with marker.open('x') as record:
                record.write(str(child.pid))
            # 快照、落盘和启动子进程都消耗复核周期。超期先查原卡，再放行。
            verify_due()
            writer.write(b'1')
            writer.close()
            while True:
                try:
                    code = child.wait(timeout=max(0, min(POLL_INTERVAL, check_at - time.monotonic())))
                    break
                except subprocess.TimeoutExpired:
                    verify_due()
        except BaseException:
            # 只终止本次仍由我们持有的子进程组。绝不按磁盘旧记录发信号。
            if child.returncode is None:
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait()
            raise
        require(not group_alive(child.pid), '命令已退出但仍有残留进程，暂停后续写入')
        verify_local()
        marker.unlink()
        if not diagnostic:
            finish()
            verify_local()
        return code if code >= 0 else 128 - code


def interrupted(signum, frame):
    raise SystemExit(128 + signum)


def main():
    os.umask(0o077)
    require(BINDING and len(sys.argv) >= 2, '用法：python3 -I ../project-run 工单号 [命令 参数…]')
    repo = Path.cwd()
    script = Path(__file__).absolute()
    require(script.resolve() == repo.parent / 'project-run' and not script.is_symlink()
            and script.stat().st_uid == os.getuid() and not script.stat().st_mode & 0o077,
            '请在已配置的项目根目录执行')
    if BINDING.get('launch') and repo.name == 'run':
        # 原生任务从 run 启动。保持同一入口，所有检查和子命令都在固定 Git 根内执行。
        repo = repo.with_name('repo')
        require(repo.resolve(strict=True) == repo, '项目副本不能经过链接')
        os.chdir(repo)
        os.environ['PWD'] = str(repo)
    if len(sys.argv) == 2:
        project, values, _, _ = context(BINDING, sys.argv[1], repo)
        print(project['title'], values['FEIPI_PROJECT_KEY'], 'main · 当前工单和目录已核对')
        print(project['description'])
        return
    task = current_task()
    with write_domain(repo, isolated=bool(BINDING.get('launch'))) as check:
        if BINDING.get('launch'):
            require(repo.samefile('.'), '执行目录已切换')
        check_at = time.monotonic() + RECHECK_INTERVAL
        _, values, verified, owner = context(BINDING, sys.argv[1], repo)
        require(task == verified, '任务已切换')
        check()
        return supervise(check_previous(repo), sys.argv[2:], child_environment(values, task),
                         task, sys.argv[1], check, owner, check_at)


def child_environment(values, task):
    clean = {k: v for k, v in os.environ.items() if not k.startswith('FEIPI_')}
    require(current_task() == task, '任务已切换')
    # 任意项目子进程只继承本轮执行编号。移除可能残留在复用进程中的明文凭据。
    if clean.get('MULTICA_TASK_ENV_FILE'):
        clean.pop('MULTICA_TOKEN', None)
    clean['MULTICA_TASK_ID'] = task
    return {**clean, **values}


if __name__ == '__main__':
    try:
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(sig, interrupted)
        sys.exit(main())
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        message = str(error) if type(error) is ValueError else '请核查本机目录、CLI 和本轮任务'
        sys.exit('项目命令未完成，请核实已发生的写入。' + message)
