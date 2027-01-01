"""安装后从任意工作目录调用的入口。"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from drive import Failure, catalog, login, share_url
from tasks import task
import folders


def main():
    parser = argparse.ArgumentParser(description='百度网盘检索、目录整理和分享文件取回')
    actions = parser.add_subparsers(dest='action', required=True)
    folders.register(actions)
    actions.add_parser('login').add_argument('--confirmed', action='store_true')
    search = actions.add_parser('search')
    search.add_argument('query')
    search.add_argument('--dir', default='')
    share = actions.add_parser('share')
    share.add_argument('--filter', default='')
    share.add_argument('--dir', default='')
    for name in ('transfer', 'status', 'download', 'cleanup'):
        command = actions.add_parser(name)
        command.add_argument('task')
        if name == 'transfer':
            command.add_argument('--dir', default='')
        if name == 'status':
            command.add_argument('--selection', action='store_true')
        if name == 'download':
            command.add_argument('dir')
        if name == 'cleanup':
            command.add_argument('--local', action='store_true')
    args = parser.parse_args()
    if args.action == 'folder':
        return folders.dispatch(args)
    if args.action == 'login':
        return login(args.confirmed)
    if args.action == 'search':
        return catalog(args.query, args.dir)
    link = ''
    if args.action in ('share', 'transfer'):
        link = share_url(sys.stdin.readline().strip())
    if args.action == 'share':
        return catalog(args.filter, args.dir, link)
    return task(args.action, args.task, link=link, directory=getattr(args, 'dir', ''),
                local=getattr(args, 'local', False), selection=getattr(args, 'selection', False))


if __name__ == '__main__':
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except Failure as error:
        print(json.dumps(dict(error=str(error)), ensure_ascii=False))
        sys.exit(1)
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        print('{"error":"本地路径或回执异常，请检查目录和 CLI 版本。已提交的转存须按原任务号查询。"}')
        sys.exit(1)
