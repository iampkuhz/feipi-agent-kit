"""维护 v2 的原卡判断与异常对账。只返回建议，不从巡检提交派发。"""
from datetime import datetime
from hashlib import sha256
import json
import sqlite3

ACTIVE = {'queued', 'dispatched', 'running', 'waiting_local_directory', 'pending', 'retrying'}
TERMINAL = {'done', 'cancelled'}
WATCH = ('todo', 'in_progress', 'in_review', 'blocked')
DELAYS = (900, 3600)
MAX_RETURNS = 2


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def binding(card, lead):
    return {**{k: card[k] for k in ('workspace_id', 'project_id', 'id', 'revision', 'status')},
            'owner': lead}


def outcome(reason, target=None, **details):
    return dict(reason=reason, target=target, **details)


def verified(record):
    return (record.get('verified') is True and bool(record.get('artifact'))
            and bool(record.get('checks')) and record.get('gates_passed') is True)


def review(record, version):
    decision = record.get('decision') or {}
    reason = record.get('review_for')
    if (reason not in ('implementation', 'acceptance', 'changes')
            or not record.get('decider') or decision.get('member') != record['decider']
            or decision.get('actor_type') != 'member' or not decision.get('comment_id')
            or not record.get('artifact') or decision.get('artifact') != record['artifact']
            or decision.get('version') != version or decision.get('current') is not True):
        return outcome('await_decision')
    action = decision.get('action')
    if (action == 'accept' and reason == 'acceptance' and record['scope'] == 'implement'
            and verified(record)):
        return outcome('accepted', 'done')
    if (action == 'implement' and reason == 'implementation' and record['scope'] == 'proposal'
            and decision.get('scope')):
        return outcome('new_scope', 'in_progress', scope=decision['scope'])
    if action == 'revise' and str(decision.get('reason') or '').strip():
        count = record.get('returns')
        if type(count) is not int or count < 0 or count >= MAX_RETURNS:
            return outcome('review_limit')
        return outcome('revise', 'in_progress', returns=count + 1, scope=record['scope'])
    return outcome('await_decision')


def resume(record, version):
    wait = record.get('wait') or {}
    event = record.get('event') or {}
    origin = wait.get('stage')
    if (origin not in ('todo', 'in_progress', 'in_review') or wait.get('kind') not in
            ('dependency', 'once', 'reply') or wait.get('owner') != record['binding']['owner']
            or wait.get('version') != version or wait.get('entries') != 1
            or not all(wait.get(k) for k in ('missing', 'evidence', 'condition', 'source', 'on_expiry'))):
        return outcome('invalid_wait')
    if (not event or any(event.get(k) != wait[k] for k in ('source', 'version', 'condition', 'kind'))
            or event.get('current') is not True or event.get('delivered') is not True
            or event.get('evidence') != wait['evidence'] or event.get('cancelled') is not False
            or (wait['kind'] == 'dependency' and event.get('state') != 'done')):
        return outcome('await_evidence')
    return outcome('resume', 'in_progress' if origin == 'todo' else origin)


def reconcile(card, lead, runs, intent, version):
    """只按已保存的派发意图归因。普通 CLI 没有操作标记时保留未知结果。"""
    if (intent.get('version') != version or not intent.get('key')
            or type(intent.get('prepared_at')) is not int):
        return outcome('receipt_unconfirmed')
    matches = []
    for run in runs:
        attribution = run.get('attribution') or {}
        evidence = attribution.get('evidence') or {}
        if (run.get('agent_id') != lead or run.get('kind') != 'direct'
                or run.get('attempt') != 1 or run.get('rerun_of_task_id') or run.get('retry_of_task_id')
                or run.get('handoff_note') != intent['key'] or attribution.get('precise') is not True
                or evidence.get('kind') != 'issue_assignment' or evidence.get('ref_id') != card['id']):
            continue
        created = datetime.fromisoformat(run['created_at'].replace('Z', '+00:00'))
        if created.tzinfo and created.timestamp() >= intent['prepared_at']:
            matches.append(run['id'])
    if len(matches) != 1:
        return outcome('receipt_conflict' if matches else 'receipt_unconfirmed')
    return outcome('recovered_receipt', run_id=matches[0],
                   operation=fingerprint([version, intent['key']]))


def failure(runs, record, now):
    # 只有权威拒绝才可累计业务尝试。普通评论、扫描或重启不能重置次数。
    receipt = record.get('receipt') or {}
    if not receipt.get('key') or receipt.get('version') != record['version']:
        return outcome('failed_unconfirmed')
    matches = [r for r in runs if r.get('id') == receipt.get('run_id')]
    if (len(matches) != 1 or matches[0]['id'] != runs[0]['id']
            or matches[0].get('agent_id') != record['binding']['owner']):
        return outcome('receipt_conflict')
    if (receipt.get('result') != 'not_applied' or receipt.get('transient') is not True
            or receipt.get('platform_retry') is not False):
        return outcome('failed_unconfirmed')
    attempt, failed_at = receipt.get('attempt'), receipt.get('failed_at')
    if (type(attempt) is not int or attempt < 1 or type(failed_at) is not int
            or failed_at > now or failed_at < 0):
        return outcome('failed_unconfirmed')
    if attempt > len(DELAYS):
        return outcome('exhausted')
    due = failed_at + DELAYS[attempt - 1]
    return outcome('backoff' if now < due else 'retry_requires_atomic_dispatch', due=due)


