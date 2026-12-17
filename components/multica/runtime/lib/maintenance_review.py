"""原帖撤回等待后，验证触发来源并隔离两次运行的本地验收。"""
from datetime import datetime
from uuid import uuid4

from lib.bindings import require
from lib.cli import CommandError
from lib.maintenance_recovery import DECISIONS, fingerprint, replay_links, review_key


def check_ids(record):
    checks = record['checks']
    require(isinstance(checks, list) and checks and all(DECISIONS['text'](item) for item in checks),
            '重验需要非空检查回执标识列表')
    return [fingerprint(item.strip()) for item in checks]


def card_key(card):
    # 评论会更新原卡修订和活动时间，其他字段必须与提交验收时一致。
    return fingerprint({k: v for k, v in card.items() if k not in ('revision', 'updated_at', 'last_activity_at')})


def submission_key(run):
    # 成员资料中显示名称等展示字段会变化。归属只认原生 UUID 和触发依据。
    attr = dict(run.get('attribution') or {})
    for key in ('initiator', 'originator'):
        if key in attr:
            member = attr[key] or {}
            attr[key] = {'id': member['id']} if 'id' in member else {}
    keys = ('id', 'agent_id', 'workspace_id', 'issue_id', 'kind', 'attempt', 'created_at',
            'trigger', 'trigger_comment_id', 'trigger_thread_id', 'trigger_comment_revision',
            'trigger_author_type', 'wakeup_id', 'wakeup_system_rule', 'wakeup_joined',
            'autopilot_id', 'autopilot_run_id', 'coalesced_comment_ids')
    # check_trigger 只在字段缺省时使用默认值，显式空值必须保留。
    return fingerprint([{k: run[k] for k in keys if k in run}, attr, replay_links(run)])


def review_receipt(record, run, binding, sources, retain, card, comments, submission):
    receipt = dict(run=run, binding=binding, artifact=review_key(record))
    if (not retain or not isinstance(record['checks'], list)
            or not all(DECISIONS['text'](item) for item in record['checks'])):
        return receipt
    requests = DECISIONS['pending_reviews'](record, sources)
    if len(requests) != 1 or requests[0]['kind'] != 'user':
        return receipt
    root = requests[0]['ref']
    original = next(s for s in sources if s['ref'] == root)
    if (len(original['decisions']) != 1 or root not in comments
            or comments[root].get('parent_id') or comments[root].get('deleted_at')):
        return receipt
    # 仅允许原等待移入历史。权限、其他决定和原帖内容必须保持不变。
    historical = dict(original, decisions=[], history=original.get('history', []) + original['decisions'])
    receipt['hold'] = dict(root=root, revision=original['revision'], member=record['decider'],
                           submitted=card.get('updated_at'), card=card_key(card), submission=submission,
                           description=record['description'], authority=record['authority'],
                           others=fingerprint([s for s in sources if s['ref'] != root]),
                           historical=fingerprint(historical),
                           checks=check_ids(record))
    return receipt


def instant(value):
    try:
        timestamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except (AttributeError, TypeError, ValueError) as exc:
        raise CommandError('无法确认原卡事件时间') from exc
    require(timestamp.tzinfo, '缺少原卡事件时区')
    return timestamp


def check_trigger(run, reply, hold):
    root, member = hold['root'], hold['member']
    ref = reply['id']
    require(not replay_links(run) and run.get('attempt', 1) == 1, '重试或重跑不能作为新的撤回事件')
    require(run.get('trigger_comment_id') == ref and run.get('kind') == 'comment'
            and run.get('trigger', 'comment') == 'comment' and run.get('trigger_thread_id', root) == root
            and run.get('trigger_author_type', 'member') == 'member'
            and run.get('trigger_comment_revision', 1) == reply['revision']
            and not any(run.get(k) for k in ('wakeup_id', 'wakeup_system_rule', 'wakeup_joined',
                                             'autopilot_id', 'autopilot_run_id', 'coalesced_comment_ids')),
            '须由原帖的新答复单独触发，禁止跨入口续接')
    require(instant(hold['submitted']) < instant(reply.get('created_at')) <= instant(run.get('created_at')),
            '撤回答复不在本次验收和触发时间内')
    attr = run.get('attribution') or {}
    evidence = attr.get('evidence') or {}
    require(attr.get('precise') is True and attr.get('source') == 'direct_human'
            and evidence.get('kind') == 'comment' and evidence.get('ref_id') == ref
            and (attr.get('initiator') or {}).get('id') == member
            and (attr.get('originator') or {}).get('id', member) == member
            and not attr.get('delegated_from_task_id') and not attr.get('rule_version_id'), '原运行触发归属不符')


