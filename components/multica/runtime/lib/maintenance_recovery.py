"""General 的原卡判断与异常对账。只返回建议，不从巡检提交派发。"""
from datetime import datetime
from hashlib import sha256
import json
from runpy import run_path
import sqlite3

from lib.config import CONFIG, load_json

# 维护命令使用同一已验提交内的工作区技能，不读取个人安装副本。
SKILL = CONFIG.parents[3] / load_json(CONFIG / 'workspace-skills.json')['feipi-multica-operations']
DECISIONS = run_path(str(SKILL / 'scripts/decision.py'))
WAIT_HISTORY = run_path(str(SKILL / 'scripts/wait_history.py'))
LEGACY_REGISTRATION = run_path(str(SKILL / 'scripts/wait_legacy.py'),
                               init_globals={'CommandError': ValueError})['registration']

ACTIVE = {'queued', 'dispatched', 'running', 'waiting_local_directory', 'pending', 'retrying'}
TERMINAL = {'done', 'cancelled'}
WATCH = ('todo', 'in_progress', 'in_review', 'blocked')
RECOVERY = load_json(CONFIG / 'recovery-policy.json')
WAKE = load_json(SKILL / 'assets/wakeup-policies.json')
DELAYS = tuple(RECOVERY['retry_delays_seconds'])
MAX_RETURNS = RECOVERY['max_returns']
if (RECOVERY['dispatch'] is not False or type(MAX_RETURNS) is not int or MAX_RETURNS < 1
        or not DELAYS or any(type(x) is not int or x <= 0 for x in DELAYS)
        or WAKE['checks'] != dict(mode='once', until='done', timeout='wake')
        or WAKE['reply'] != 'member_comment' or WAKE['dependency'] != 'native'
        or WAKE['external'] != dict(mode='once', kind='at')):
    raise ValueError('恢复策略不可用，禁止扩大派发范围')


def reassessment():
    """按调用装载同一份已分发筛选器。旧的 General 本机巡检仍保持只读。"""
    packages = load_json(CONFIG / 'workspace-skills.json')
    package = CONFIG.parents[3] / packages['feipi-multica-manage-requirements']
    engine = run_path(str(package / 'scripts/reassess.py'), init_globals={'wait_pending': WAIT_HISTORY['pending']})
    engine['validate'](RECOVERY['reassessment'])
    return engine


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def binding(card, lead):
    return {**{k: card[k] for k in ('workspace_id', 'project_id', 'id', 'revision', 'status')},
            'owner': lead}


def review_key(record):
    tied = record['binding']
    return fingerprint([tied['workspace_id'], tied['project_id'], tied['id'], tied['owner'],
                        record['version'], record['scope'], record.get('artifact'), record.get('workflow')])


def registered_check(wakes, record):
    for wake in wakes:
        instruction = wake.get('instruction') or ''
        if 'General 自动检查 ' not in instruction:
            continue
        # 只忽略可区分的已停用旧阶段。无阶段标记的旧登记仍要求查回。
        tag = instruction.removeprefix('General 自动检查 [').partition('] ')[0]
        if len(tag) != 64 or any(c not in '0123456789abcdef' for c in tag) or f'[{tag}] ' not in instruction:
            return True
        if wake.get('enabled') is not False or f'[{review_key(record)}]' in instruction:
            return True
    return False


def outcome(reason, target=None, **details):
    return dict(reason=reason, target=target, **details)


def verified(record):
    return (record.get('verified') is True and bool(record.get('artifact'))
            and bool(record.get('checks')) and record.get('gates_passed') is True)


def implementation_limit(record, sources):
    if DECISIONS['source'](record, 'deny', 'implement', ('user', 'rule'), sources=sources):
        return outcome('uncovered_stage', completed=record['scope'])
    if DECISIONS['source'](record, 'prerequisite', 'implement', ('fact',), sources=sources):
        return outcome('check_prerequisite')


def finish(record, reason, sources):
    if not verified(record):
        return outcome('await_evidence')
    if record.get('independent') is not False and not DECISIONS['independent_passed'](
            record, record.get('review')):
        return outcome('independent_review', 'in_review', review_for='independent')
    if record.get('remaining'):
        next_stage = record['remaining'][0]
        if next_stage == 'implement' and DECISIONS['source'](record, 'authorize', 'implement', sources=sources):
            return implementation_limit(record, sources) or outcome(
                'continue_stage', 'in_progress', completed=record['scope'], scope=next_stage)
        return outcome('uncovered_stage', completed=record['scope'])
    if record['implementation_source']:
        return implementation_limit(record, sources) or outcome('check_next_stage')
    return outcome(reason, 'done')


