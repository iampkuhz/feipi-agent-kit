"""只读计划的终端摘要与本地耗时记录。"""
from collections import Counter
from contextlib import contextmanager
from time import monotonic
from pathlib import Path
import sys

from lib.agents import agent_identity
from lib.bindings import require
from lib.skills import KIT
from lib.squads import squad_identity
from lib.terminal import table
from lib.workflow import workflow_version

sys.path.insert(0, str(KIT / 'tools/runtime'))
try:
    from progress import Progress, color, duration, save_record
finally:
    sys.path.pop(0)


PALETTE = {'↑ 升级': 33, '↻ 同版更新': 36, '+ 新增': 32, '查回': 35, '不变': 90, '受阻': 31}
NAMES = {'multica-requirements-manager': '需求管理员', 'general-task-executor': '通用任务执行者'}


def version_row(kind, name, before, after, changed, *, recover=False):
    version = f'v{after}'
    if recover:
        action = '查回'
    elif not changed:
        action = '不变'
    elif before is None:
        action = '+ 新增'
    elif before == after:
        action = '↻ 同版更新'
    else:
        action = '↑ 升级'
        version = f'v{before} → {version}'
    return kind, name, version, action


def rows_for(job):
    for flow, spec in job.flow_versions:
        old = workflow_version(flow)
        if flow['id'] == job.facts.get('delivery_migration'):
            yield 'Workflow', flow['name'], '待合入 → Delivery', '↑ 升级'
        else:
            yield version_row('Workflow', flow['name'], old, spec['version'], old != spec['version'])
    changed = {args[0] for _, fn, args in job.steps if fn == job.role}
    for key, role in job.roles.items():
        yield version_row('Agent', NAMES.get(key, role['name']), agent_identity(job.actors[key])[1],
                          role['version'], key in changed)
    for name, ch in job.packages.items():
        yield version_row('Skill', name, ch.installed, ch.version, ch.selected, recover=ch.action == '查回')
    old = squad_identity(job.facts['squad'][0])[1]
    yield version_row('Squad', job.squad['name'], old, job.squad['version'], old != job.squad['version'])
    for pid, plan in job.entries.items():
        old = None
        if plan.current:
            old = 1 if plan.current[0].startswith(b'# FeiPi project-run v1 ') else int(plan.version[1:])
        yield version_row('本机入口', job.projects[pid]['title'], old, int(plan.version[1:]), plan.difference())


def compact(rows, seats):
    group = [r for r in rows if r[0] == 'Agent' and r[1] in seats]
    combine = len(seats) == len(group) == 4 and len({r[2:] for r in group}) == 1
    for row in rows:
        if row[-1] == '不变':
            continue
        if combine and row in group:
            if row == group[0]:
                yield ('Agent', '工程四席 × 4', *row[2:])
        else:
            yield row


def history_dir():
    return Path.home() / '.local/state/feipi-workbench/multica-plan'


def findings(job):
    facts = getattr(job, 'facts', {})
    for pid in facts.get('manual', {}):
        print(f"保留 · {job.projects[pid]['title']} 使用默认流程，继续手动指派")
    if facts.get('delivery_migration'):
        print(color('待升级 · 工程交付列', 33))
        print('  待合入 → Delivery。随工程流程迁移在用卡片，旧列与历史保留。')
    if facts.get('restarts'):
        print(color('验收后重新执行 · 旧版等待无法安全续接', 33))
        for uid, label in facts['restarts'].items():
            title = job.projects[job.before.cards[uid]['project_id']]['title']
            print(f'  {title} · {label}')
        print('  保留原卡和旧登记，从新版待办重新启动。无需手动重派。')
    problems = {}
    for label, reason in getattr(job, 'issues', []):
        problems.setdefault(reason, set()).add(label)
    if problems:
        print(color(f'\n需要处理 {len(problems)} 个问题，尚未写入工作区', 31))
        for i, (reason, labels) in enumerate(sorted(problems.items()), 1):
            print(f"  {i}. {'、'.join(sorted(labels))}\n     {reason}")


