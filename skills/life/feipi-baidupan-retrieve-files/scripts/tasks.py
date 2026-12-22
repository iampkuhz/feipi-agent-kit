"""每次只操作已选中的一个分享文件，用持久回执限制重试和清理范围。"""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

from drive import Failure, Missing, account, call, catalog, item


def save(path, state):
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as stream:
        json.dump(state, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)


def listing(*args):
    rows = call('ls', *args)
    if not isinstance(rows, list):
        raise Failure('未取得网盘目录清单')
    return rows


def absent(path):
    try:
        listing(path)
    except Missing:
        return True
    return False


def parent_id(dest):
    for start in range(0, 50000, 1000):
        rows = listing('--start', str(start), '--limit', '1000')
        for row in rows:
            if row['path'].rstrip('/') == dest:
                entry = item(row)
                if not entry['folder']:
                    raise Failure('网盘目标不是文件夹')
                return entry['id']
        if len(rows) < 1000:
            return None
    raise Failure('应用目录过大，无法确认目标归属')


def submit(path, index, token, owner, link, directory):
    report = catalog(link=link, directory=directory)
    matches = [e for e in report['items'] if e.get('selection') == token]
    if report['warnings'] or len(matches) != 1:
        raise Failure('清单不完整或所选文件已变化，请重新浏览')
    dest = '/apps/bdpan/feipi-' + secrets.token_hex(12)
    if parent_id(dest) or not absent(dest):
        raise Failure('无法确认新建目录未被占用')
    entry = matches[0]
    state = dict(owner=owner, source=entry, dest=dest, phase='pending')
    # 写入可能成功而响应丢失。先占用任务号，后续只能查回该目录。
    save(path, state)
    save(index, path.stem)
    data = call('transfer', 'select', link, '--fsid', entry['id'], '--dir', dest)
    if (data.get('status') != 'submitted' or data.get('selected_count') != 1
            or data.get('target_dir', '').rstrip('/') != dest):
        raise Failure('提交结果不明，请按原任务号查回')
    state['task_id'] = data.get('task_id')
    save(path, state)
    return state


def inspect_cloud(state):
    dest, source = state['dest'], state['source']
    folder = parent_id(dest)
    if not folder:
        if state['phase'] == 'pending':
            return False
        raise Failure('转存目录已消失')
    if folder != state.get('folder', folder):
        raise Failure('转存目录已被替换')
    state['folder'] = folder
    rows = listing(dest, '--limit', '10')
    if len(rows) == 1 and rows[0]['path'].rstrip('/') == dest and item(rows[0])['id'] == folder:
        rows = []
    if not rows and state['phase'] in ('pending', 'removing'):
        return False
    if len(rows) != 1:
        raise Failure('转存目录中有额外文件或缺少目标，停止操作')
    entry = item(rows[0])
    if (entry['folder'] or entry['path'] != dest + '/' + source['name']
            or entry['size'] != source['size']):
        raise Failure('云端副本与选定文件不符')
    record = dict(entry, md5=rows[0].get('md5') or '', mtime=rows[0].get('server_mtime'))
    if record != state.get('cloud', record):
        raise Failure('云端副本已变化，停止操作')
    state.update(phase='ready', cloud=record)
    return True


def checksums(file):
    sha = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    with file.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            sha.update(block)
            md5.update(block)
    return sha.hexdigest(), md5.hexdigest()


def download(path, state, directory):
    cloud = state['cloud']
    target = Path(directory).expanduser().resolve(strict=True)
    file = target / cloud['name']
    if not target.is_dir() or os.path.lexists(file) or state.get('local'):
        raise Failure('本地目标不可用、已存在或本任务已有下载，保留原文件')
    with tempfile.TemporaryDirectory(dir=target, prefix='.bdpan-') as temp:
        call('download', cloud['path'], temp + '/')
        staged = Path(temp) / file.name
        if (list(Path(temp).iterdir()) != [staged] or staged.is_symlink() or not staged.is_file()
                or staged.stat().st_size != cloud['size']):
            raise Failure('下载文件名、类型、数量或大小不符')
        sha, md5 = checksums(staged)
        comparable = bool(re.fullmatch('[0-9a-fA-F]{32}', cloud['md5']))
        if comparable and md5 != cloud['md5'].lower():
            raise Failure('下载摘要与网盘不一致')
        staged.chmod(0o600)
        stat = staged.stat()
        local = dict(path=str(file), device=stat.st_dev, inode=stat.st_ino,
                     sha256=sha, md5_verified=comparable)
        # 同一文件系统内发布，目标在校验期间被创建也不会被覆盖。
        os.link(staged, file)
        state['local'] = local
        save(path, state)