def review_route(record, sources):
    # 交接列名不能改变已核实决定的含义，也不能增设人工等待。
    action = (record.get('decision') or {}).get('action')
    # 没有独立验收要求时，零散的 accept 不能替代自动验收、风险或原运行回执。
    if ((action != 'accept' or DECISIONS['reviews'](record, sources))
            and DECISIONS['decided'](record, action, sources)):
        return {'revise': 'changes', 'accept': 'acceptance', 'implement': 'implementation'}[action]
    if record['human_stop']:
        return 'acceptance'
    if record.get('check_source'):
        return 'checks'
    return 'local' if record.get('independent') is False else 'independent'


def review(record, now, sources):
    decision = record.get('decision') or {}
    reason = record['review_for']
    action = decision.get('action')
    event = record.get('event')
    if record.get('check_source') or event is not None:
        if not (event and record.get('check_source') and event.get('current') is True
                and event.get('timeout') is False and event.get('passed') is True
                and event.get('source') == record['check_source']
                and event.get('issue') == record['binding']['id']
                and event.get('artifact') == record.get('artifact')
                and event.get('version') == record['version']
                and type(event.get('expires')) is int and event['expires'] > now):
            return outcome('stale_check')
    if reason in ('checks', 'independent', 'local'):
        if (not verified(record) or record.get('automatic') is not True
                or record.get('risk') != 'low' or (reason == 'independent'
                and record.get('independent') is not True)):
            return outcome('await_checks')
        result = finish(record, 'verified', sources)
        return outcome('await_independent') if result['target'] == 'in_review' else result
    if not DECISIONS['decided'](record, action, sources):
        return outcome('await_decision')
    if action == 'accept':
        return finish(record, 'accepted', sources)
    if (action == 'implement' and record['scope'] == 'proposal' and decision.get('scope') == 'implement'
            and verified(record) and (record.get('independent') is False or
                                      DECISIONS['independent_passed'](record, record.get('review')))):
        return implementation_limit(record, sources) or outcome(
            'new_scope', 'in_progress', scope='implement', completed='proposal')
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
            or wait.get('version') != version or type(wait.get('entries')) is not int or wait['entries'] != 1
            or not all(wait.get(k) for k in ('missing', 'evidence', 'condition', 'source', 'on_expiry'))):
        return outcome('invalid_wait')
    if (not event or any(event.get(k) != wait[k] for k in ('source', 'version', 'condition', 'kind'))
            or event.get('current') is not True or event.get('delivered') is not True
            or event.get('evidence') != wait['evidence'] or event.get('cancelled') is not False
            or (wait['kind'] == 'dependency' and event.get('state') != 'done')):
        return outcome('await_evidence')
    return outcome('resume', origin)


def replay_links(run):
    # 原生重试会复制原触发评论和归属。兼容旧回执的顶层字段。
    return [(name, key, section[key]) for name, section in (('run', run), ('attribution', run.get('attribution') or {}))
            for key in ('retry_of_task_id', 'rerun_of_task_id') if section.get(key)]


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
                or run.get('attempt') != 1 or replay_links(run)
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


def evaluate(card, lead, runs, wakes, record, now, current_run=None, *, sources=()):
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
    auth = DECISIONS['authority'](record, sources)
    if auth['recheck_sources']:
        return outcome('check_sources')
    trusted = (record.get('authorized') is True and auth['authorized']
               and record.get('scope') in ('proposal', 'implement')
               and record.get('authority') == auth['authority'] and record.get('retry_pending') is False)
    if trusted and auth['prerequisite']:
        return outcome('check_prerequisite')
    record = {**record, 'human_stop': auth['human_stop'], 'implementation_source': auth['implementation_source']}
    if trusted and record.get('intent'):
        return reconcile(card, lead, runs, record['intent'], version)
    if record.get('receipt') and current_run and record['receipt'].get('result') != 'resolved':
        return outcome('check_prior_effects')
    if status == 'in_review':
        if not trusted or wait:
            return outcome('waiting' if wait else 'check_sources')
        record['review_for'] = review_route(record, sources)
        if auth['revision_source'] and record['review_for'] != 'changes':
            return outcome('check_revision')
        if registered_check(wakes, record) and not (record.get('check_source') and record.get('event')):
            return outcome('stale_check')
        result = review(record, now, sources)
        if result.get('target'):
            result['review_for'] = record['review_for']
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
        if record['human_stop'] and not DECISIONS['decided'](record, 'accept', sources):
            result = outcome('review', 'in_review', review_for='acceptance')
        elif record.get('independent') is not False:
            result = outcome('review', 'in_review', review_for='independent')
        elif verified(record) and not record.get('check_source'):
            result = outcome('review', 'in_review', review_for='local')
        else:
            result = outcome('review', 'in_review', review_for='checks')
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
