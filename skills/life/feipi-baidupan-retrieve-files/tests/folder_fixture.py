#!/usr/bin/env python3
"""只在隔离的 HOME 里模拟网盘。"""

import json
import os
import stat
from pathlib import Path
import sys


home = Path.home()
mode = (home/'mode').read_text()
state = home/'tree.json'
tree = json.loads(state.read_text())
prog = Path(sys.argv[0]).name
cmd, *args = sys.argv[1:]
with (home/'calls').open('a') as out:
    print(prog, cmd, *args, file=out)
if prog == 'BaiduPCS-Go':
    if cmd == 'who':
        print('当前帐号 uid: %s, 用户名: 模拟' % ('23' if mode == 'other' else '15'))
    elif cmd == 'meta':
        path = args[0]
        if mode == 'offline':
            print('代码: -6, 消息: 请重新登录')
        elif path in tree:
            print('目录路径   %s\nfs_id    %s' % (path, tree[path]))
        elif path == '/同名文件':
            print('文件路径  /同名文件\nfs_id   900')
        else:
            print('代码: 31066, 消息: 文件或目录不存在')
    else:
        sys.exit(1)
    sys.exit(0)

assert prog == 'bdp' and args.pop() == '--json'
data = dict(ok=True)
if cmd == 'whoami':
    data.update(profile='default(全局)', loggedIn=mode != 'logged-out', webTransport='browser')
elif cmd == 'login':
    data.update(success=True, engine=dict(ok=mode != 'engine-failed'))
elif cmd in ('mkdir', 'mv'):
    if mode == 'timeout':
        print('private-output')
        sys.exit(1)
    if cmd == 'mkdir':
        path, = args
        tree[path] = max(tree.values()) + 1
        data.update(created=True, path=path)
    else:
        old, dest = args
        if dest in tree:
            dest = dest.rstrip('/') + '/' + Path(old).name
            data.update(op='move')
        else:
            data.update(op='rename')
        tree[dest] = tree.pop(old)
        if mode == 'replaced':
            tree[dest] = 333
    state.write_text(json.dumps(tree))
else:
    path = args[0]
    assert path in tree
    rows = []
    if tree[path] == 2:
        rows = [dict(size=4, **{'from': path+'/'+name}) for name in
                ['IMG_20200229.JPG', '2021-02-29.mp4', 'Screenshot_2021-04-03.png', 'rom.zip']]
    if cmd == 'du':
        children = [dict(name=Path(p).name) for p in tree if p != '/' and str(Path(p).parent) == path]
        data.update(path=path, children=children, partial=mode == 'partial', files=len(rows),
                    dirs=len(children), size=4*len(rows), failed=0, scanStatus='complete', truncated=False)
    elif cmd == 'organize':
        assert '--apply' not in args and '--yes' not in args
        if mode == 'different':
            rows[0]['from'] = path+'/更换.jpg'
        if mode == 'escape':
            rows[0]['from'] = path+'外/无关.png'
        data.update(root=path, plan=rows, scanPartial=False, scanFailed=0, skipped=[], applied=None,
                    planTruncated=mode == 'truncated', scannedFiles=len(rows))
    else:
        sys.exit(1)
if mode == 'large' and cmd == 'organize':
    data['padding'] = 'x' * 100000
    payload = json.dumps(data)
    print(payload if stat.S_ISREG(os.fstat(1).st_mode) else payload[:65536])
else:
    print(json.dumps(data))
