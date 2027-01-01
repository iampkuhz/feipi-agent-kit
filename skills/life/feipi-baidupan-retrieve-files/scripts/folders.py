"""个人目录的盘点、单步预览与核验。只通过本机两个 CLI 调用，不读取登录文件。"""

from collections import Counter
from datetime import date
import json
from pathlib import PurePosixPath
import re
import subprocess
import tempfile
import unicodedata

from drive import Failure, fingerprint


def register(commands):
    folder = commands.add_parser('folder', help='盘点和整理个人网盘目录')
    actions = folder.add_subparsers(dest='operation', required=True)
    login = actions.add_parser('login', allow_abbrev=False)
    login.add_argument('--confirmed', action='store_true', help='已同意在专用浏览器中扫码')
    for name in ('list', 'scan', 'mkdir', 'move', 'rename'):
        sub = actions.add_parser(name, allow_abbrev=False)
        sub.add_argument('path', help='网盘绝对路径')
        if name == 'scan':
            sub.add_argument('--items', action='store_true', help='附上相对文件名和大小')
        if name == 'move':
            sub.add_argument('parent', help='已有的目标目录')
        if name == 'rename':
            sub.add_argument('name', help='同级新名称')
        if name in ('mkdir', 'move', 'rename'):
            sub.add_argument('--apply', metavar='预览号', help='省略时只读预览')


def run(*command, timeout=60):
    try:
        # bdp 输出后立即退出，管道中的大清单可能只写出 64 KiB。普通文件使 Node 同步写完。
        with tempfile.TemporaryFile() as output:
            result = subprocess.run(command, stdout=output, stderr=subprocess.DEVNULL,
                                    stdin=subprocess.DEVNULL, timeout=timeout)
            if not result.returncode:
                output.seek(0)
                return output.read().decode()
    except FileNotFoundError:
        raise Failure(f'目录功能需要安装 {command[0]}，请核对 PATH') from None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    raise Failure(f'{command[0]} {command[1]} 未成功，请检查登录与网络')


def bdp(*args):
    # 隔离第三方输出，尤其不能把登录错误原文、会话或本机路径传回对话。
    try:
        data = json.loads(run('bdp', *args, '--json', timeout=300))
    except ValueError:
        raise Failure('bdp 返回格式异常') from None
    if (not isinstance(data, dict) or data.get('ok') is not True or data.get('error')
            or data.get('errno') or data.get('warning')):
        raise Failure(f'bdp {args[0]} 未成功，请核对登录和目录权限')
    return data


def session():
    status = bdp('whoami')
    if status.get('profile') != 'default(全局)':
        raise Failure('当前仅支持 bdp 默认账号，请先核对引擎和扫码账号')
    if status.get('loggedIn') and status.get('webTransport') == 'browser':
        match = re.match(r'^当前帐号 uid: ([1-9]\d*),', run('BaiduPCS-Go', 'who'))
        if match:
            return fingerprint(match[1])
    return None


def folder_id(path):
    # 引擎在远端拒绝时也可能返回退出码 0，只有明确的不存在才视为空位。
    text = run('BaiduPCS-Go', 'meta', path)
    if re.search(r'代码: 31066, 消息: [^\n]*不存在', text) and 'fs_id' not in text:
        return None
    ident = re.search(r'(?m)^[ \t]*fs_id[ \t]+([1-9]\d*)[ \t]*$', text)
    if ident and re.search(r'(?m)^[ \t]*目录路径[ \t]+' + re.escape(path) + r'[ \t]*$', text):
        return ident[1]
    raise Failure('无法核实目录，可能是同名文件、登录失效或权限不足')


def require_folder(path):
    ident = folder_id(path)
    if not ident:
        raise Failure('指定的目录不存在')
    return ident


def literal(path):
    if (not path.startswith('/') or path.startswith('//') or str(PurePosixPath(path)) != path
            or any(part in ('.', '..') or part != part.strip() for part in path.split('/'))
            or any(c in '*?[]\\' or unicodedata.category(c).startswith('C') for c in path)):
        raise Failure('需要无通配符、控制字符或相对分量的精确绝对路径')
    return path


def usage(path, depth):
    value = bdp('du', path, '--depth', str(depth), '--top', '50000', '--concurrency', '1')
    if (value.get('path') != path or value.get('failed') != 0 or value.get('allFailed')
            or value.get('truncated') or value.get('scanStatus') != 'complete'
            or any(type(value.get(k)) is not int or value[k] < 0 for k in ('files', 'dirs', 'size'))):
        raise Failure('目录读取失败或截断，不能当成完整目录')
    names = sorted(row['name'] for row in value['children'])
    if len(names) != len(set(names)) or any(not n or '/' in n for n in names):
        raise Failure('子目录名称异常或重复')
    return dict(folders=names, files=value['files'], dirs=value['dirs'], bytes=value['size'],
                partial=value.get('partial') is not False or bool(value.get('depthCapped')))


