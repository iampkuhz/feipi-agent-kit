"""工作区异常重审。平台只读，私有账本只记判断和交接凭证，不承担跨机互斥。"""
import argparse
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from uuid import uuid4

STAGES = ('todo', 'in_progress', 'in_review', 'delivery', 'blocked')
FINISHED = {'failed', 'cancelled', 'completed', 'succeeded'}
FIELDS = 'workspace_id,project_id,id,status,revision,blocked_count,assignee_id,assignee_type,labels,metadata'
ROLE = 'multica-requirements-manager'
DAILY_TRIGGER = dict(kind='schedule', enabled=True, timezone='Asia/Hong_Kong',
                     cron_expression='TZ=Asia/Hong_Kong 0 9 * * *')
wait_pending = globals().get('wait_pending')


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def instant(value):
    check(isinstance(value, str), '时间缺失')
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    check(dt.tzinfo is not None, '时间缺少时区')
    return dt


def epoch(value):
    return int(instant(value).timestamp())


def validate(policy):
    check(set(policy['hours']) == set(STAGES) and
          all(type(n) is int and n > 0 for n in [policy['period_hours'], *policy['hours'].values()]),
          '重评周期不完整或无效')


def eligible(card, scope):
    if (card['status'] not in STAGES or card['id'] in scope['excluded']
            or (scope['only'] and card['id'] != scope['only'])
            or card.get('blocked_count') != 0 or card.get('assignee_type') != 'agent'
            or not card.get('assignee_id')):
        return False
    md = card['metadata']
    if (any(md.get(k) for k in ('paused', 'hold', 'registration_only'))
            or any(label['name'].casefold() in ('暂停', '仅登记', 'paused', 'hold') for label in card['labels'])):
        return False
    return True


def owner(project, flow, stage):
    steps = {s['status_key']: s for s in flow['steps']}
    if (flow['is_default'] or len(steps) != len(flow['steps']) or stage not in steps
            or any(s.get('route_by_instructions') for s in steps.values())):
        return None
    marker = flow['description'].rstrip().splitlines()[-1:]
    if marker == ['[workbench workflow key: kit-general]']:
        if (project.get('lead_type') == 'agent' and steps['todo']['handler']['type'] == 'project_lead'
                and all((s.get('handler') or {}).get('type', 'none') == 'none'
                        for k, s in steps.items() if k != 'todo') and stage != 'delivery'):
            return project['lead_id']
    if marker == ['[workbench workflow key: kit-engineering]']:
        # Blocked 没有固定接手人。由有凭证的原等待入口恢复。
        if stage == 'blocked' or 'delivery' not in steps:
            return None
        keys = STAGES[:4]
        handlers = [steps[k]['handler'] for k in keys]
        if (all(h['type'] == 'agent' for h in handlers) and len({h['id'] for h in handlers}) == 4
                and [steps[k].get('next_status_key') for k in keys] == [*keys[1:], 'done']
                and [steps[k].get('back_status_key') for k in keys] == ['backlog', *keys[:3]]):
            return steps[stage]['handler']['id']
    return None


def projects(read, scope):
    ws = scope['workspace']
    flows = {x['id']: x for x in read('workflow', 'list') if x['workspace_id'] == ws}
    result = {}
    for p in read('project', 'list'):
        if p['workspace_id'] != ws or p.get('archived_at') or p['status'] not in ('planned', 'in_progress'):
            continue
        flow = flows.get(p.get('workflow_id'))
        if not flow or p['id'] not in (flow.get('project_ids') or []):
            continue
        check(p['id'] not in result, '项目重复')
        result[p['id']] = (p, flow)
    return result


def cards(read, scope, routes):
    # 先投影和分页，未命中候选时不读取正文、线程、历史执行。
    seen = set()
    total = None
    while True:
        page = read('issue', 'list', '--status', ','.join(STAGES), '--fields', FIELDS,
                    '--limit', '100', '--offset', str(len(seen)))
        if total is None:
            total = page['total']
        check(page['total'] == total and page['offset'] == len(seen), '工单分页漂移')
        for card in page['issues'] or []:
            uid = card['id']
            check(uid not in seen and card['workspace_id'] == scope['workspace'], '重复或跨工作区工单')
            seen.add(uid)
            if card.get('project_id') in routes and eligible(card, scope):
                yield card
        if not page['has_more']:
            check(len(seen) == total, '工单分页不完整')
            return
        check(page['issues'] and len(seen) < total, '工单分页异常')


