"""展示 Multica 的实际关联及可核查的差异。"""
from collections import Counter
import sys

from lib.terminal import table


def checking(index, total, title):
    if sys.stdout.isatty():
        print(f'\r[{index}/{total}] 核对 {title}', end='\033[K\r', flush=True)


def summary(rows, details, general):
    if sys.stdout.isatty():
        print('\033[K', end='')
    table(('项目全名', '当前工作流', '接手方式或负责人', 'Kit 角色', '核对结果'), rows, group=3)
    counts = Counter(row[-1].split(' [')[0] for row in rows)
    if not rows:
        print('当前工作区没有在用项目。')
        return
    print(f'共 {len(rows)} 个项目，' + '，'.join(f'{n} 个{label}' for label, n in counts.items()) + '。')
    if any(' · ' in row[0] for row in rows):
        print('「·」前的文字属于项目名称，前缀不决定角色和工作流。')
    for label, groups in (('General 核对', general), ('工程核对', details)):
        for reasons, titles in groups.items():
            print(label + ' · ' + '、'.join(titles))
            for reason in reasons:
                print('  ' + reason)
    print('项目负责人和工作流由 Multica 项目页面维护。核对不会改变平台关联。')
