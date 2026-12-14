"""发布命令的终端显示。"""
import os
import sys


ACTION_COLORS = {
    '新建': 36,
    '升级': 32,
    '登记并升级': 32,
    '覆盖': 35,
    '跳过': 90,
    '受阻': 31,
}


def action_line(action, detail, *, align=False):
    label = action
    if align:
        label += '  ' * (len('登记并升级') - len(action))
    line = f'{label}  {detail}'
    if sys.stdout.isatty() and not os.environ.get('NO_COLOR') and os.environ.get('TERM') != 'dumb':
        return f'\033[{ACTION_COLORS[action]}m{line}\033[0m'
    return line