def thread_replies(read, uid, row):
    cursor, replies = (), {}
    while True:
        page = read('issue', 'comment', 'list', uid, '--thread', row['id'], '--tail', '30', *cursor, '--compact')
        check(page and all(page[0][k] == row[k] for k in ('id', 'revision', 'author_id')), '讨论根已变化')
        for item in page[1:]:
            check(item['id'] not in replies and item['id'] != row['id'], '讨论分页重复')
            replies[item['id']] = item
        if len(replies) == row['reply_count']:
            return replies.values()
        check(page[1:] and len(replies) < row['reply_count'], '讨论分页漂移')
        oldest = min(page[1:], key=lambda c: (c['created_at'], c['id']))
        cursor = ('--before', oldest['created_at'], '--before-id', oldest['id'])


def member_signal(read, uid, since):
    # 根索引的最后活动也包括机器人回复。仅把成员的消息定位及修订纳入信号。
    roots = read('issue', 'comment', 'list', uid, '--roots-only', '--summary', '--compact')
    replies = []
    for row in roots:
        # 旧帖或旧回复也能被修订。保留全部成员基线，不能用线程最近活动推断作者。
        if row['reply_count']:
            replies.extend(thread_replies(read, uid, row))
    rows = [c for c in roots + replies if c['author_type'] == 'member']
    signal = sorted((c['id'], c['revision']) for c in rows)
    return signal, any(epoch(c['created_at']) >= since or c['revision'] > 1 for c in rows)


def exhausted_run(runs, anchor, target, now):
    entered = instant(anchor['created_at'])
    failures = [r for r in runs if r['status'] == 'failed' and 0 < r['max_attempts'] <= r['attempt']
                and instant(r.get('completed_at')) >= entered]
    if not failures:
        return None, {}, []
    check(target and all(r.get('agent_id') == target for r in failures), '耗尽执行与当前原席不符')
    failure_ids = {r['id'] for r in failures}

    # 先确定本阶段的原席执行。换列前已结束的运行和旁席回复都不能证明后来接手。
    windows = []
    for run in runs:
        if run.get('agent_id') and run['agent_id'] != target:
            continue
        ended = instant(run.get('completed_at'))
        if ended < entered:
            continue
        created = instant(run['created_at'])
        started = instant(run.get('started_at'))
        check(run.get('id') and run.get('agent_id') == target and created <= started <= ended
              and int(ended.timestamp()) <= now, '原席执行身份或时序不符')
        if created < entered:
            check(anchor['action'] == 'status_changed' and anchor.get('actor_type') == 'agent'
                  and anchor.get('actor_id') == target and started <= entered < ended,
                  '原席执行缺少本阶段换列证据')
        windows.append((created, ended, run))

    # 同时入队或窗口重叠时没有唯一顺序。仅后续独立完成的原席执行能解除耗尽限制。
    windows.sort(key=lambda w: w[0])
    check(len({w[2]['id'] for w in windows}) == len(windows)
          and all(a[1] < b[0] for a, b in zip(windows, windows[1:])), '原席执行重复或接手时序不明')
    failure, proofs, completions = None, {}, []
    for created, ended, run in windows:
        if run['id'] in failure_ids:
            failure = run['id']
            completions.clear()
            times = [dt.astimezone(timezone.utc).isoformat() for dt in
                     (entered, created, instant(run['started_at']), ended)]
            proofs[failure] = digest([target, failure, times, run['attempt'], run['max_attempts']])
        elif proofs and run['status'] in ('completed', 'succeeded'):
            failure = None
            completions.append(digest(run['id']))
    return failure, proofs, completions


def run_marks(runs):
    # 缺少原耗尽记录时仍可看到后续运行。按标识核对终态，不依赖列表顺序。
    marks = {}
    for run in runs:
        key = digest(run['id'])
        check(run['id'] and key not in marks, '运行标识缺失或重复')
        times = [instant(run[k]).astimezone(timezone.utc).isoformat() if run.get(k) else None
                 for k in ('created_at', 'started_at', 'completed_at')]
        marks[key] = digest([run.get('agent_id'), run['status'], times, run.get('attempt'), run.get('max_attempts')])
    return marks


