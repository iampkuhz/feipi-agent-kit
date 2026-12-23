#!/usr/bin/env python3
"""将本机三份环境配置的稳定版本一起记录在仅供本机访问的裸 Git 仓库。"""
import fcntl
import os
from pathlib import Path
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile

LABEL = 'com.feipi.env-history'
ENV_FILES = ('.env', '.env.shared', '.env.interactive')
STATE = Path('.local/state/feipi-workbench')


def fingerprint(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def read_env(source):
    try:
        with os.fdopen(os.open(source, os.O_RDONLY | os.O_NONBLOCK), 'rb') as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                return None
            data = stream.read()
            after = os.fstat(stream.fileno())
        if fingerprint(before) == fingerprint(after) == fingerprint(source.stat()):
            return data
    except FileNotFoundError:
        pass
    return None  # 文件不存在或仍在写入，等待下次调度。


def snapshot(home):
    sources = [home/name for name in ENV_FILES]
    repo = home/STATE/'env-history.git'
    if not repo.exists() and not any(path.is_file() for path in sources):
        return
    if repo.resolve() != repo:
        raise ValueError('环境历史路径经过符号链接，未写入。')
    repo.mkdir(parents=True, mode=0o700, exist_ok=True)
    info = repo.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('环境历史仓库必须由当前用户独占。')
    with os.fdopen(os.open(repo/'snapshot.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'rb') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        # 文件仍在写入时推迟整次提交，避免把半次保存或读失败当作删除。
        def versions():
            return {p: fingerprint(p.stat()) if p.exists() else None for p in sources}

        before = versions()
        files = {p.name: read_env(p) for p in sources if before[p] is not None and p.is_file()}
        if any(data is None for data in files.values()) or before != versions():
            return
        if len(files) != sum(value is not None for value in before.values()):
            return
        binary = shutil.which('git', path='/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin')
        if not binary:
            raise ValueError('缺少 Git，无法记录环境历史。')
        env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
        env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        command = [binary, '--git-dir='+str(repo), '-c', 'core.hooksPath='+os.devnull,
                   '-c', 'protocol.allow=never', '-c', 'commit.gpgSign=false',
                   '-c', 'user.name=Local Env History', '-c', 'user.email=env-history@localhost']

        def git(*args, data=None, allowed=(0,)):
            result = subprocess.run([*command, *args], input=data, env=env, capture_output=True, timeout=30)
            if result.returncode not in allowed:
                raise ValueError('环境历史 Git 操作失败：'+args[0])
            return os.fsdecode(result.stdout.strip())

        if not (repo/'HEAD').exists():
            git('init', '--bare', '--template=', '--initial-branch=main')
            git('config', '--local', 'protocol.allow', 'never')
        previous = git('rev-parse', '--verify', '--quiet', 'refs/heads/main', allowed=(0, 1))
        if not previous and not files:
            return
        entries = []
        for name, data in files.items():
            blob = git('hash-object', '-w', '--stdin', data=data)
            entries.append(f'100644 blob {blob}\t{name}\n')
        tree = git('mktree', data=''.join(entries).encode('ascii'))
        if previous and tree == git('rev-parse', f'{previous}^{{tree}}'):
            return
        parents = ('-p', previous) if previous else ()
        commit = git('commit-tree', tree, *parents, '-m', '记录本机环境配置')
        git('update-ref', 'refs/heads/main', commit, previous or '0'*len(commit))


def ensure_env_link(home, name='.env', *, check=False):
    source = home/name
    directory = home/STATE/'env-history'
    target = directory/name
    linked = source.is_symlink()
    if linked and source.resolve() != target:
        if not source.is_file():
            raise ValueError(f'现有 ~/{name} 链接未指向普通文件，请检查链接目标。')
        return  # 保留用户已经设好的 vault 链接。
    if directory.resolve() != directory or target.is_symlink():
        raise ValueError('受管环境文件路径经过符号链接，未写入。')
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    info = directory.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('受管环境文件目录必须由当前用户独占。')

    if target.exists():
        if not target.is_file() or target.stat().st_uid != os.getuid():
            raise ValueError('受管环境目标不是当前用户的普通文件，未覆盖。')
        if linked:
            if not check:
                target.chmod(0o600)
            return

    original = source.lstat() if source.exists() else None
    if original and not stat.S_ISREG(original.st_mode):
        raise ValueError(f'现有 ~/{name} 不是普通文件，未替换。')
    data = read_env(source) if original else b''
    if data is None:
        raise ValueError(f'~/{name} 读取期间发生变化，请稍后重试。')
    if target.exists():
        if original and read_env(target) != data:
            raise ValueError(f'~/{name} 与受管环境文件内容不同，两份文件均已保留。')
    if check:
        return
    if target.exists():
        target.chmod(0o600)
    else:
        with tempfile.TemporaryDirectory(prefix='.feipi-env-', dir=directory) as scratch:
            pending = Path(scratch)/'.env'
            pending.write_bytes(data)
            pending.chmod(0o600)
            os.link(pending, target)
    relative = target.relative_to(home)
    if linked:
        return  # 补齐受管链接缺失的目标。
    if not original:
        source.symlink_to(relative)
        return
    with tempfile.TemporaryDirectory(prefix='.feipi-env-', dir=home) as scratch:
        link = Path(scratch)/'.env'
        link.symlink_to(relative)
        if fingerprint(source.lstat()) != fingerprint(original):
            raise ValueError(f'~/{name} 在切换链接前发生变化，请检查原文件。')
        os.replace(link, source)


def install(home, program):
    # 三个入口一起预检，避免最后一个文件冲突时已切换前两个。
    for name in ENV_FILES:
        ensure_env_link(home, name, check=True)
    snapshot(home)
    # 失败时还原新接管的入口。保留已有外部 vault 和迁移过程中并发编辑的内容。
    with tempfile.TemporaryDirectory(prefix='.feipi-env-', dir=home) as scratch:
        pending = []
        try:
            for name in ENV_FILES:
                source, target = home/name, home/STATE/'env-history'/name
                if not source.is_symlink():
                    saved = Path(scratch)/name
                    if source.exists():
                        os.link(source, saved)
                    pending.append((source, target, saved, target.exists()))
                ensure_env_link(home, name)
            snapshot(home)
            install_agent(home, program)
        except BaseException:
            for source, target, saved, existed in reversed(pending):
                if source.is_symlink() and source.resolve() == target:
                    if saved.exists():
                        if read_env(target) != read_env(saved):
                            continue
                        os.replace(saved, source)
                    else:
                        source.unlink()
                    if not existed and target.is_file() and read_env(target) == (read_env(source) if source.exists() else b''):
                        target.unlink()
            raise


def install_agent(home, program):
    plist = home/'Library/LaunchAgents'/(LABEL+'.plist')
    plist.parent.mkdir(parents=True, exist_ok=True)
    python = next((str(path) for path in (Path('/opt/homebrew/bin/python3'), Path('/usr/local/bin/python3'))
                   if path.is_file()), sys.executable)
    watched = [str(path) for name in ENV_FILES for path in (home/name, (home/name).resolve())]
    definition = plistlib.dumps({
        'Label': LABEL,
        'ProgramArguments': [python, str(program)],
        'RunAtLoad': True,
        'WatchPaths': list(dict.fromkeys(watched)),
        'StartInterval': 60,
        'ProcessType': 'Background',
        'Umask': 0o077,
    })
    if plist.is_symlink():
        raise ValueError('环境历史的自启文件是符号链接，未替换。')
    previous = plist.read_bytes() if plist.is_file() else None
    changed = previous != definition

    def publish(data):
        with tempfile.TemporaryDirectory(prefix='.env-history-', dir=plist.parent) as directory:
            temporary = Path(directory)/plist.name
            temporary.write_bytes(data)
            os.replace(temporary, plist)

    def launch(*args, check=True):
        return subprocess.run(['/bin/launchctl', *map(str, args)], check=check, capture_output=True, timeout=30)

    if changed:
        publish(definition)
    domain = 'gui/'+str(os.getuid())
    if launch('print', domain, check=False).returncode:
        print('.env 本地历史已安装，将在下次图形登录时启用。')
        return
    job = domain+'/'+LABEL
    loaded = launch('print', job, check=False).returncode == 0
    try:
        if loaded and changed:
            launch('bootout', job)
        if changed or not loaded:
            launch('bootstrap', domain, plist)
    except BaseException:
        if changed and previous is not None:
            publish(previous)
            if loaded and launch('print', job, check=False).returncode:
                launch('bootstrap', domain, plist)
        elif changed:
            plist.unlink()
        raise
    print('.env 本地历史已启用。')


def main():
    os.umask(0o077)
    home = Path.home().resolve()
    if sys.argv[1:] == ['install'] and sys.platform == 'darwin':
        install(home, Path(__file__).resolve())
    elif len(sys.argv) == 1:
        snapshot(home)
    else:
        raise ValueError('环境历史自启由 macOS 工作台安装。')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