def withdraws(decision, original, record):
    # 单事项原帖允许直接撤回。显式给出事项、原帖或修订时，必须全部相符。
    question = original['history'][-1].get('question')
    revision = decision.get('review_revision', original['revision'])
    return (decision['action'] == 'withdraw' and decision['scope'] == record['scope']
            and decision['version'] == record['version']
            and decision.get('artifact', record['artifact']) == record['artifact']
            and decision.get('review_ref', original['ref']) == original['ref']
            and type(revision) is int and revision == original['revision']
            and decision.get('question', question) == question
            and ('questions' not in decision or (question and decision['questions'] == [question])))


def recheck(record, receipt, run, sources, comments, card):
    """返回待保存的私有回执及本次结果。跨运行首轮不产生任何平台写入。"""
    tied = record['binding']
    prior = receipt['binding']
    same = receipt['run'] == run['id']
    require(receipt['artifact'] == review_key(record) and dict(prior, revision=tied['revision']) == tied
            and tied['revision'] - prior['revision'] in (0, 1)
            and not receipt.get('sending'), '验收阶段、产物、修订变化或换列结果未知，查回原卡，禁止重发')
    if same and tied == prior and 'hold' not in receipt:
        return None, None
    hold = receipt.get('hold')
    require(hold and hold['member'] == record['decider'] and hold['authority'] == record['authority']
            and hold['description'] == record['description'], '缺少同版原帖等待凭据，不能沿用旧验收')
    require(hold.get('card') == card_key(card), '验收期间原卡其他字段变化，须重新核对')
    if same:
        require('pending' not in receipt and hold.get('submission') == submission_key(run),
                '原运行归属变化或已经转交新运行')
    root, member = hold['root'], hold['member']
    original = comments.get(root)
    require(original and original['author_id'] == member and not original.get('deleted_at')
            and not original.get('parent_id'), '原验收帖已失效')
    if same and original['revision'] == hold['revision'] + 1:
        require(fingerprint([s for s in sources if s['ref'] != root]) == hold['others'], '撤回期间其他来源变化')
        return dict(receipt, sending=True), None

    rows = {s['ref']: s for s in sources}
    require(fingerprint(rows[root]) == hold['historical'], '未核实原帖等待已撤回')
    replies = [(row, decision) for row in sources
               if row.get('author_id') == member and not row['decisions']
               and comments.get(row['ref'], {}).get('parent_id') == root
               for decision in row.get('history', [])
               if withdraws(decision, rows[root], record)]
    require(len(replies) == 1, '须核实唯一的原帖撤回答复')
    row, withdrawal = replies[0]
    reply = comments[row['ref']]
    others = [s for s in sources if s['ref'] not in (root, row['ref'])]
    linked = any(DECISIONS['matches'](item, row, withdrawal, 'user') for item in record['origins'])
    require(reply['revision'] == 1 and not reply.get('deleted_at')
            and fingerprint(others) == hold['others'] and linked,
            '撤回原件、交接或其他来源不符')
    if same:
        return dict(receipt, sending=True), None

    check_trigger(run, reply, hold)
    event = fingerprint([submission_key(run), tied, reply['created_at'],
                         {k: v for k, v in row.items() if k != 'recheck'}])
    pending = receipt.get('pending')
    if not pending:
        require('recheck' not in row, '先复查撤回来源，禁止预填验收')
        pending = dict(event=event, ticket=uuid4().hex, checks=check_ids(record))
        receipt = dict(receipt, pending=pending)
    require(pending['event'] == event, '撤回事件已由另一运行接手或修订已变化')
    proof = row.get('recheck')
    if proof is None:
        return receipt, dict(reason='recheck_required', target=None, binding=tied, ticket=pending['ticket'])
    previous = set(hold['checks']) | set(pending['checks'])
    require(proof == dict(ticket=pending['ticket'], checks=record['checks'])
            and previous.isdisjoint(check_ids(record)),
            '须在当前运行重验交付物，禁止复用旧验收')
    return dict(receipt, sending=True), None
