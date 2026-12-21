#!/usr/bin/env python3
"""只读查询 Multica 原生引用，准备 Markdown 或核验完整读回。"""
import argparse
from collections import Counter
from functools import lru_cache
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from urllib.parse import urlsplit
from uuid import UUID

if __name__ == '__main__':
    # 隔离启动不搜索脚本所在目录。只从实际挂载的包加载相邻模块。
    scripts = Path(__file__).resolve().parent
    if not (scripts / 'project.py').is_file():
        sys.exit('引用检查失败：操作包缺少 scripts/project.py')
    sys.path.insert(0, str(scripts))

from project import ContextError, full_uuid, native_workspace


ISSUE_KEY = re.compile(r'[A-Z][A-Z0-9]*-[0-9]+')
ROSTERS = {
    'project': ('project', 'list'),
    'member': ('workspace', 'member', 'list'),
    'agent': ('agent', 'list'),
    'squad': ('squad', 'list'),
}
NOTIFY = {'member', 'agent', 'squad', 'all'}


def is_uuid(value):
    return isinstance(value, str) and re.fullmatch(
        r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', value
    ) and UUID(value).int != 0


def resolver(workspace, query):
    @lru_cache(None)
    def roster(kind):
        rows = query(*ROSTERS[kind])
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ContextError('引用对象清单无效。')
        return rows

    @lru_cache(None)
    def resolve(kind, key):
        if kind == 'all' and key == 'all':
            return '@all', 'all'
        field = 'user_id' if kind == 'member' else 'id'
        label = {'issue': 'identifier', 'project': 'title'}.get(kind, 'name')
        if kind == 'issue':
            if not (is_uuid(key) or ISSUE_KEY.fullmatch(key)):
                raise ContextError('工单引用需要完整编号或 UUID。')
            row = query('issue', 'get', key)
        elif kind == 'project' and is_uuid(key):
            row = query('project', 'get', key)
        elif kind in ROSTERS:
            lookup = field if is_uuid(key) else label
            matches = [r for r in roster(kind) if r.get(lookup) == key]
            if len(matches) != 1:
                raise ContextError(f'{kind} 引用需要唯一匹配，请核对名称与 UUID。')
            row = matches[0]
        else:
            raise ContextError('未知引用类型或广播目标。')
        if not isinstance(row, dict) or row.get('workspace_id') != workspace['id']:
            raise ContextError('引用对象与当前工作区不符。')
        uid, name = row.get(field), row.get(label)
        if (not is_uuid(uid) or not isinstance(name, str) or not name.strip()
                or key != (uid if is_uuid(key) else name)
                or (kind == 'issue' and not ISSUE_KEY.fullmatch(name))):
            raise ContextError('引用对象的名称、编号或 UUID 不符。')
        if re.search(r'[\[\]\\`\r\n]', name):
            raise ContextError('引用名称含特殊 Markdown 字符，须另核原生写法。')
        return ('@' if kind in NOTIFY else '') + name, uid
    return resolve


def link(resolve, kind, key):
    name, uid = resolve(kind, key)
    return f'[{name}](mention://{kind}/{uid})'


# 只转换已确认工作区的直达链接。保留评论、定位参数和子资源的完整目标。
def direct_target(url, workspace_url):
    if not workspace_url or not url.startswith(workspace_url + '/'):
        return None
    match = re.fullmatch(r'/(issues|projects)/([^/?#]+)/?', url[len(workspace_url):])
    if match:
        collection, key = match.groups()
        if is_uuid(key) or (collection == 'issues' and ISSUE_KEY.fullmatch(key)):
            return collection[:-1], key
    return None


# 仅接受正文中的单行行内链接。遇到其他原生写法停下，避免把示例或残缺语法当作有效引用。
TOKEN = re.compile(
    r'(?P<escape>\\[\\`])'
    r'|(?P<code>(?<!`)(?P<ticks>`+)(?!`).*?(?<!`)(?P=ticks)(?!`))'
    r'|(?<![!\\])\[(?P<label>[^\[\]\r\n]*)\]\((?P<url>[^()\s]+)\)'
    r'|(?P<invalid>(?i:mention://))'
)
QUOTE = re.compile(r'^(?: {0,3}>[ \t]?)*')
FENCE = re.compile(r'^ {0,3}(?:(?:[-+*]|[0-9]{1,9}[.)])[ \t]+)?(`{3,}|~{3,})')
RAW_TARGET = re.compile(r'\]\(mention://(member|agent|squad|all|issue|project)/([0-9a-f-]+|all)\)', re.IGNORECASE)


def prose_lines(text):
    # 引用块结束也会结束其中的代码围栏。保持原行的前缀、缩进和换行符。
    fence = None
    for line in text.splitlines(keepends=True):
        prefix = QUOTE.match(line)[0]
        body = line[len(prefix):]
        depth = prefix.count('>')
        if fence and depth < fence_depth:
            fence = None
        if fence:
            close = re.match(r'^ {0,3}(`+|~+)\s*$', body)
            if depth == fence_depth and close and close[1].startswith(fence):
                fence = None
            yield line, False
            continue
        marker = FENCE.match(body)
        if marker and (marker[1][0] == '~' or '`' not in body[marker.end():]):
            fence, fence_depth = marker[1], depth
            yield line, False
        else:
            yield line, not body.expandtabs(4).startswith('    ')


