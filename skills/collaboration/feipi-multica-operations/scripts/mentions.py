#!/usr/bin/env python3
"""只读查询 Multica 原生引用，准备 Markdown 或核验完整读回。"""
import argparse
from collections import Counter
from functools import lru_cache
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlsplit
from uuid import UUID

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
    r'(?P<code>(?<!`)(?P<ticks>`+)(?!`).*?(?<!`)(?P=ticks)(?!`))'
    r'|(?<![!\\])\[(?P<label>[^\[\]\r\n]*)\]\((?P<url>[^()\s]+)\)'
    r'|(?P<invalid>(?i:mention://))'
)
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})')


def transform(text, resolve=None, workspace_url=None, allowed=None):
    refs = Counter()

    def replace(token):
        if token['code']:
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

    result = []
    fence = None
    for line in text.splitlines(keepends=True):
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not line[marker.end():].strip():
                fence = None
        elif marker:
            fence = marker[1]
        else:
            line = TOKEN.sub(replace, line)
        result.append(line)
    return ''.join(result), refs


def read(path):
    return path.read_bytes().decode('utf-8')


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
    prepare.add_argument('--before', type=Path, help='编辑前完整原文')
    prepare.add_argument('--allow', action='append', default=[], help='获准提及的 type/UUID 或 all/all')
    verify = commands.add_parser('verify', help='比较待发正文与实际读回')
    verify.add_argument('sent', type=Path)
    verify.add_argument('actual', type=Path)
    for command in (prepare, verify):
        command.add_argument('--workspace-url', help='已核实的工作区网页根地址，含 slug')
    args = parser.parse_args()
    workspace, query = native_workspace(args.profile, args.workspace_id)
    resolve = resolver(workspace, query)
    if args.command == 'link':
        print(link(resolve, args.kind, args.key))
        return
    root = (args.workspace_url or '').rstrip('/')
    if root:
        parsed = urlsplit(root)
        if (parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username is not None
                or parsed.query or parsed.fragment or parsed.path.split('/')[-1] != workspace.get('slug')):
            raise ContextError('工作区网页根地址与当前 CLI 工作区不符。')
    if args.command == 'prepare':
        rendered, refs = transform(read(args.draft), resolve, root, args.allow)
        if args.before and transform(read(args.before))[1] - refs:
            raise ContextError('编辑导致已有原生引用丢失或改变。')
        sys.stdout.buffer.write(rendered.encode('utf-8'))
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
