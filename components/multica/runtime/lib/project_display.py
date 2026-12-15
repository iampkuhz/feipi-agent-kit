"""把核对结果、待执行变更和恢复范围分开展示。"""
from collections import Counter
import sys

from lib.bindings import OPERATOR
from lib.terminal import table


def checking(index, total, title):
    if sys.stdout.isatty():
        print(f'\r[{index}/{total}] 核对 {title}', end='\033[K\r', flush=True)


def summary(rows, *, applying=False):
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
    if '待发布' in counts:
        print('共享角色或工程流程有差异，运行 ./workbench multica apply 核对发布计划。')
    if '待续办' in counts:
        print('有中断的操作。请指定项目名称续跑，恢复中断时继续用 --restore。')
    if not applying and counts.keys() & {'可登记', '待更新', '待登记'}:
        print('运行 ./workbench multica projects --apply，按序号选择新增项目，或在命令后指定项目全名。')


def changes(batch, flows, definition, skills, restore):
    for t in batch:
        p = t.project
        title = p['title']
        current = flows[p['workflow_id']]['name']
        target = flows[t.destination]['name'] if t.destination else definition['name']
        fields = []
        if current != target:
            fields.append(('工作流', current, target))
        if t.before['skills'] != t.after['skills']:
            def names(values):
                return '、'.join(skills[v]['name'] if v in skills else v for v in values)
            fields.append(('工作区技能', names(t.before['skills']), names(t.after['skills'])))
        for key, label in [('instructions', 'Agent 指令'), ('description', 'Agent 描述')]:
            if t.before[key] != t.after[key]:
                fields.append((label, '当前版本', '首次登记前的版本' if restore else '按 Kit 角色及项目约束更新'))
        if restore:
            fields.append(('本机登记', '由 Kit 管理', '移除此项目的登记和恢复记录'))
        if fields:
            print(f'\n「{title}」的变更')
            table(('内容', '当前', '恢复后' if restore else '更新后'), fields)
    if restore:
        print('只回退这个项目的维护配置。保留负责人、Runtime、Git、业务数据、工单和执行历史。')
    elif len(batch) > 1 and any(t.item['role'] == OPERATOR for t in batch):
        print('本批包含运维维护员，工具会将运维项目排在最后，避免先改变其他项目依赖的管理配置。')