def run_history(db, operation):
    # 同一次入列的事实只追加。兼容旧版累计摘要、仅有标识的清单和中间的空证明。
    seen, failures = {}, {}
    rows = db.execute('SELECT proof FROM review_exhaustions WHERE operation=? ORDER BY rowid', (operation,))
    for row in rows:
        saved = json.loads(row['proof'])
        marks = saved.get('seen', {})
        if isinstance(marks, list):
            marks = dict.fromkeys(marks)
        for key, mark in marks.items():
            if seen.setdefault(key, mark) != mark:
                seen[key] = None  # 同号矛盾不可由后续缺失或改回原报消除
        for uid, mark in saved.get('failures', saved.get('pending', {})).items():
            failures.setdefault(uid, mark)
    return seen, failures


def check_exhaustion(db, operation, prior, context, failure, proofs, completions, marks):
    seen, failures = run_history(db, operation)
    legacy = None
    if prior:
        # 旧账本可能只有信号摘要。无法还原时保留原来的核对入口。
        legacy = prior['signal'] if prior['proof'] is None else json.loads(prior['proof']).get('legacy')
    if legacy and any(digest([*context, uid]) == legacy for uid in [None, *proofs]):
        legacy = None

    # 只追加首次观察和首次矛盾。普通诊断、缺证、解除耗尽也保留事实。
    proof = dict(seen={k: v for k, v in marks.items() if k not in seen or seen[k] not in (None, v)},
                 failures={k: v for k, v in proofs.items() if k not in failures}, legacy=legacy)
    # 资格只取本轮可验证的接手。不能凭历史摘要补全本轮缺失的原证，
    # 也不能让较晚的矛盾运行遮住另一次独立接手，导致删掉它反而放行。
    conflict = bool(legacy) or any(proofs.get(uid) != mark for uid, mark in failures.items())
    if completions and not any(seen.get(key, marks[key]) == marks[key] for key in completions):
        conflict = True
    signal = [*context, failure]
    if failure or conflict:
        signal.extend([{**proofs, **failures}, conflict])
    return conflict, proof, digest(signal)


def observe(read, scope, project, flow, card, now, db, task=None):
    uid, stage = card['id'], card['status']
    ws = scope['workspace']
    if not eligible(card, scope):
        return None
    runs = read('issue', 'runs', uid)
    # 只有事件委派给本席的这一轮可以在原卡上核对，其余活动 Run 一律让行。
    runs = [r for r in runs if not (task and r['id'] == task and r['status'] == 'running'
            and r['agent_id'] == scope['manager'] and r['issue_id'] == uid and r['workspace_id'] == ws)]
    if any(r['status'] not in FINISHED or r['workspace_id'] != ws or r['issue_id'] != uid for r in runs):
        return None
    wakes = read('issue', 'wakeup', 'list', uid)
    if any(w.get('enabled') is not False or w.get('paused_reason') for w in wakes):
        return None
    row = read('issue', 'get', uid)
    check(all(row.get(k) == card.get(k) for k in FIELDS.split(',')) and row['project_id'] == project['id'],
          '工单快照漂移')
    if any(k == 'kit_external_wait' or k.startswith(('kit_external_wait.', 'kit_wait.')) for k in row['metadata']):
        # 未升级的操作包无法核对历史等待。显式报冲突，不能据此忽略或释放。
        if not wait_pending:
            raise ValueError('操作包缺等待核对入口')
        if wait_pending(read, row, runs):
            return None
    history = read('issue', 'timeline', uid, '--action', 'created,status_changed,description_updated')
    moves = [e for e in history if e['action'] == 'status_changed']
    if moves:
        anchor = moves[-1]
        check(anchor['details']['to'] == stage, '状态与轨迹不一致')
    else:
        anchor, = [e for e in history if e['action'] == 'created']
    entered = epoch(anchor['created_at'])
    progress = max([entered] + [epoch(e['created_at']) for e in history if e['action'] == 'description_updated'])
    check(progress <= now, '记录时间在未来')
    last_edit = max((epoch(a['created_at']) for a in history if a['action'] == 'description_updated'), default=0)
    bounce = sum(e['details'].get('from') == 'in_review' and e['details'].get('to') == 'in_progress'
                 for e in moves if epoch(e['created_at']) >= last_edit) >= 2
    target = owner(project, flow, stage)
    if target != row['assignee_id'] or target == scope['manager']:
        target = None
    failure, proofs, completions = exhausted_run(runs, anchor, target, now)
    binding = [ws, project['id'], uid, stage, anchor['id']]
    operation = digest(binding)
    if scope.get('pilot_binding'):
        check(scope['only'] == uid and scope['pilot_binding'] == dict(operation=operation, owner=target,
              flow=digest([flow['id'], flow['steps']])), '首卡绑定变化，停止重审')
    members, member_update = member_signal(read, uid, entered)
    context = [binding, row['description_revision'], row['title'], row['properties'], target, members]
    prior = last(db, operation)
    marks = run_marks(runs)
    conflict, proof, signal = check_exhaustion(db, operation, prior, context, failure, proofs, completions, marks)
    # operation 与机器人评论、重评批次、设备和修订无关。换版只重审，不重发。
    obs = dict(issue=uid, project=project['id'], stage=stage, owner=target, entered=entered, progress=progress,
               exhausted=bool(failure) or conflict, exhaustion_conflict=conflict, repeated=bounce,
               updated=member_update or progress > entered, signal=signal, operation=operation,
               revision=row['revision'], description_revision=row['description_revision'],
               snapshot=digest([signal, row['revision'], flow['id'], flow['steps'], row['metadata'], proofs, completions,
                                marks, sorted(w['id'] for w in wakes)]))
    return obs, prior, proof