def check_local(state):
    record = state['local']
    file = Path(record['path'])
    if file.parent.resolve() != file.parent:
        raise Failure('本地副本目录已变化，停止清理')
    try:
        stat = file.lstat()
    except FileNotFoundError:
        return None
    if (file.is_symlink() or not file.is_file()
            or (stat.st_dev, stat.st_ino) != (record['device'], record['inode'])
            or checksums(file)[0] != record['sha256']):
        raise Failure('本地副本已改变，保留文件')
    current = file.lstat()
    if (current.st_dev, current.st_ino, current.st_ctime_ns) != (stat.st_dev, stat.st_ino, stat.st_ctime_ns):
        raise Failure('校验期间本地文件已变化，停止清理')
    return file


def remove_local(path, state):
    file = check_local(state)
    if file is not None:
        file.unlink()
    if os.path.lexists(state['local']['path']):
        raise Failure('无法确认本地副本已经清理')
    del state['local']
    save(path, state)


def check_removal_retry(state):
    # 重试可能新增本地清理请求。先确认云端仍是原副本、原空目录或已清空。
    dest, remote = state['dest'], state['cloud']['path']
    exists = not absent(remote)
    if parent_id(dest) is None:
        if exists or not absent(dest):
            raise Failure('无法确认转存目录状态，停止清理')
    elif inspect_cloud(state) != exists:
        raise Failure('云端列表与文件状态不一致，停止清理')


def remove_cloud(path, state):
    dest, remote = state['dest'], state['cloud']['path']
    if state['phase'] == 'ready':
        state['phase'] = 'removing'
        save(path, state)
        call('rm', remote, '--force')
    if not absent(remote):
        raise Failure('未确认云端文件已删除')
    if parent_id(dest) is not None:
        if inspect_cloud(state):
            raise Failure('目录不为空，停止清理')
        call('rm', dest, '--force')
    if not absent(dest) or parent_id(dest) is not None or not absent(remote):
        raise Failure('未确认云端文件和目录已删除')
    state['phase'] = 'removed'
    save(path, state)


def task_path(root, token):
    if not re.fullmatch('[a-f0-9]{32}', token):
        raise Failure('无效任务号')
    return root / (token + '.json')


def task(action, token, *, link='', directory='', local=False, selection=False):
    root = Path(os.environ.get('XDG_STATE_HOME') or Path.home()/'.local/state') / 'feipi-baidupan'
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or root.stat().st_mode & 0o077 or root.stat().st_uid != os.getuid():
        raise Failure('需要仅当前用户可访问的任务目录')
    path = task_path(root, token)
    with (root / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        owner = account()
        state = None
        if action == 'transfer' or (action == 'status' and selection):
            # 选择号仅用于防止重复提交。下载和清理始终绑定不可复用的任务号。
            index = root / f'{owner}-{token}.ref'
            path = task_path(root, json.loads(index.read_text())) if index.exists() else None
        if path is not None:
            if not path.is_file():
                raise Failure('没有该任务的本机回执')
            state = json.loads(path.read_text())
            if state['owner'] != owner:
                raise Failure('登录账号与转存账号不一致')
        if action == 'transfer' and (state is None or state['phase'] == 'removed'):
            path = task_path(root, secrets.token_hex(16))
            if path.exists():
                raise Failure('任务号冲突，停止转存')
            state = submit(path, index, token, owner, link, directory)
        if state is None:
            raise Failure('没有该任务的本机回执')
        # 完整摘要校验可能耗时。把它放在云端查验之前，避免按过时的身份删文件。
        if action == 'cleanup' and local and state.get('local') and state['phase'] != 'removed':
            check_local(state)
        if state['phase'] in ('pending', 'ready'):
            inspect_cloud(state)
            save(path, state)
        if action == 'download':
            if state['phase'] != 'ready':
                raise Failure('云端副本尚未核实，请查询原任务')
            download(path, state, directory)
        if action == 'cleanup':
            if state['phase'] == 'pending':
                raise Failure('提交结果仍不明，不能清理')
            if state['phase'] == 'removing':
                check_removal_retry(state)
            if state['phase'] != 'removed':
                remove_cloud(path, state)
            if local and state.get('local'):
                remove_local(path, state)
        return dict(task=path.stem, phase=state['phase'], directory=state['dest'],
                    name=state['source']['name'], size=state['source']['size'], local=state.get('local'))
