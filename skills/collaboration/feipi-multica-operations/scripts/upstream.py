"""拆分跨项目缺项，逐项核实生产者。仅原席能消费原等待，不能代验或结卡。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import decision
import wait
from wait import CommandError, fingerprint, require
from wait_legacy import one

MACHINE = ('implementation', 'evidence')
MARK = wait.SPLIT_MARK
DELIVERY = 'Kit delivery v1 '


def thread(uid, root):
    return wait.client('issue', 'comment', 'list', uid, '--thread', root, '--full')


def comments(card, sources, *, root_id=None):
    """读回清单中的成员原件，同时发现遗漏的评论和更正。不信任交接人的身份字段。"""
    uid = card['id']
    roots = wait.client('issue', 'comment', 'list', uid, '--roots-only', '--summary')
    rows, selected = [], []
    for root in roots:
        group = thread(uid, root['id'])
        require(len(group) == root['reply_count'] + 1 and all(c['issue_id'] == uid for c in group),
                '原线程数量或归属变化')
        rows.extend(group)
        if root['id'] == root_id:
            selected.extend(group)
    members = {r['id']: (r['author_id'], r['revision'], decision.digest(r['content']))
               for r in rows if r['author_type'] == 'member' and not r.get('deleted_at')}
    if card['creator_type'] == 'member':
        require(card['description_revision'] == 0, '正文修订作者需另核，禁止自动沿用创建人')
        members[uid] = (card['creator_id'], 0, decision.digest(card['description']))
    expected = {r['ref']: (r['author_id'], r['revision'], r['sha256']) for r in sources
                if r['author_type'] == 'member'}
    require(members and expected == members, '成员原件不全、已修订或归属不同')
    return rows if root_id is None else selected


def single_run(run, rows, *, sender=None, anchor=None, root_id=None):
    """核验实际投递。正常委派指回触发帖的发帖运行，重试和混合来源不得续做。"""
    attr = run.get('attribution') or {}
    other = (*wait.OTHER_TRIGGERS, 'wakeup_id', 'coalesced_comment_ids', 'supplement_comment_ids',
             'retry_of_task_id', 'rerun_of_task_id', 'rule_version_id', 'cancelled_by_comment_change')
    require(type(run.get('attempt')) is int and run['attempt'] == 1 and attr.get('precise') is True
            and not any(r.get(k) for r in (run, attr) for k in other)
            and run.get('trigger', run['kind']) == run['kind'], '重试、混合触发或归属不明只查原回执')
    cid = run.get('trigger_comment_id')
    evidence = attr.get('evidence') or {}
    origin = attr.get('delegated_from_task_id')
    require(not run.get('delegated_from_task_id') or run['delegated_from_task_id'] == origin,
            '委派来源冲突')
    if not cid:
        require(not sender and not anchor and run['kind'] == 'direct' and not origin
                and not run.get('delivered_comment_ids') and attr.get('source') == 'direct_human'
                and evidence.get('kind') == 'issue_assignment' and evidence.get('ref_id') == run['issue_id'],
                '原卡指派归属不明')
        return
    require(run['kind'] == 'comment' and (not anchor or cid == anchor)
            and run.get('delivered_comment_ids') == [cid] and run.get('trigger_comment_revision', 1) == 1
            and evidence.get('kind') == 'comment' and evidence.get('ref_id') == cid, '须核实唯一原帖投递')
    post = one((r for r in rows if r['id'] == cid), '缺少触发原帖')
    root = root_id or post.get('parent_id') or cid
    require(post['issue_id'] == run['issue_id'] and post['revision'] == 1 and not post.get('deleted_at')
            and not post.get('content_truncated')
            and (not run.get('trigger_thread_id') or run['trigger_thread_id'] == root)
            and run.get('trigger_author_type', post['author_type'])
            == post['author_type'], '触发原帖已变化')
    if post['author_type'] == 'member':
        require(not sender and not origin and attr.get('source') == 'direct_human', '成员来源不符')
    else:
        require(attr.get('source') == 'delegation' and origin and origin == post.get('source_task_id')
                and origin != run['id'] and (not sender or post['author_id'] == sender), '委派发帖运行或席位不符')
        completed(run['issue_id'], post['author_id'], run['workspace_id'], post)
    return post


def completed(uid, owner, ws, post):
    runs = wait.client('issue', 'runs', uid)
    source = one((r for r in runs if r['id'] == post.get('source_task_id')), '未定位唯一发帖运行')
    require(source['status'] == 'completed' and source['workspace_id'] == ws and source['issue_id'] == uid
            and source['agent_id'] == owner and post['issue_id'] == uid and post['author_type'] == 'agent'
            and post['author_id'] == owner and post['revision'] == 1 and not post.get('deleted_at')
            and wait.instant(source['started_at']) <= wait.instant(post['created_at'])
            <= wait.instant(source['completed_at']), '发帖归属、修订或运行终态不符')
    return source


def delivery_line(gap, evidence):
    """生产席在交付根帖单列该项。固定 JSON 编码，禁止拼接散落在正文中的字段。"""
    require(decision.text(evidence) and evidence == evidence.strip() and len(evidence.splitlines()) == 1,
            '缺少生产凭证索引')
    entry = dict(scope=gap['project'] + '/' + gap['key'], version=gap['version'], artifact=gap['artifact'],
                 condition=gap['condition'], evidence=evidence, status='passed')
    return DELIVERY + json.dumps(entry, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def receipt_binding(gap, proof):
    return fingerprint([gap['issue'], proof['revision'], proof['comment'], proof['sha256'],
                        delivery_line(gap, proof['evidence']), proof['retest']])


def check_delivery(gap, proof, post):
    require(post.get('parent_id') is None and not post.get('content_truncated')
            and decision.digest(post['content']) == proof['sha256'], '交付须为同版完整根帖')
    scope = gap['project'] + '/' + gap['key']
    entries = [line for line in post['content'].splitlines() if line.startswith(DELIVERY)]
    matched = [line for line in entries if json.loads(line[len(DELIVERY):])['scope'] == scope]
    require(matched == [delivery_line(gap, proof['evidence'])], '缺少同范围唯一交付或版本不符')
    require(decision.text(proof['retest']) and proof['retest'] == proof['retest'].strip()
            and proof['binding'] == receipt_binding(gap, proof), '复验与交付不匹配')


def producer(card, gap):
    """状态、Run、交付原帖与复验分别核对。查不到交付时仍保留原卡。"""
    uid, ws = gap['issue'], card['workspace_id']
    item = wait.client('issue', 'get', uid)
    require(item['id'] == uid != card['id'] and item['workspace_id'] == ws
            and item['project_id'] == gap['project'], '上游归属不符')
    if item['status_category'] == 'closed':
        return 'closed'
    require(item['assignee_type'] == 'agent' and item['assignee_id'] == gap['owner'], '上游负责人变化')
    active = wait.client('issue', 'runs', uid, '--active')
    require(len(active) <= 1 and all(r['workspace_id'] == ws and r['issue_id'] == uid
                                     and r['agent_id'] == gap['owner'] for r in active), '生产卡在途冲突')
    if item['blocked_count'] or item['status'] in ('blocked', 'backlog'):
        return 'check_dependencies'
    if active:
        return 'reuse'
    if item['status_category'] != 'done':
        return 'check_route'
    proof = gap.get('receipt')
    if not proof:
        return 'missing_receipt'
    require(type(proof['revision']) is int and item['revision'] == proof['revision'], '上游已换版')
    post = one((c for c in thread(uid, proof['comment']) if c['id'] == proof['comment']), '上游交付帖缺失')
    completed(uid, gap['owner'], ws, post)
    check_delivery(gap, proof, post)
    return 'verified'


def classify(card, gap, sources):
    kind = gap['kind']
    require(kind in (*MACHINE, 'external', 'human') and all(decision.text(gap[k]) for k in
            ('key', 'project', 'version', 'basis', 'condition', 'artifact', 'owner')),
            '逐项填写依据、责任项目、负责人、版本、产物与恢复条件')
    require(any(s['ref'] == gap['basis'] for s in sources), '缺项依据不在回查清单')
    scope = gap['project'] + '/' + gap['key']
    facts = dict(gap, scope=scope)
    permit = decision.authority(facts, sources)
    if (not permit['authorized'] or permit['recheck_sources'] or permit['restriction']
            or permit['revision_source'] or permit['prerequisite']):
        return 'check_authority'
    reviews = decision.reviews(facts, sources)
    if kind == 'human':
        answers = decision.bound_decisions(facts, 'accept', sources)
        if (reviews and answers and not permit['human_stop']
                and all(any(decision.coverage(a, r) == 'covered' for a in answers) for r in reviews)):
            return 'check_reply'
        return 'original_reply'
    if permit['human_stop'] or reviews:
        return 'original_reply'
    if kind == 'external' and not gap.get('issue'):
        return 'external'
    if not gap.get('issue'):
        return 'locate_producer'
    return producer(card, gap)


def inspect(card, record, sources):
    require(card['id'] == record['issue'] and card['project_id'] == record['project']
            and record['gaps'], '原卡、项目或缺项不符')
    results = {}
    for gap in record['gaps']:
        key = gap['key']
        require(key not in results, '缺项重复')
        try:
            results[key] = classify(card, gap, sources)
        except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
            # 缺权或证据不足只影响一项。不得因查询失败推断没有同范围卡。
            results[key] = 'unverified'
    # 只在已核实的项目之间查重。另一项证据不足不能抹掉这一项的真实交付。
    used = {}
    for gap in record['gaps']:
        if results[gap['key']] == 'verified':
            used.setdefault(gap['receipt']['retest'], []).append(gap['key'])
    for keys in used.values():
        if len(keys) > 1:
            results.update(dict.fromkeys(keys, 'shared_retest'))
    return results


def complete(record, sources, results):
    # 有效决定从原件向清单反查。即使在签出前删除整项或改版，也不能消掉门禁。
    gaps = {(g['project'] + '/' + g['key'], g['version']): g for g in record['gaps']}
    for source in sources:
        for item in source['decisions']:
            gap = gaps.get((item['scope'], item['version']))
            if not gap or (source['author_type'] == 'member' and source['author_id'] != gap['decider']):
                return False
            if item['action'] == 'review':
                if (gap['kind'] != 'human' or results[gap['key']] != 'check_reply'
                        or item.get('artifact', gap['artifact']) != gap['artifact']
                        or source['author_type'] not in ('member', 'policy')):
                    return False
            if item['action'] in ('deny', 'revise', 'prerequisite'):
                return False
    return 'verified' in results.values() and all(v in ('verified', 'check_reply') for v in results.values())


def reviewer_role(card, record):
    reviewer = record['reviewer']
    require(reviewer != card['assignee_id'] and all(reviewer != g['owner'] for g in record['gaps']),
            '不得由实施席或原席自批')
    agent = wait.client('agent', 'get', reviewer)
    bindings = agent['skills']
    skills = {s['name'] for s in bindings if s.get('enabled') is True}
    require(agent['id'] == reviewer and agent['workspace_id'] == card['workspace_id']
            and not agent.get('archived_at') and agent.get('runtime_bound') is True
            and len({s['name'] for s in bindings}) == len(bindings)
            and 'feipi-multica-operations' in skills
            and skills.intersection(('feipi-multica-manage-requirements', 'feitato-mode-verifier')),
            '须使用已核权且能力启用的独立重审席')
    return sorted(skills)


def review_key(card, original, record, sources, run, rows):
    roles = reviewer_role(card, record)
    require(run['agent_id'] == record['reviewer'], '实际接收席不符')
    request = single_run(run, rows, sender=original['owner'], root_id=original['source'])
    require(request.get('parent_id') == original['source']
            and wait.instant(request['created_at']) > wait.instant(original['registered']),
            '重审委派须来自登记后的原等待线程')
    # 同一等待若已给该席投递过另一委派，不能任选其中一次签出或消费。
    requests = {r['id'] for r in rows if r.get('parent_id') == original['source']
                and r['author_type'] == 'agent' and r['author_id'] == original['owner']
                and wait.instant(r['created_at']) > wait.instant(original['registered'])}
    for other in wait.client('issue', 'runs', card['id']):
        if other['agent_id'] == run['agent_id'] and other['id'] != run['id']:
            require(other.get('trigger_comment_id') not in requests
                    and not requests.intersection(other.get('delivered_comment_ids') or []),
                    '同一等待存在多次复核委派，保留原证')
    return fingerprint([card['workspace_id'], card['id'], original['digest'], original['thread'],
                        record, sources, roles, run['id'], request['id'], request['source_task_id'],
                        decision.digest(request['content'])])


def review_thread(card, original, sources):
    uid = card['id']
    rows = comments(card, sources, root_id=original['source'])
    post = one((c for c in rows if c['id'] == original['source']), '原帖缺失')
    require(wait.thread_proof(rows, uid, original) == original['thread']
            and post.get('source_task_id') == original['run'] and post['revision'] == 1,
            '等待原帖或登记人变化')
    completed(uid, original['owner'], card['workspace_id'], post)
    return rows, wait.split_markers(rows)


def verify_split(card, original, run, record, sources):
    """独立重审只证明缺项拆分。明确待人决定仍逐项使用原帖成员答复。"""
    uid = card['id']
    rows, certificates = review_thread(card, original, sources)
    certificate = one(certificates, '缺少唯一独立重审，保留冲突原件')
    reviewer = record['reviewer']
    source = completed(uid, reviewer, card['workspace_id'], certificate)
    # 回执必须直接回复该复核 Run 唯一收到的委派。不能认同级回复或借用另一分支的标记。
    require(certificate.get('parent_id') and certificate['parent_id'] == source.get('trigger_comment_id'),
            '复核回执未直接回复本次委派')
    key = review_key(card, original, record, sources, source, rows)
    require([line for line in certificate['content'].splitlines() if line.startswith(MARK)] == [MARK + key],
            '未核实同版独立重审')
    current = wait.active_run(uid, *wait.identity())
    require(wait.live_trigger(current) == wait.live_trigger(run),
            '核验期间实际投递或触发变化')
    single_run(current, rows, sender=reviewer, anchor=certificate['id'], root_id=original['source'])
    results = inspect(card, record, sources)
    require(complete(record, sources, results), '仍有未核实缺项或遗漏的决定，保留原等待')
    answers = member_answers(uid, original, run, record, wait.instant(certificate['created_at']))
    return fingerprint([MARK, key, certificate['id'], certificate['source_task_id'], answers])


def member_answers(uid, original, run, record, until):
    answers = []
    for gap in record['gaps']:
        if gap['kind'] == 'human':
            answer, facts = wait.reply_evidence(uid, original, run, gap['decision']['comment_id'], split=True)
            require(answer['author_id'] == gap['decider'] and answer['revision'] == 1
                    and wait.instant(answer['created_at']) < until,
                    '须核实原成员在独立重审前的直接答复')
            answers.append(facts)
    return answers


def audit(snapshot, record, sources):
    card, run = snapshot[0], snapshot[3]
    uid = card['id']
    original = wait.record(uid)
    require(original and not original['at'] and not original.get('reply_to') and 'legacy' not in original
            and original['digest'] == wait.wait_digest(snapshot[2], original) and original['stage'] in snapshot[1]
            and 'consumed' not in original and card['status'] == 'blocked' and not card['blocked_count']
            and card['assignee_id'] == original['owner'] and original['stage'] in ('in_progress', 'in_review')
            and not any(w.get('enabled') is not False for w in wait.wakeups(uid)), '原等待不具备拆分条件')
    wait.check_path(uid, original, False)
    rows, certificates = review_thread(card, original, sources)
    require(not certificates, '已有重审结论，禁止重复交回')
    results = inspect(card, record, sources)
    verdict = dict(results=results)
    if run['agent_id'] == record['reviewer'] and complete(record, sources, results):
        member_answers(uid, original, run, record, datetime.now(timezone.utc))
        verdict['review'] = MARK + review_key(card, original, record, sources, run, rows)
        latest = wait.current(uid, reviewer=run['agent_id'])
        single_run(latest[3], rows, sender=original['owner'], root_id=original['source'])
        require(latest[:3] == snapshot[:3] and latest[5] == snapshot[5]
                and wait.live_trigger(latest[3]) == wait.live_trigger(run)
                and wait.record(uid) == original, '核验期间原卡、投递或等待变化')
    return verdict


def handle(action, record, sources):
    sources = decision.current_sources(sources)
    uid = record['issue']
    if action in ('plan', 'audit'):
        ws, owner, run = wait.identity()
        card = wait.client('issue', 'get', uid)
        require(card['workspace_id'] == ws and card['assignee_type'] == 'agent' and
                (card['assignee_id'] == owner or action == 'audit' and record['reviewer'] == owner),
                '只核对当前受派原卡或独立重审委托')
        if action == 'audit':
            snapshot = wait.current(uid, reviewer=owner if owner == record['reviewer'] else None)
            require(snapshot[0] == card, '原卡有变化，重新核实')
            return audit(snapshot, record, sources)
        wait.active_run(uid, ws, owner, run)
        comments(card, sources)
        return inspect(card, record, sources)
    with wait.task_lock():
        snapshot = wait.current(uid)
        card, run = snapshot[0], snapshot[3]
        original = wait.read_wait(snapshot)
        require(original and not original['at'] and not original.get('reply_to') and 'legacy' not in original
                and original['digest'] == wait.wait_digest(snapshot[2], original)
                and original['stage'] in ('in_progress', 'in_review') and original['stage'] in snapshot[1]
                and original['owner'] == card['assignee_id'] and card['id'] == uid,
                '只处理同版原帖等待，旧格式、流程变化或嵌套原帖保留现场')
        if 'dispatch' in original:
            require(original.get('sealed') == original['dispatch'] and card['status'] == original['stage'],
                    '已有发送意图，只核对原回执')
            event = wait.check_path(uid, original, True)[-1]
            return dict(read_only=True, transition=event['id'], status=card['status'])
        require(card['status'] == 'blocked' and not any(w.get('enabled') is not False for w in wait.wakeups(uid)),
                '存在其他恢复入口或已离开原阶段')
        wait.check_path(uid, original, False)
        require(action == 'restore' and original.get('consumed', run['id']) == run['id'],
                '其他运行已消费，禁止重入')
        args = SimpleNamespace(evidence=original['source'], verified=True, reply=None,
                               upstream=(card, original, run, record, sources))
        return wait.resume(args, snapshot, original)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('plan', 'audit', 'restore'))
    parser.add_argument('record', type=Path)
    parser.add_argument('--sources', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(handle(args.action, json.loads(args.record.read_text(encoding='utf-8')),
                            json.loads(args.sources.read_text(encoding='utf-8'))), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error) if isinstance(error, CommandError) else '核实身份、授权、原卡及交付原件后再查')