def reason(obs, prior, policy, now, source):
    if prior:
        check(now >= prior['reviewed'], '重评时钟倒退')
        if prior['signal'] != obs['signal']:
            return 'changed'
        if now >= prior['reviewed'] + policy['period_hours'] * 3600:
            return 'periodic'
        return None
    if source == 'event' and obs['updated']:
        return 'new_evidence'
    if obs['exhausted']:
        return 'retry_exhausted'
    if obs['repeated']:
        return 'repeated_return'
    if now >= obs['progress'] + policy['hours'][obs['stage']] * 3600:
        return 'stalled'
    return None


def ledger(path):
    check(not path.is_symlink() and (not path.exists() or
          (path.is_file() and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077)),
          '重评账本必须私有')
    db = sqlite3.connect(path, timeout=5)
    return initialize(db)


def initialize(db):
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE IF NOT EXISTS reviews (operation TEXT, batch TEXT, signal TEXT, snapshot TEXT, '
               'reviewed INTEGER, result TEXT, evidence TEXT, PRIMARY KEY(operation,batch))')
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_return ON reviews(operation) WHERE result='reserved'")
    db.execute('CREATE TABLE IF NOT EXISTS review_exhaustions (operation TEXT, batch TEXT, proof TEXT NOT NULL, '
               'PRIMARY KEY(operation,batch))')
    return db


def last(db, op):
    return db.execute('SELECT r.*, e.proof FROM reviews r LEFT JOIN review_exhaustions e USING(operation,batch) '
                      'WHERE r.operation=? ORDER BY r.rowid DESC LIMIT 1', (op,)).fetchone()


def reserved(db, op):
    return bool(db.execute("SELECT 1 FROM reviews WHERE operation=? AND result='reserved'", (op,)).fetchone())


def scan(read, scope, db, now, source, event=None, task=None):
    validate(scope['policy'])
    check(source in ('schedule', 'event') and bool(event) == (source == 'event'), '重评来源不符')
    routes = projects(read, scope)
    selected = event or scope['only']
    if selected:
        allowed = selected not in scope['excluded'] and (not scope['only'] or selected == scope['only'])
        stream = [read('issue', 'get', selected)] if allowed else []
    else:
        stream = cards(read, scope, routes)
    batch = dict(batch=uuid4().hex, source=source, observed=now, candidates=[], conflicts=[], dispatch=False)
    for card in stream:
        uid = card['id']
        if card['workspace_id'] != scope['workspace'] or card.get('project_id') not in routes:
            continue
        try:
            state = observe(read, scope, *routes[card['project_id']], card, now, db, task if event else None)
            if not state:
                continue
            obs, prior, _ = state
            why = reason(obs, prior, scope['policy'], now, source)
            if why:
                batch['candidates'].append(dict(**obs, reason=why, previous=prior['batch'] if prior else None,
                    reviewed=prior['reviewed'] if prior else None, reserved=reserved(db, obs['operation'])))
        except (ValueError, TypeError, KeyError, IndexError, subprocess.SubprocessError):
            batch['conflicts'].append(uid)
    return batch


