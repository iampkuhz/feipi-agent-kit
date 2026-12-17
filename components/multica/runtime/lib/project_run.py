"""Workbench 复制到项目私有目录。仅对通过核对的当前工单子进程设置环境。"""
from contextlib import ExitStack, contextmanager, suppress
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time


BINDING = None  # 本机安装时写入无凭据的项目标识和来源摘要
RECHECK_INTERVAL = 15
POLL_INTERVAL = 0.25


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def output(*argv, watch=None, env=None):
    # 远端复查和 Git 查询可能很慢。分段排空管道，期间持续核对本地任务与目录。
    deadline = time.monotonic() + 30
    with subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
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
    cli = os.environ.get('MULTICA_CLI_PATH', '')
    require(os.path.isabs(cli) and os.path.isfile(cli) and os.access(cli, os.X_OK),
            '缺少任务注入的 Multica CLI，禁止回退到 PATH')
    try:
        env = None
        if os.environ.get('MULTICA_TASK_ENV_FILE'):
            env = os.environ.copy()
            env.pop('MULTICA_TOKEN', None)
        return json.loads(output(cli, *args, '--output', 'json', watch=watch, env=env))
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
    require(len(resources) == 1 and resource_repo(resources[0], ws, pid, binding['daemon']) == repo,
            '执行目录与项目资源不符')
    return project, environment(repo, binding['origin'], watch), task


def resource_repo(resource, workspace, pid, daemon):
    ref = resource['resource_ref']
    require(resource['workspace_id'] == workspace and resource['project_id'] == pid
            and resource['resource_type'] == 'local_directory' and ref['execution_mode'] == 'in_place'
            and daemon and ref['daemon_id'] == daemon, '请核对本机项目资源和执行方式')
    return Path(ref['local_path'])


@contextmanager
def write_domain(repo):
    # 锁住目录对象，入口脚本原子替换或路径别名不会产生第二把锁。
    paths = [repo.parent, repo, *(repo.parent / name for name in ('data', 'cache', 'tmp'))]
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


# 父进程登记独立进程组后才放行。父进程意外退出时，未放行的子进程读到 EOF。
START = """
import os, sys
fd = int(sys.argv[1])
if os.read(fd, 1) != b'1':
    sys.exit(1)
os.close(fd)
os.execvp(sys.argv[2], sys.argv[2:])
"""


def supervise(marker, command, env, task, issue, check):
    def verify_local():
        check()
        require(current_task() == task, '任务已失效')

    with ExitStack() as stack:
        read_fd, write_fd = os.pipe()
        reader = stack.enter_context(os.fdopen(read_fd, 'rb'))
        writer = stack.enter_context(os.fdopen(write_fd, 'wb', buffering=0))
        child = subprocess.Popen([sys.executable, '-I', '-c', START, str(read_fd), *command],
                                 start_new_session=True, pass_fds=(read_fd,), env=env)
        try:
            reader.close()
            with marker.open('x') as record:
                record.write(str(child.pid))
            require(current_task() == task, '任务已切换')
            check()
            writer.write(b'1')
            writer.close()
            check_at = time.monotonic() + RECHECK_INTERVAL
            while True:
                try:
                    code = child.wait(timeout=POLL_INTERVAL)
                    break
                except subprocess.TimeoutExpired:
                    verify_local()
                    if time.monotonic() >= check_at:
                        require(context(BINDING, issue, Path.cwd(), verify_local)[2] == task, '运行归属已变化')
                        check_at = time.monotonic() + RECHECK_INTERVAL
        except BaseException:
            # 只终止本次仍由我们持有的子进程组。绝不按磁盘旧记录发信号。
            if child.returncode is None:
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait()
            raise
        require(not group_alive(child.pid), '命令已退出但仍有残留进程，暂停后续写入')
        check()
        marker.unlink()
        require(current_task() == task, '任务已失效')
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
    if len(sys.argv) == 2:
        project, values, _ = context(BINDING, sys.argv[1], repo)
        print(project['title'], values['FEIPI_PROJECT_KEY'], 'main · 当前工单和目录已核对')
        print(project['description'])
        return
    task = current_task()
    with write_domain(repo) as check:
        _, values, verified = context(BINDING, sys.argv[1], repo)
        require(task == verified, '任务已切换')
        check()
        return supervise(check_previous(repo), sys.argv[2:], child_environment(values, task),
                         task, sys.argv[1], check)


def child_environment(values, task):
    clean = {k: v for k, v in os.environ.items() if not k.startswith('FEIPI_')}
    require(current_task() == task, '任务已切换')
    if clean.get('MULTICA_TASK_ENV_FILE'):
        for name in ('MULTICA_TOKEN', 'MULTICA_TASK_CONFIG_ROOT', 'MULTICA_TASK_SLOT',
                     'MULTICA_AUTOPILOT_RUN_ID', 'MULTICA_AUTOPILOT_ID'):
            clean.pop(name, None)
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
