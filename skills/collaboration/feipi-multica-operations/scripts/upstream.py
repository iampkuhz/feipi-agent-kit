"""拆分跨项目缺项，逐项核实生产者。仅原席能消费原等待，不能代验或结卡。"""
import argparse
from datetime import datetime, timezone
import json
import re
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


def thread(uid, root):
    return wait.client('issue', 'comment', 'list', uid, '--thread', root, '--full')


def comments(card, sources):
    """读回清单中的成员原件，同时发现遗漏的评论和更正。不信任交接人的身份字段。"""
    uid = card['id']
    roots = wait.client('issue', 'comment', 'list', uid, '--roots-only', '--summary')
    rows = []
    for root in roots:
        group = thread(uid, root['id'])
        require(len(group) == root['reply_count'] + 1 and all(c['issue_id'] == uid for c in group),
                '原线程数量或归属变化')
        rows.extend(group)
    members = {r['id']: (r['author_id'], r['revision'], decision.digest(r['content']))
               for r in rows if r['author_type'] == 'member' and not r.get('deleted_at')}
    if card['creator_type'] == 'member':
        require(card['description_revision'] == 0, '正文修订作者需另核，禁止自动沿用创建人')
        members[uid] = (card['creator_id'], 0, decision.digest(card['description']))
    expected = {r['ref']: (r['author_id'], r['revision'], r['sha256']) for r in sources
                if r['author_type'] == 'member'}
    require(members and expected == members, '成员原件不全、已修订或归属不同')
    return rows


def single_run(run):
    other = (*wait.OTHER_TRIGGERS, 'wakeup_id', 'coalesced_comment_ids', 'retry_of_task_id',
             'rerun_of_task_id', 'delegated_from_task_id', 'rule_version_id')
    require(run.get('attempt') == 1 and not any(run.get(k) or (run.get('attribution') or {}).get(k)
                                               for k in other), '重试或合并触发只查原回执')


def completed(uid, owner, ws, post):
    runs = wait.client('issue', 'runs', uid)
    source = one((r for r in runs if r['id'] == post.get('source_task_id')), '未定位唯一发帖运行')
    require(source['status'] == 'completed' and source['workspace_id'] == ws and source['issue_id'] == uid
            and source['agent_id'] == owner and post['issue_id'] == uid and post['author_type'] == 'agent'
            and post['author_id'] == owner and post['revision'] == 1 and not post.get('deleted_at')
            and wait.instant(source['started_at']) <= wait.instant(post['created_at'])
            <= wait.instant(source['completed_at']), '发帖归属、修订或运行终态不符')
    return source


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
    require(decision.digest(post['content']) == proof['sha256'] and decision.text(proof['retest'])
            and all(re.search(r'(?<![\w.-])' + re.escape(gap[k]) + r'(?![\w.-])', post['content'])
                    for k in ('version', 'artifact')),
            '交付、版本、产物或原项目复验不足')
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
    return results


def review_key(card, original, record, sources):
    return fingerprint([card['workspace_id'], card['id'], original['digest'], original['thread'],
                        record, sources])


def verify_split(card, original, run, record, sources):
    """独立重审只证明缺项拆分。明确待人决定仍逐项使用原帖成员答复。"""
    uid = card['id']
    rows = comments(card, sources)
    post = one((c for c in rows if c['id'] == original['source']), '原帖缺失')
    require(wait.thread_proof(rows, uid, original) == original['thread']
            and post.get('source_task_id') == original['run'] and post['revision'] == 1,
            '等待原帖或登记人变化')
    completed(uid, original['owner'], card['workspace_id'], post)
    key = review_key(card, original, record, sources)
    certificates = [r for r in rows if r.get('parent_id') == original['source'] and r['author_type'] == 'agent'
                    and any(line.startswith(MARK) for line in r['content'].splitlines())]
    certificate = one(certificates, '缺少唯一独立重审，保留冲突原件')
    require([line for line in certificate['content'].splitlines() if line.startswith(MARK)] == [MARK + key],
            '未核实同版独立重审')
    reviewer = certificate['author_id']
    require(reviewer != original['owner'] and reviewer == record['reviewer']
            and all(reviewer != g['owner'] for g in record['gaps'] if g['kind'] != 'human')
            and wait.instant(certificate['created_at']) > wait.instant(original['registered']),
            '不能自批或沿用登记前的结论')
    agent = wait.client('agent', 'get', reviewer)
    skills = {s['name'] for s in agent['skills']}
    require(agent['id'] == reviewer and agent['workspace_id'] == card['workspace_id']
            and not agent.get('archived_at') and 'feipi-multica-operations' in skills
            and skills.intersection(('feipi-multica-manage-requirements', 'feitato-mode-verifier')),
            '须使用已核权的独立重审席')
    source = completed(uid, reviewer, card['workspace_id'], certificate)
    single_run(source)
    current = wait.active_run(uid, *wait.identity())
    require(wait.trigger(current) == wait.trigger(run)
            and current.get('delivered_comment_ids') == run.get('delivered_comment_ids'),
            '核验期间实际投递或触发变化')
    single_run(current)
    require(run['kind'] == 'comment' and run.get('trigger_comment_id') == certificate['id']
            and run.get('delivered_comment_ids') == [certificate['id']]
            and run.get('trigger_comment_revision', 1) == 1, '仅由原帖本次独立重审交回原席')
    results = inspect(card, record, sources)
    require('verified' in results.values() and all(v in ('verified', 'check_reply') for v in results.values()),
            '仍有未核实缺项，保留原等待')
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


def audit(card, record, sources, run):
    # 重审席只读，不能借原席身份。在换列入口由原席重算工作流、指派与登记指纹。
    uid = card['id']
    original = wait.record(uid)
    require(original and not original['at'] and not original.get('reply_to') and 'legacy' not in original
            and 'consumed' not in original and card['status'] == 'blocked' and not card['blocked_count']
            and card['assignee_id'] == original['owner'] and original['stage'] in ('in_progress', 'in_review')
            and not any(w.get('enabled') is not False for w in wait.wakeups(uid)), '原等待不具备拆分条件')
    wait.check_path(uid, original, False)
    rows = comments(card, sources)
    require(wait.thread_proof(rows, uid, original) == original['thread'], '原帖变化')
    require(not any(r.get('parent_id') == original['source'] and r['author_type'] == 'agent'
                    and any(line.startswith(MARK) for line in r['content'].splitlines()) for r in rows),
            '已有重审结论，禁止重复交回')
    results = inspect(card, record, sources)
    verdict = dict(results=results)
    if 'verified' in results.values() and all(v in ('verified', 'check_reply') for v in results.values()):
        member_answers(uid, original, run, record, datetime.now(timezone.utc))
        verdict['review'] = MARK + review_key(card, original, record, sources)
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
        active = wait.active_run(uid, ws, owner, run)
        if action == 'audit':
            return audit(card, record, sources, active)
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
