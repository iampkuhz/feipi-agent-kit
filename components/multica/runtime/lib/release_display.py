"""只读计划的终端摘要与本地耗时记录。"""
from collections import Counter
from contextlib import contextmanager
from time import monotonic
from pathlib import Path
import sys

from lib.agents import agent_identity
from lib.bindings import require
from lib.release_migration import HISTORY, OLD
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
        old = workflow_version(flow or {})
        if flow and flow['id'] == job.facts.get('delivery_migration'):
            yield 'Workflow', flow['name'], '旧交付步骤 → delivery', '↑ 升级'
        else:
            yield version_row('Workflow', spec['name'], old, spec['version'], old != spec['version'])
    changed = {args[0] for _, fn, args in job.steps if fn == job.role}
    for key, role in job.roles.items():
        yield version_row('Agent', NAMES.get(key, role['name']), agent_identity(job.actors.get(key, {}))[1],
                          role['version'], key in changed)
    for name, ch in job.packages.items():
        yield version_row('Skill', name, ch.installed, ch.version, ch.selected, recover=ch.action == '查回')
    old = squad_identity(job.facts['squad'][0] or {})[1]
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


def skill_action(item):
    action = '启用' if item['enabled'] else '停用'
    path = '/'.join(filter(None, (item['root'], item['plugin'], item['key'])))
    return f"{action} {item['name'] or item['key']}（{path}）"


def findings(job):
    facts = getattr(job, 'facts', {})
    problems = {}
    for label, reason in getattr(job, 'issues', []):
        problems.setdefault(reason, set()).add(label)
    if problems:
        print(color(f'\n【阻断】{len(problems)} 个问题阻止发布，尚未写入工作区', '1;31'))
        for i, (reason, labels) in enumerate(sorted(problems.items()), 1):
            print(color(f"  【阻断 {i}】{'、'.join(sorted(labels))}", '1;31'))
            print(color(f"    {reason}", '1;31'))
    if any(facts.get(k) for k in ('delivery_migration', 'policy_changes', 'new_roles', 'add_skills', 'fields',
                                  'new_flows')):
        print(color('\n【非阻断】确认发布后自动更新', 36))
    for key, rid in facts.get('new_roles', {}).items():
        print(f'  新建 {key} · 执行机 {job.client.runtime_name(rid)}（{rid}）')
    for flow, statuses in facts.get('new_flows', {}).items():
        print(f'  新建工作流 {flow}，保留原项目绑定')
        for key, row in statuses.items():
            if row is None:
                print(f'  新建工作区状态 {key}')
    for key, names in facts.get('add_skills', {}).items():
        print(f'  {key} · 新增挂载 {"、".join(names)}')
    for field, previous in facts.get('fields', []):
        print(f'  工单字段 {"更新说明" if previous else "新建"} · {field["name"]}')
    if facts.get('delivery_migration'):
        if facts.get('rename_delivery'):
            print(f'  旧状态 Delivery（{OLD}）将改名为「{HISTORY}」，保留历史。')
            print('  所有引用旧状态的视图都会显示新名称。若后续预演失败，改名仍会保留。')
        print(f'  工程流程和在用卡片从 {OLD} 迁移到 Delivery（delivery）。')
    groups = {}
    for key, changes in facts.get('policy_changes', {}).items():
        groups.setdefault(tuple(map(skill_action, changes)), []).append(key)
    for actions, keys in groups.items():
        print(f"  {'、'.join(keys)} · 仅调整角色可用的本机技能，保留本机文件")
        for action in actions:
            print(f'    · {action}')
    if facts.get('restarts'):
        print(color('\n【非阻断】仅在发布验收通过后自动重新执行', 36))
        for uid, label in facts['restarts'].items():
            title = job.projects[job.before.cards[uid]['project_id']]['title']
            print(f'  {title} · {label}')
        print('  旧版等待无法续接，保留原卡和旧登记，从新版待办重新启动。无需手动重派。')
    for pid in facts.get('manual', {}):
        print(f"\n【非阻断】{job.projects[pid]['title']} 保留默认流程，继续手动指派")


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
    scope = (f'{len(job.projects)} 个在用项目 · {len(job.facts["archive"])} 个归档项目仅核对关联 · '
             f'{len(job.live_agents)} 个角色 · {len(job.packages)} 个包 · {len(job.entries)} 个本机入口')
    protection = '仅核对受管配置'
    if job.before:
        states = job.before.states.values()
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
              f' · 工单 {counts["issues"]} 次 · 角色任务 {counts["tasks"]} 次'
              f' · 复用 {counts["reused"]} 次 · 重试 {counts["retries"]} 次', flush=True)
        try:
            save_record(history_dir().with_name('multica-apply'), dict(
                seconds=round(elapsed, 3), phases=self.records, counts=dict(counts),
                commit=self.commit, success=success))
        except OSError:
            print('本机发布计时记录保存失败。', file=sys.stderr)
