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


def action_label(action, *, align=False):
    label = action
    if sys.stdout.isatty() and not os.environ.get('NO_COLOR') and os.environ.get('TERM') != 'dumb':
        label = f'\033[{ACTION_COLORS[action]}m{action}\033[0m'
    if align:
        label += '  ' * (len('登记并升级') - len(action))
    return label
