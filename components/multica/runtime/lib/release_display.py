"""只读计划的终端摘要与本地耗时记录。"""
from collections import Counter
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
    from progress import Progress, color, duration, history, save_record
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


def timing_table(record):
    print('\n阶段耗时（并行时间有重叠）')
    rows = [(r['name'], f"{r['done']}/{r['total']}" if r['total'] is not None else '—',
             f"{r['seconds']:.2f}s") for r in record['stages']]
    table(('阶段', '核对', '耗时'), rows)
    print(f"工作区 CLI {record['counts'].get('cli', 0)} 次 · 重试 {record['counts'].get('retries', 0)} 次"
          f" · 总耗时 {record['seconds']:.2f}s")


def show_history(verbose=False, timing=False):
    records = list(history(history_dir()))
    if not records:
        print('本机暂无计划计时记录。')
        return 0
    table(('时间', '工作区', '阶段', '主干', '待变更', '耗时', 'CLI', '计划'), [
        (r['time'][:19].replace('T', ' '), r['workspace'], r['kind'], r['commit'][:8],
         r['changes'], duration(r['seconds']), r['counts']['cli'], r['key'][:12]) for r in records])
    for r in records:
        if verbose or timing:
            print(f"\n{r['time']} · {r['workspace']} · {r['commit'] if verbose else r['commit'][:8]}")
        if verbose:
            print(f"计划 {r['key']}\n{r['scope']}\n{r['protection']}")
        if timing:
            timing_table(r)
    return 0


def display(job, commit, key, final):
    rows = list(rows_for(job))
    counts = Counter(r[-1] for r in rows if r[-1] != '不变')
    require(sum(counts.values()) == len(job.steps), '计划明细与执行批次不一致')
    preview = commit == '只读预览'
    kind = '复盘' if final else '计划'
    ref = '候选预览' if preview else f'main @ {commit[:8]}'
    name = job.client.workspace_label
    print(f'\n{name} · {ref} · {len(job.projects)} 个在用项目 · {color("只读", 36)}')
    if not job.verbose:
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
    print('\n' + ' · '.join([*(summary or [color('无差异', 90)]), duration(record['seconds'])]))
    full = job.verbose
    states = job.before.states.values()
    scope = (f'{len(job.projects)} 个在用项目 · {len(job.facts["archive"])} 个归档项目仅核对关联 · '
             f'{len(job.live_agents)} 个角色 · {len(job.packages)} 个包 · {len(job.entries)} 个本机入口')
    protection = (f'核对 {len(job.before.cards)} 张卡 · {sum(len(r) for r, _ in states)} 个执行 · '
                  f'{sum(len(w) for _, w in states)} 条唤醒 · {len(job.before.waits)} 条未消费等待')
    if not preview and not (final and job.steps):
        try:
            save_record(history_dir(), dict(record, workspace=name, commit=commit, key=key,
                                            changes=len(job.steps), kind=kind, scope=scope, protection=protection))
        except OSError:
            print('本机计时历史保存失败，以下为完整摘要。', file=sys.stderr)
            full = True
    print('本次盘点未写入 Multica' + ('' if preview else f' · {kind} {key if full else key[:12]}'))
    if job.verbose:
        print(f'来源 {commit}\n{scope}\n{protection}')
        for uid, (runs, wakes) in job.before.states.items():
            for rid in runs:
                print(f'保留工单 {uid} 原运行 {rid}')
            for wid, rule in wakes.items():
                print(f'保留唤醒 {wid} · {rule.get("next_fire_at") or rule["kind"]}')
    if job.timing:
        timing_table(record)
