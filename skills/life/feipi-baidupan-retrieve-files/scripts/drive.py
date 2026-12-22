"""百度 CLI 的返回值、身份和分页约定。"""

from collections import Counter
import hashlib
import json
from pathlib import PurePosixPath
import re
import subprocess
import unicodedata
from urllib.parse import urlsplit


class Failure(Exception):
    pass


class Missing(Failure):
    pass


def call(*args):
    # 与已验证的百度登录脚本保持一致。不转发会话原文或 CLI 诊断输出。
    try:
        result = subprocess.run(
            ['bdpan', *args, '--json', '--no-check-update', '--skill-name', 'baidu-drive',
             '--skill-version', 'v1.7.8', '--auth-flow', 'cli'],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=900 if args[0] == 'download' else 60)
        value = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise Failure(f'{args[0]} 调用失败或回执不明，请检查 bdpan 及网络') from None
    if isinstance(value, list) and not result.returncode:
        return value
    if not isinstance(value, dict):
        raise Failure('无法判断百度网盘返回的结果')
    data = value.get('data', value)
    if value.get('code') == 2 and isinstance(data, dict):
        if args[0] == 'login' and data.get('status') in ('confirmation_required', 'authorization_required'):
            return data
        raise Failure('需要完成百度授权或更新 bdpan')
    if result.returncode or value.get('code', 0) or value.get('errno', 0) or value.get('error'):
        error = str(value.get('error', ''))
        if args[0] == 'ls' and '错误码 -9）' in error:
            raise Missing('指定的网盘路径不存在')
        for hint in ('提取码', '失效', '过期', '授权', '权限', '不存在'):
            if hint in error:
                raise Failure(f'{args[0]} 失败，请检查{hint}相关提示及访问范围')
        raise Failure(f'{args[0]} 未成功，检查授权、链接有效期和访问权限')
    if isinstance(data, dict) and data.get('success') is False:
        raise Failure(f'{args[0]} 未成功')
    return data


def fingerprint(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:32]


def account():
    user = call('whoami')
    if not (user.get('authenticated') and user.get('has_valid_token') and user.get('username')):
        raise Failure('请先完成百度登录')
    return fingerprint(user['username'])


def login(confirmed):
    data = call('login', *(['--auth-confirmed'] if confirmed else []))
    status = data.get('status')
    if status == 'authenticated':
        account()
        return dict(status=status)
    if status == 'confirmation_required':
        return dict(status=status, notice=data['message'])
    if status == 'authorization_required':
        url = urlsplit(data['auth_url'])
        if url.scheme == 'https' and url.hostname and url.hostname.endswith('.baidu.com'):
            return dict(status=status, auth_url=data['auth_url'])
    raise Failure('未完成授权，请核对百度登录流程和 CLI 版本')


def share_url(text):
    if not re.fullmatch(r'https://pan\.baidu\.com/s/[A-Za-z0-9_-]+(?:\?pwd=[A-Za-z0-9]{4})?', text):
        raise Failure('需要百度网盘 /s/ 分享链接，提取码可放在 ?pwd= 后')
    return text


def normalize(text):
    return unicodedata.normalize('NFKC', text).casefold()


def item(row):
    path = row['path']
    name = row.get('name') or row.get('server_filename')
    folder = row.get('is_dir', row.get('isdir'))
    ident = str(row.get('fsid') or row.get('fs_id') or '')
    if (not re.fullmatch('[0-9]+', ident) or not isinstance(name, str) or not name
            or name in ('.', '..') or '/' in name or '\x00' in name or not path.startswith('/')
            or PurePosixPath(path).name != name or folder not in (True, False)
            or type(row['size']) != int or row['size'] < 0):
        raise Failure('文件标识、路径、类型或大小异常')
    return dict(id=ident, name=name, path=path, folder=bool(folder), size=row['size'])


def catalog(query='', directory='', link=''):
    """只遍历一个分享层级。搜索服务可能在翻页间改变顺序、重复条目或改变总数。"""
    directory = directory.rstrip('/')
    if link:
        args = ['transfer', 'list', link]
        if directory:
            args += ['--source-dir', directory]
        limit = 100
    else:
        if not query.strip() or query.startswith('-'):
            raise Failure('请提供有效的文件名或关键词')
        args, limit = ['search', query], 50
    seen, matches, kinds, warnings = {}, [], Counter(), set()
    total = None
    for page in range(1, 51):
        try:
            result = call(*args, '--page', str(page), '--page-size', str(limit))
        except Failure:
            if page == 1:
                raise
            warnings.add('后续分页读取失败')
            break
        if (result.get('page') != page or not isinstance(result.get('items'), list)
                or type(result.get('has_more')) != bool
                or (link and result['dir'].rstrip('/') != directory)):
            raise Failure('页码或目录与请求不符，不能确认清单')
        if total is not None and total != result.get('total'):
            warnings.add('搜索总数发生变化')
        total = result.get('total')
        before = len(seen)
        for row in result['items']:
            entry = item(row)
            key = entry['id']
            if key in seen:
                if entry != seen[key]:
                    raise Failure('同一标识对应不同文件信息，需重新核对')
                warnings.add('分页有重叠，已去重')
                continue
            seen[key] = entry.copy()
            if link and str(PurePosixPath(entry['path']).parent) != (directory or '/'):
                raise Failure('分享返回了其他目录的条目')
            if not link and directory and not normalize(entry['path']).startswith(normalize(directory) + '/'):
                continue
            ext = PurePosixPath(entry['name']).suffix.lower()
            kinds['目录' if entry['folder'] else ext or '无扩展名'] += 1
            if normalize(query) not in normalize(entry['name']):
                continue
            if link and not entry['folder']:
                entry['selection'] = fingerprint(urlsplit(link).path, entry)
            if not link:
                url = row.get('web_return_url') or row.get('return_url') or ''
                if url.startswith('https://pan.baidu.com/'):
                    entry['view'] = url
            matches.append(entry)
        if not result['has_more']:
            break
        if len(seen) == before:
            warnings.add('分页无进展')
            break
    else:
        warnings.add('已到 50 页上限')
    if total is not None and len(seen) != total:
        warnings.add('去重条数与服务端总数不同')
    return dict(directory=directory or '/', pages=page, scanned=len(seen), types=kinds,
                warnings=sorted(warnings), items=matches)