def display(job, commit, key):
    rows = list(rows_for(job))
    counts = Counter(r[-1] for r in rows if r[-1] != '不变')
    require(sum(counts.values()) == len(job.steps), '计划明细与执行批次不一致')
    kind = '计划'
    ref = f'本地提交 {commit[:8]}'
    name = job.client.workspace_label
    print(f'\n{name} · {ref} · {len(job.projects)} 个在用项目 · {color("只读", 36)}')
    seats = {job.roles[k]['name'] for k in job.squad['members']}
    rows = list(compact(rows, seats))
    if rows:
        print()
        table(('类型', '对象', '版本', '计划'), rows,
              style=lambda i, line: color(line, PALETTE[rows[i][-1]]))

    record = job.progress.record()
    summary = []
    updates = counts['↑ 升级'] + counts['↻ 同版更新']
    if updates:
        summary.append(f'待更新 {updates} 项')
    for action, label in [('↑ 升级', '升级'), ('↻ 同版更新', '同版'), ('+ 新增', '待新增'), ('查回', '待查回')]:
        if counts[action]:
            summary.append(color(f'{label} {counts[action]}', PALETTE[action]))
    if job.facts.get('restarts'):
        summary.append(f"待重启 {len(job.facts['restarts'])} 张原卡")
    summary = summary or [color('无差异', 90)]
    if job.progress.origin == job.progress.start:
        summary.append(duration(record['seconds']))
    print('\n' + ' · '.join(summary))
    full = False
    states = job.before.states.values()
    scope = (f'{len(job.projects)} 个在用项目 · {len(job.facts["archive"])} 个归档项目仅核对关联 · '
             f'{len(job.live_agents)} 个角色 · {len(job.packages)} 个包 · {len(job.entries)} 个本机入口')
    protection = (f'核对 {len(job.before.cards)} 张卡 · {sum(len(r) for r, _ in states)} 个执行 · '
                  f'{sum(len(w) for _, w in states)} 条唤醒 · {len(job.before.waits)} 条未消费等待')
    try:
        save_record(history_dir(), dict(record, workspace=name, commit=commit, key=key,
                                        changes=len(job.steps), kind=kind, scope=scope, protection=protection))
    except OSError:
        print('本机计时历史保存失败，以下为完整摘要。', file=sys.stderr)
        full = True
    print(f'本次盘点未写入 Multica · {kind} {key if full else key[:12]}')


class ApplyProgress:
    """总表包括工作区发现与人工选择。各阶段只计本阶段，盘点可单独保存。"""
    phases = [('Plan', '发布前检查'), ('Apply', '分批更新并逐项回读'), ('Verify', '独立验收')]

    def __init__(self, client, started):
        self.client = client
        self.started = started if started is not None else monotonic()
        self.records = []
        self.commit = None

    @contextmanager
    def phase(self, number):
        name, label = self.phases[number - 1]
        print(f'\n{number}/{len(self.phases)} {name} · {label}', flush=True)
        done = False
        try:
            with Progress(overall_started=self.started) as progress:
                self.client.progress = progress
                yield
                done = True
        finally:
            self.client.progress = None
            self.records.append(dict(progress.record(), phase=number, name=name, done=done))
            elapsed = monotonic() - self.started
            mark = '结束' if done else '中断'
            print(f'{number}/{len(self.phases)} {name} {mark} · 本阶段 {duration(progress.elapsed)} · 累计 {duration(elapsed)}',
                  flush=True)

    def finish(self, success):
        elapsed = monotonic() - self.started
        counts = Counter()
        for record in self.records:
            counts.update(record['counts'])
        print(f'\n全程总耗时 {duration(elapsed)}（含启动和选择） · 发布阶段 CLI 调用 {counts["cli"]} 次'
              f' · 复用 {counts["reused"]} 次 · 重试 {counts["retries"]} 次', flush=True)
        try:
            save_record(history_dir().with_name('multica-apply'), dict(
                seconds=round(elapsed, 3), phases=self.records, counts=dict(counts),
                commit=self.commit, success=success))
        except OSError:
            print('本机发布计时记录保存失败。', file=sys.stderr)