def record(read, scope, db, now, batch, review, sources):
    """最后复查并登记一轮。reserved 仅交出一个请求号，不修改 Cloud，也不证明获准派发。"""
    from decision import authority, current_sources
    obs, = [x for x in batch['candidates'] if x['issue'] == review['issue']]
    check(0 <= now - batch['observed'] <= 3600 and review['batch'] == batch['batch'], '重评批次已过期')
    result = review['result']
    check(result in ('hold', 'diagnosis', 'reserved') and review['evidence'] and review['difference'],
          '重审缺判断、依据或差异')
    uid = obs['issue']
    current = read('issue', 'get', uid)
    state = observe(read, scope, *projects(read, scope)[obs['project']], current, now, db,
                    batch.get('task') if batch['source'] == 'event' else None)
    check(state, '原卡、等待、项目绑定或执行已变化')
    latest, observed_prior, proof = state
    check(all(obs[k] == v for k, v in latest.items()), '原卡、等待、项目绑定或执行已变化')
    check(not latest['exhaustion_conflict'] or result == 'diagnosis', '原耗尽证据缺失或冲突，只能诊断')
    if result == 'reserved':
        decision = review['decision']
        # authority 按产物筛选审批。先在筛选前核实本阶段的产物边界，避免漏项绕过待审原件。
        applicable = [item for row in current_sources(sources) for item in row['decisions']
                      if item['version'] == obs['snapshot'] and item['scope'] == decision['scope']
                      and 'artifact' in item]
        artifact = decision.get('artifact')
        check(not applicable or (isinstance(artifact, str) and artifact.strip()
              and all(item['artifact'] == artifact for item in applicable)),
              '同版产物缺失、错配或存在多个待核范围，只能诊断')
        auth = authority(decision, sources)
        check(obs['owner'] and obs['stage'] != 'blocked' and not obs['exhausted']
              and decision['issue'] == uid and decision['version'] == obs['snapshot']
              and decision['scope'] in ('proposal', 'implement') and auth['authorized']
              and not any(auth[k] for k in ('human_stop', 'restriction', 'prerequisite', 'recheck_sources',
                                              'revision_source'))
              and review['exclusive_evidence'] and review['pending_effects'] is False,
              '授权、原阶段、实际独占或副作用未核实，只能诊断')
        agent = read('agent', 'get', obs['owner'])
        check(agent['id'] == obs['owner'] and agent['workspace_id'] == scope['workspace']
              and not agent.get('archived_at') and agent.get('runtime_bound') and agent['status'] != 'disabled'
              and any(s['name'] == 'feipi-multica-operations' and s['enabled'] for s in agent['skills']),
              '接手席不可用')
    with db:
        db.execute('BEGIN IMMEDIATE')
        prior = last(db, obs['operation'])
        check(prior == observed_prior and (prior['batch'] if prior else None) == obs['previous']
              and reason(obs, prior, scope['policy'], batch['observed'], batch['source']) == obs['reason'],
              '已有其他批次处理，重新核实')
        check(result != 'reserved' or not reserved(db, obs['operation']), '旧请求只查回，禁止重放')
        db.execute('INSERT INTO reviews VALUES (?,?,?,?,?,?,?)',
                   (obs['operation'], batch['batch'], obs['signal'], obs['snapshot'], now, result,
                    digest([review, sources])))
        db.execute('INSERT INTO review_exhaustions VALUES (?,?,?)',
                   (obs['operation'], batch['batch'], json.dumps(proof, sort_keys=True)))
    return dict(batch=batch['batch'], issue=uid, result=result, operation=obs['operation'],
                owner=obs['owner'], snapshot=obs['snapshot'], dispatch=False)


def private(path):
    check(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
          and not path.stat().st_mode & 0o077, '原件或重审文件必须私有')
    return json.loads(path.read_text(encoding='utf-8'))


def schedule_time(value):
    check(isinstance(value, str), '缺少调度时间')
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    check(stamp.tzinfo is not None, '调度时间缺少时区')
    return stamp.astimezone(timezone.utc)


def first_due(spec, created):
    """仅处理本包声明的香港每日定时。恰逢窗口创建时从次日开始。"""
    check(spec == DAILY_TRIGGER, '仅支持声明的香港时间每日 09:00')
    try:
        local = schedule_time(created).astimezone(ZoneInfo(spec['timezone']))
        due = local.replace(hour=9, minute=0, second=0, microsecond=0)
        if due <= local:
            due += timedelta(days=1)
        return due.astimezone(timezone.utc)
    except (ZoneInfoNotFoundError, OverflowError) as exc:
        raise ValueError('无法核实首次计划时间') from exc