def media_dates(items):
    dates = []
    media = 0
    for name, _ in items:
        file = PurePosixPath(name)
        if file.suffix.lower() not in ('.jpg', '.jpeg', '.png', '.heic', '.heif', '.webp',
                                       '.gif', '.tif', '.tiff', '.dng', '.mov', '.mp4', '.m4v', '.avi', '.3gp'):
            continue
        media += 1
        m = re.search(r'(?<!\d)((?:19|20)\d\d)[_.-]?(\d\d)[_.-]?(\d\d)'
                      r'(?:(?:[01]\d|2[0-3])[0-5]\d[0-5]\d)?(?!\d)', file.stem)
        if m:
            try:
                dates.append(date(*map(int, m.groups())).isoformat())
            except ValueError:
                pass
    return dict(media=media, dated=len(dates), first=min(dates, default=None), last=max(dates, default=None),
                by_year=dict(sorted(Counter(value[:4] for value in dates).items())))


def scan(path):
    if path == '/':
        raise Failure('请先列主目录，再逐个扫描指定子目录')
    stats = usage(path, 8)
    # 此版本的 ls 可能返回 -6。只用 organize 的预览读取源清单，绝不执行自动归类。
    data = bdp('organize', path, '--by', 'type', '--concurrency', '1', '--depth', '8', '--top', '50000')
    if (data.get('root') != path or data.get('applied') is not None or data.get('scanPartial') is not False
            or data.get('scanFailed') != 0 or data.get('planTruncated') is not False or data.get('skipped')
            or stats['partial'] or len(data['plan']) != data['scannedFiles'] or stats['files'] != len(data['plan'])):
        raise Failure('清单不全或数量不符，请缩小目录后重新盘点')
    items = {}
    for row in data['plan']:
        full, size = row['from'], row['size']
        rel = full.removeprefix(path + '/')
        if (rel == full or not rel or rel in items or rel.startswith('/') or '..' in rel.split('/')
                or type(size) is not int or size < 0):
            raise Failure('清单含有异常路径、大小或重复项')
        items[rel] = size
    rows = sorted(items.items())
    if sum(items.values()) != stats['bytes']:
        raise Failure('两次读取的目录大小不一致，需重新盘点')
    stats.update(filename_dates=media_dates(rows),
                 extensions=dict(Counter(PurePosixPath(k).suffix.lower() or '无扩展名' for k in items)))
    return stats, rows


def change(args, owner, path):
    op = args.operation
    if path == '/':
        raise Failure('不能更改根目录')
    source = PurePosixPath(path)
    if op == 'move':
        parent = literal(args.parent)
        target = str(PurePosixPath(parent) / source.name)
    else:
        parent = str(source.parent)
        if op == 'rename' and (not args.name or '/' in args.name):
            raise Failure('改名只接受单个名称')
        target = path if op == 'mkdir' else literal(str(source.parent / args.name))
    if op != 'mkdir' and (target == path or target.startswith(path + '/')):
        raise Failure('不能移到自身或子目录')
    parent_id = require_folder(parent)
    if folder_id(target) is not None:
        raise Failure('目标已存在，禁止覆盖或合并')
    plan = dict(operation=op, target=target)
    ident, rows = None, []
    if op != 'mkdir':
        ident = require_folder(path)
        stats, rows = scan(path)
        plan.update(source=path, inventory=stats)
    ticket = fingerprint(owner, parent_id, ident, plan, rows)
    if session() != owner:
        raise Failure('账号已变更')
    if args.apply is None:
        return dict(status='preview', preview=ticket, **plan)
    if (ticket != args.apply or require_folder(parent) != parent_id
            or (ident and require_folder(path) != ident) or folder_id(target) is not None):
        raise Failure('预览失效或路径已变化，请重新预览')
    try:
        if op == 'mkdir':
            result = bdp('mkdir', target)
            if result.get('created') is not True or result.get('path') != target:
                raise Failure('创建未确认')
        else:
            result = bdp('mv', path, parent if op == 'move' else target)
            if result.get('op') != op or folder_id(path) is not None:
                raise Failure('原目录状态异常')
        new_id = require_folder(target)
        if ident:
            if ident != new_id or scan(target) != (stats, rows):
                raise Failure('目录标识或清单已变更')
        elif usage(target, 1) != dict(folders=[], files=0, dirs=0, bytes=0, partial=False):
            raise Failure('新目录非空')
        if session() != owner or require_folder(parent) != parent_id:
            raise Failure('账号或目标父目录已变更')
    except (Failure, ValueError, TypeError, AttributeError, KeyError):
        raise Failure(f'{op} 已尝试，结果待核对。请只读复查原位置和目标，禁止直接重发') from None
    return dict(status='verified', **plan)


def dispatch(args):
    if args.operation == 'login':
        if args.confirmed:
            result = bdp('login')
            if not result.get('success') or result.get('engine', {}).get('ok') is not True:
                raise Failure('未确认引擎登录，不能仅凭扫码成功执行整理')
        return dict(status='session_present' if session() else 'confirmation_required')
    path = literal(args.path)
    owner = session()
    if not owner:
        raise Failure('目录整理需单独扫码，请先检查 folder login')
    if args.operation == 'list':
        require_folder(path)
        stats = usage(path, 1)
        return dict(path=path, folders=stats['folders'], deeper_omitted=stats['partial'])
    if args.operation == 'scan':
        ident = require_folder(path)
        stats, rows = scan(path)
        if require_folder(path) != ident or session() != owner:
            raise Failure('账号或目录已变更')
        if args.items:
            stats['items'] = [dict(path=p, bytes=b) for p, b in rows]
        return dict(path=path, **stats)
    return change(args, owner, path)