def evaluate(card, lead, runs, wakes, record, now, current_run=None):
    """调用方已核定项目、流程和受信证据。仅当前唯一 Run 能得到换列建议。"""
    status = card['status']
    if status == 'backlog' or status in TERMINAL:
        return outcome('stop')
    if (status not in WATCH or not lead or card.get('assignee_type') != 'agent'
            or card.get('assignee_id') != lead):
        return outcome('wrong_owner')
    if any(r.get('issue_id') != card['id'] or r.get('workspace_id') != card['workspace_id']
           or not r.get('id') for r in runs):
        return outcome('foreign_run')
    active = [r for r in runs if r['status'] in ACTIVE]
    if current_run:
        if (len(active) != 1 or active[0]['id'] != current_run or active[0]['status'] != 'running'
                or active[0]['agent_id'] != lead):
            return outcome('stale_run')
    elif active:
        return outcome('occupied')
    if any(r['status'] not in ACTIVE | {'completed', 'failed', 'cancelled', 'succeeded'} for r in runs):
        return outcome('unknown_run')
    if record and record.get('binding') != binding(card, lead):
        return outcome('stale_record')
    wait = record.get('wait') or {}
    if wait and (type(wait.get('expires')) is not int or now >= wait['expires']
                 or (record.get('event') or {}).get('timeout')):
        return outcome('expired')
    if (record.get('retry_pending') is True or card.get('blocked_count') != 0
            or any(w.get('enabled') is not False for w in wakes)):
        return outcome('waiting')
    version = record.get('version')
    trusted = (record.get('authorized') is True and version and record.get('scope')
               and record.get('authority') and record.get('retry_pending') is False)
    if trusted and record.get('intent'):
        return reconcile(card, lead, runs, record['intent'], version)
    if record.get('receipt') and current_run and record['receipt'].get('result') != 'resolved':
        return outcome('check_prior_effects')
    if status == 'in_review':
        if not trusted or wait:
            return outcome('await_decision')
        result = review(record, version)
    elif trusted and (status == 'blocked' or wait):
        if status != 'blocked' and (wait.get('stage') != status or wait.get('kind') != 'dependency'):
            return outcome('invalid_wait')
        result = resume(record, version)
    elif not trusted:
        reason = 'missing_takeover' if status == 'todo' else 'interrupted'
        if status == 'blocked':
            reason = 'check_recovery'
        elif runs and runs[0]['status'] == 'failed':
            reason = 'failed_unconfirmed'
        return outcome('authorization_required' if current_run else reason)
    elif not current_run and runs and runs[0]['status'] == 'failed':
        return failure(runs, record, now)
    elif status == 'todo':
        result = outcome('start', 'in_progress') if current_run else outcome('missing_takeover')
    elif record.get('artifact') and record.get('checks') and record.get('verified') is True:
        if (verified(record) and record.get('scope') == 'implement' and record.get('risk') == 'low'
                and record.get('automatic') is True and record.get('human_stop') is False
                and record.get('independent') is False):
            result = outcome('verified', 'done')
        else:
            purpose = 'implementation' if record.get('scope') == 'proposal' else 'acceptance'
            result = outcome('review', 'in_review', review_for=purpose)
    else:
        return outcome('continue' if current_run else 'interrupted')
    if not current_run and result.get('target'):
        reason = {'resume': 'missed_resume', 'review': 'delivered_stalled',
                  'verified': 'delivered_stalled'}.get(result['reason'], 'decision_stalled')
        return outcome(reason)
    return result


def changed(path, workspace, pid, observations):
    """完整一轮读完才提交。两个并发读者只有一个登记相同的异常，永不占用 Cloud 执行槽。"""
    db = sqlite3.connect(path, timeout=10)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS seen (scope TEXT, issue TEXT, value TEXT, '
                   'PRIMARY KEY(scope, issue))')
        db.execute('CREATE TABLE IF NOT EXISTS receipts (scope TEXT, issue TEXT, operation TEXT, '
                   'run TEXT, PRIMARY KEY(scope, issue, operation))')
        scope = fingerprint([workspace, pid])
        db.execute('BEGIN IMMEDIATE')
        previous = dict(db.execute('SELECT issue,value FROM seen WHERE scope=?', (scope,)))
        result = []
        for card, finding in observations:
            key = card['id']
            if finding.get('operation'):
                args = (scope, key, finding['operation'])
                db.execute('INSERT OR IGNORE INTO receipts VALUES(?,?,?,?)', (*args, finding['run_id']))
                saved = db.execute('SELECT run FROM receipts WHERE scope=? AND issue=? AND operation=?',
                                   args).fetchone()[0]
                if saved != finding['run_id']:
                    finding = outcome('receipt_conflict')
            digest = fingerprint([card['revision'], finding])
            if finding['reason'] in ('stop', 'occupied', 'await_decision', 'waiting'):
                continue
            if previous.get(key) != digest:
                result.append({'issue': key, **finding})
            db.execute('INSERT OR REPLACE INTO seen VALUES(?,?,?)', (scope, key, digest))
            previous.pop(key, None)
        db.executemany('DELETE FROM seen WHERE scope=? AND issue=?', [(scope, k) for k in previous])
        db.commit()
        return result
    finally:
        db.close()