def transform(text, resolve=None, workspace_url=None, allowed=None):
    refs = Counter()

    def replace(token):
        if token['code'] or token['escape']:
            return token[0]
        if token['invalid']:
            raise ContextError('原生引用必须使用完整行内链接。')
        url = token['url']
        direct = direct_target(url, workspace_url)
        if direct:
            if allowed is None:
                raise ContextError('读回或待发正文仍用普通链接引用同工作区对象。')
            kind, key = direct
            name, uid = resolve(kind, key)
            if token['label'] != name:
                raise ContextError(f'引用标签与目标 {name} 不符，请核对对象并将补充说明移到链接旁。')
            rendered = link(resolve, kind, key)
        elif url.lower().startswith('mention://'):
            kind, _, uid = url[len('mention://'):].partition('/')
            if not is_uuid(uid) and (kind, uid) != ('all', 'all'):
                raise ContextError('原生引用目标需要真实 UUID 或 all/all。')
            name = token['label']
            rendered = token[0]
            if resolve and rendered != link(resolve, kind, uid):
                raise ContextError('引用的类型、名称或编号与 UUID 不符。')
        else:
            return token[0]
        if allowed is not None and kind in NOTIFY and f'{kind}/{uid}' not in allowed:
            raise ContextError(f'缺少提及授权：{kind}/{uid}')
        refs[kind, name, uid] += 1
        return rendered

    result = ''.join(TOKEN.sub(replace, line) if prose else line for line, prose in prose_lines(text))
    # 部分服务端直接从原始 Markdown 识别提及。代码样例和歧义写法不能绕过授权。
    unchecked = Counter(RAW_TARGET.findall(result))
    for (kind, _, uid), count in refs.items():
        unchecked[kind, uid] -= count
    if any(count > 0 for count in unchecked.values()):
        raise ContextError('代码或歧义格式中的引用可能丢失或绕过提及授权，请用占位符演示。')
    return result, refs


def read(path):
    return path.read_bytes().decode('utf-8')


def prepare_copy(path, body, inputs):
    """每次重新核对来源和引用。相同私有副本可重用，不覆盖冲突文件。"""
    # CLI 文件参数会移除末尾一个 LF。
    data = body + (b'\n' if body.endswith(b'\n') else b'')
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        if any(source and path.samefile(source) for source in inputs):
            raise ContextError('传输副本不能与输入文件相同。')
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as saved:
            info = os.fstat(saved.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1
                    or info.st_mode & 0o077 or saved.read(len(data) + 1) != data):
                raise ContextError('传输副本已有其他内容或不是私有文件，请换用新路径。')
        return
    with os.fdopen(fd, 'wb') as target:
        target.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile')
    parser.add_argument('--workspace-id', type=full_uuid)
    commands = parser.add_subparsers(dest='command', required=True)
    build = commands.add_parser('link', help='按编号、名称或 UUID 生成原生链接')
    build.add_argument('kind', choices=['issue', *ROSTERS, 'all'])
    build.add_argument('key')
    prepare = commands.add_parser('prepare', help='检查草稿并向标准输出写入待发正文')
    prepare.add_argument('draft', type=Path)
    prepare.add_argument('--cli-file', type=Path, help='另存供 CLI 文件参数使用的副本，标准输出保留核验原文')
    prepare.add_argument('--before', type=Path, help='编辑前完整原文')
    prepare.add_argument('--allow', action='append', default=[], help='获准提及的 type/UUID 或 all/all')
    verify = commands.add_parser('verify', help='比较待发正文与实际读回')
    verify.add_argument('sent', type=Path)
    verify.add_argument('actual', type=Path)
    for command in (prepare, verify):
        command.add_argument('--workspace-url', help='已核实的工作区网页根地址，含 slug')
    args = parser.parse_args()
    root = (getattr(args, 'workspace_url', None) or '').rstrip('/')
    workspace, query = native_workspace(args.profile, args.workspace_id, details=bool(root))
    resolve = resolver(workspace, query)
    if args.command == 'link':
        print(link(resolve, args.kind, args.key))
        return
    if root:
        parsed = urlsplit(root)
        if (parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username is not None
                or parsed.query or parsed.fragment or parsed.path.split('/')[-1] != workspace.get('slug')):
            raise ContextError('工作区网页根地址与当前 CLI 工作区不符。')
    if args.command == 'prepare':
        rendered, refs = transform(read(args.draft), resolve, root, args.allow)
        if args.before and transform(read(args.before))[1] - refs:
            raise ContextError('编辑导致已有原生引用丢失或改变。')
        body = rendered.encode('utf-8')
        if args.cli_file:
            prepare_copy(args.cli_file, body, (args.draft, args.before))
        sys.stdout.buffer.write(body)
    else:
        sent, actual = read(args.sent), read(args.actual)
        if transform(sent, resolve, root)[1] != transform(actual, resolve, root)[1]:
            raise ContextError('读回引用的类型、名称、编号、UUID 或数量有变化。')
        if sent != actual:
            raise ContextError('读回正文与待发内容不一致。')
        print('正文和原生引用读回一致。')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(f'引用检查失败：{exc}')