def check_schedule(read, scope):
    spec = scope['schedule']
    rows = read('autopilot', 'list')
    check(len(rows['autopilots']) == rows['total'], '调度清单不完整')
    row, = [r for r in rows['autopilots'] if r['title'] == spec['title']
            or (not r.get('project_id') and r['assignee_id'] == scope['manager'])]
    detail = read('autopilot', 'get', row['id'])
    plan = detail['autopilot']
    trigger, = detail['triggers']
    check(plan['id'] == row['id'] and plan['title'] == spec['title']
          and plan['workspace_id'] == scope['workspace'] and plan['assignee_type'] == 'agent'
          and plan['assignee_id'] == scope['manager'] and plan['execution_mode'] == 'run_only'
          and not plan.get('project_id') and not plan.get('subscribers')
          and plan['status'] == row['status'] == 'active'
          and plan['description'] == spec['instructions'] + '\n' + json.dumps(scope, ensure_ascii=False, sort_keys=True)
          and trigger['enabled'] is True and all(trigger[k] == v for k, v in spec['trigger'].items()),
          '调度已暂停或范围已变，禁止接回')
    first = first_due(spec['trigger'], trigger.get('created_at'))
    check('last_fired_at' in trigger, '缺少首次触发证据')
    if trigger['last_fired_at'] is None:
        check(schedule_time(trigger.get('next_run_at')) == first, '首次计划时间与声明不符')
    else:
        # 已运行后下次时间会前移，不得把它当作首次时间。
        check(schedule_time(trigger['last_fired_at']) >= first, '触发早于首个计划窗口')


def main():
    global wait_pending
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('scope', type=Path)
    parser.add_argument('--operations', required=True, type=Path, help='工作区已挂载的平台操作包根')
    parser.add_argument('--event', help='原生事件涉及的单卡 UUID')
    parser.add_argument('--record', nargs=2, type=Path, metavar=('批次', '判断'))
    parser.add_argument('--sources', type=Path)
    args = parser.parse_args()
    check(os.environ.get('MULTICA_CLI_PATH'), '缺少任务注入的 CLI')
    check(args.operations.name == 'feipi-multica-operations' and
          (args.operations / 'SKILL.md').is_file(), '需要已核实的工作区操作包')
    sys.path.insert(0, str(args.operations.resolve() / 'scripts'))
    from delivery import client
    try:
        from wait_history import pending as wait_pending
    except ModuleNotFoundError:
        wait_pending = None
    from project import task_identity
    os.umask(0o077)
    scope = private(args.scope)
    ws, actor, task = task_identity()
    manager = client('agent', 'get', actor)
    check(ws == scope['workspace'] == manager['workspace_id'] == client('workspace', 'get')['id']
          and actor == scope['manager'] == manager['id'] and task and manager['runtime_id'] == scope['runtime']
          and manager['description'].rstrip().endswith(scope['marker'])
          and scope['marker'].startswith('[workbench agent key: ' + ROLE + ' version: ')
          and scope['excluded'] and (scope['only'] or scope['pilot_receipt']), '需求席、运行环境或范围不符')
    check(manager['permission_mode'] == manager['visibility'] == 'private' and manager['runtime_bound']
          and manager['runtime_mode'] == 'local'
          and not manager.get('invocation_targets') and manager['status'] != 'disabled'
          and not manager.get('archived_at') and digest(manager['instructions']) == scope['instructions_digest']
          and sorted(s['name'] for s in manager['skills'] if s['enabled']) == scope['skills']
          and sha256(Path(__file__).read_bytes()).hexdigest() == scope['engine_digest'], '需求席配置或包已变化')
    check_schedule(client, scope)
    root = Path.home() / '.local/state/multica/cloud/reassessment'
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    check(not root.is_symlink() and root.stat().st_uid == os.getuid() and not root.stat().st_mode & 0o077,
          '重评记录目录不可用')
    db = ledger(root / (ws + '.sqlite3'))
    try:
        now = int(time.time())
        if args.record:
            batch, review = map(private, args.record)
            check(batch['task'] == task and batch['scope'] == digest(scope), '不是本轮重评')
            result = record(client, scope, db, now, batch, review, private(args.sources) if args.sources else [])
        else:
            result = scan(client, scope, db, now, 'event' if args.event else 'schedule', args.event, task)
            result.update(task=task, scope=digest(scope))
        print(json.dumps(result, ensure_ascii=False))
    finally:
        db.close()


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
        sys.exit('重评未完成，请核对原请求。' + (str(exc) if isinstance(exc, ValueError) else type(exc).__name__))
