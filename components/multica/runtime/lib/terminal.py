"""发布命令的终端显示。"""
import os
import sys
from shutil import get_terminal_size
from unicodedata import category, east_asian_width


ACTION_COLORS = {
    '新建': 36,
    '升级': 32,
    '同版更新': 36,
    '随全量升级': 36,
    '登记并升级': 32,
    '覆盖': 35,
    '查回': 35,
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


def cells(text):
    return sum(0 if category(c) in ('Mn', 'Me', 'Cf') else 2 if east_asian_width(c) in 'WF' else 1
               for c in text)


def lines(value, width):
    line = ''
    for char in value:
        if cells(line + char) > width:
            yield line
            line = ''
        line += char
    yield line


def table(headers, rows, *, group=None, style=None):
    """按终端显示宽度对齐，先缩长列，极窄时改用逐项显示。"""
    if not rows:
        return
    def emit(i, line):
        print(style(i - 1, line) if i and style else line)

    width = get_terminal_size((120, 24)).columns
    data = [headers, *[tuple(' '.join(str(v).split()) for v in row) for row in rows]]
    sizes = [max(map(cells, values)) for values in zip(*data)]
    groups = {}
    if group is not None and sum(sizes) + 3 * (len(sizes) - 1) > width:
        previous = None
        for i, row in enumerate(data):
            if i and previous != row[group]:
                previous = row[group]
                groups[i] = f'{headers[group]} · {previous}'
            data[i] = row[:group] + row[group + 1:]
        del sizes[group]
        headers = data[0]
    minimum = [min(n, max(10, cells(h))) for n, h in zip(sizes, headers)]
    budget = width - 3 * (len(headers) - 1)
    if sum(minimum) > budget:
        for i, row in enumerate(data[1:], 1):
            if i in groups:
                print(*lines(groups[i], max(2, width)), sep='\n')
            for h, v in zip(headers, row):
                for line in lines(f'{h}  {v}', max(2, width)):
                    emit(i, line)
            print()
        return
    while sum(sizes) > budget:
        col = max((i for i, n in enumerate(sizes) if n > minimum[i]), key=sizes.__getitem__)
        sizes[col] -= 1
    for i, row in enumerate(data):
        if i in groups:
            print(*lines(groups[i], max(2, width)), sep='\n')
        wrapped = [list(lines(v, n)) for v, n in zip(row, sizes)]
        for j in range(max(map(len, wrapped))):
            values = [parts[j] if j < len(parts) else '' for parts in wrapped]
            emit(i, ' │ '.join(v + ' ' * (n - cells(v)) for v, n in zip(values, sizes)).rstrip())
        if not i:
            print('─┼─'.join('─' * n for n in sizes))
