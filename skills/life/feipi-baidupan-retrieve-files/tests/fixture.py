#!/usr/bin/env python3
"""隔离 HOME 下的合成网盘，真实解析命令行并保留写入记录。"""

import json
from pathlib import Path
import sys


home = Path.home()
args = sys.argv[1:]
assert args[-8:] == ['--json', '--no-check-update', '--skill-name', 'baidu-drive',
                     '--skill-version', 'v1.7.8', '--auth-flow', 'cli']
args = args[:args.index('--json')]
mode = (home/'mode').read_text() if (home/'mode').exists() else ''
cloud = home/'cloud'
with (home/'calls').open('a') as stream:
    print(args[0], args[1] if args[0] == 'transfer' else '', file=stream)


def send(data):
    print(json.dumps(data))
    sys.exit(0)


def option(name):
    return args[args.index(name) + 1]


def entry(number, path, folder=False, size=3):
    return dict(fs_id=str(1000000000000000000 + number), path=path,
                name=path.split('/')[-1], is_dir=folder, size=size)


name = '孔明传.apk'
if args[0] == 'login':
    if mode == 'logged-out':
        if '--auth-confirmed' not in args:
            send(dict(code=2, data=dict(status='confirmation_required', message='请确认')))
        send(dict(code=2, data=dict(status='authorization_required', auth_url='https://pan.baidu.com/auth')))
    send(dict(code=0, data=dict(status='authenticated')))
if args[0] == 'whoami':
    send(dict(username='other' if mode == 'other' else 'user', authenticated=True, has_valid_token=True))
if args[0] == 'search':
    p = int(option('--page'))
    movie = entry(1, '/剧集/海风/海风[720P]01.avi')
    movie['web_return_url'] = 'https://pan.baidu.com/view'
    rows = [movie, entry(2, '/其他/海风[720P]01.avi'), entry(3, '/剧集/海风/海风[720P]01.srt'),
            entry(4, '/剧集/海风/海风[720P]02.avi')] if p == 1 else [movie]
    send(dict(page=p, has_more=p == 1, items=rows, total=6-p))
if args[:2] == ['transfer', 'list']:
    if mode in ('提取码', '失效', '权限'):
        send(dict(code=1, error=mode + args[2]))
    p = int(option('--page'))
    directory = option('--source-dir') if '--source-dir' in args else ''
    if not directory:
        rows = [entry(1, '/资源', True)]
    elif directory == '/资源':
        rows = [entry(i, f'/资源/子目录{i}', True) for i in range(217)]
        for i in range(217, 686):
            file = f'样本{i}.apk' if i < 682 else f'样本{i}.apks'
            if i == 250:
                file = name
            if i == 340:
                file = '新版' + name
            rows.append(entry(i, '/资源/' + file, size=4 if mode == 'changed' else 3))
        if mode == 'reverse':
            rows.reverse()
    else:
        rows = [entry(1000, directory + '/' + name)]
    send(dict(dir=directory, page=p, has_more=p*100 < len(rows), items=rows[(p-1)*100:p*100]))
if args[:2] == ['transfer', 'select']:
    assert option('--fsid') == str(1000000000000000250)
    (home/'deleted').unlink(missing_ok=True)
    cloud.write_text(option('--dir'))
    if mode == 'timeout':
        sys.exit(1)
    send(dict(status='submitted', task_id='1', selected_count=1, target_dir=cloud.read_text()))
if not cloud.exists() or mode == 'pending':
    if args[1].startswith('--'):
        send([])
    send(dict(code=1, error='找不到指定的文件或目录（错误码 -9）'))
dest = cloud.read_text()
folder = entry(880 if mode == 'new-folder' else 888, dest, True)
remote = dest + '/' + name
copy = entry(890 if mode == 'new-file' else 889, remote)
copy['md5'] = '0'*32 if mode == 'bad-md5' else '非标准摘要'
if args[0] == 'ls':
    if args[1].startswith('--'):
        send([folder])
    assert args[1] in (dest, remote)
    if (home/'deleted').exists():
        if args[1] == remote:
            send(dict(code=1, error='找不到指定的文件或目录（错误码 -9）'))
        send([folder])
    send([copy, entry(8888, dest+'/其他')] if mode == 'extra' else [copy])
if args[0] == 'download':
    assert args[1] == remote
    (Path(args[2])/name).write_bytes(b'a' if mode == 'partial' else b'abc')
    if mode == 'interrupted':
        sys.exit(1)
    send(dict(code=0, data=dict(success=True)))
if args[0] == 'rm':
    assert args[2] == '--force'
    if args[1] == remote:
        if mode == 'remove-failed':
            sys.exit(1)
        (home/'deleted').touch()
        if mode == 'remove-lost':
            sys.exit(1)
    else:
        assert args[1] == dest and (home/'deleted').exists()
        cloud.unlink()
    send(dict(status='ok'))
sys.exit(1)
