"""在原卡保存反例，按工程席的判断退修、请求重规划、答复或送回复验。"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile

from delivery import client, CommandError
from mentions import link, resolver, transform
from project import full_uuid
import wait
from wait import active_run, fingerprint, identity, require, task_lock, transitions

REVIEW, WORK = 'in_review', 'in_progress'
FIELDS = {
    'reject': 'candidate condition input expected actual evidence',
    'request': 'candidate failure previous mode replay reason',
    'plan': 'candidate scope retest',
    'resubmit': 'candidate failure replay evidence',
}
TITLES = dict(reject='独立验证退修', request='请重规划本次返修', plan='返修方案交回实现席', resubmit='返修交独立复验')
MOVE = {'reject': WORK, 'resubmit': REVIEW}
MARKER = '\n\n~~~json\n'


def validate(action, record):
    fields = set(FIELDS[action].split())
    require(isinstance(record, dict) and set(record) == fields and
            all(isinstance(v, str) and v.strip() for v in record.values()), '返修记录缺项或格式不符')


def context(uid, action):
    ws, actor, task = identity()
    card = client('issue', 'get', uid)
    stage = REVIEW if action == 'reject' else WORK
    require(card['id'] == uid and card['workspace_id'] == ws and card['status'] == stage
            and card['assignee_type'] == 'agent' and card['blocked_count'] == 0, '卡片、阶段或前置不符')
    flow = client('project', 'workflow', 'get', card['project_id'])['workflow']
    steps = {step['status_key']: step for step in flow['steps']}
    delivery = 'delivery'
    require(steps[REVIEW]['next_status_key'] == delivery and steps[delivery]['back_status_key'] == REVIEW,
            '工程交付列或退回边不符')
    keys = [WORK, REVIEW, delivery]
    require(flow['workspace_id'] == ws and not flow['is_default'] and steps[WORK]['next_status_key'] == REVIEW
            and steps[REVIEW]['back_status_key'] == WORK and steps[delivery]['next_status_key'] == 'done'
            and all(steps[k]['handler']['type'] == 'agent' for k in keys), '工程路线不符')
    owner, verifier, coordinator = (steps[k]['handler']['id'] for k in keys)
    require(len({owner, verifier, coordinator}) == 3 and card['assignee_id'] == steps[stage]['handler']['id']
            and actor == (coordinator if action == 'plan' else card['assignee_id']), '返修席位不符')
    run = active_run(uid, ws, actor, task)
    require(not any(w.get('enabled') is not False for w in client('issue', 'wakeup', 'list', uid)),
            '仍有等待入口，核对原接手')
    path = transitions(uid)
    handoff = run.get('trigger_comment_id')
    if action == 'resubmit' and path[-1].get('details', {}).get('from') == 'blocked':
        # 同一次返修中途等待外部结果。核实原席已完成的静默恢复，再取退修前的阶段。
        snapshot = wait.current(uid)
        receipt = wait.read_wait(snapshot)
        require(snapshot[0] == card and receipt and receipt.get('sealed')
                and receipt['sealed'] == receipt.get('dispatch') and receipt['owner'] == owner
                and receipt['stage'] == WORK and receipt['consumed'] == task
                and receipt['digest'] == wait.wait_digest(snapshot[2], receipt),
                '缺少本次退修的原席恢复回执')
        history = client('issue', 'timeline', uid, '--action', 'created,status_changed,assignee_changed',
                         '--tail', '4')
        require(len(history) == 4 and history[-3:] == wait.check_path(uid, receipt, True) == path,
                '原席等待期间轨迹已变化')
        # 本轮回复成员，返修依据仍须沿登记时的协调席方案查回。
        handoff = receipt.get('reply_to')
        if not receipt['at'] and 'legacy' not in receipt:
            _, facts = wait.reply_evidence(uid, receipt, run, run.get('trigger_comment_id'))
            require(fingerprint(facts) == receipt['proof'], '静默恢复后成员答复已更改')
        path = history[:-2]
    binding = fingerprint([ws, uid, card['project_id'], card['description_revision'], flow['id'], keys,
                           owner, verifier, coordinator])
    keys = ('id', 'agent_id', 'kind', 'attempt', 'trigger_comment_id', 'coalesced_comment_ids', 'wakeup_id')
    return card, {k: run.get(k) for k in keys}, path, binding, owner, verifier, coordinator, handoff


def comment(uid, cid):
    # 分页快照可能仍显示撤回前的修订。交接依据和发布回读都取当前原件。
    rows = client('issue', 'comment', 'list', uid, '--thread', full_uuid(cid), '--full')
    matches = [row for row in rows if row['id'] == cid and row['issue_id'] == uid]
    require(len(matches) == 1 and matches[0]['revision'] == 1 and not matches[0].get('deleted_at'),
            '原交接缺失或被修改，复查原线程')
    return matches[0]


def original(uid, cid, author, action, binding, anchor=None):
    row = comment(uid, cid)
    require(row['author_type'] == 'agent' and row['author_id'] == author and row.get('source_task_id')
            and row['content'].endswith('\n~~~'), '来源席位或原交接不符')
    data = json.loads(row['content'].rpartition(MARKER)[2][:-4])
    require(data['action'] == action and data['binding'] == binding
            and (anchor is None or data['anchor'] == anchor), '原卡版本或返修阶段已变化')
    record = data['record']
    if action == 'plan':
        require(record['request'] == row['parent_id'], '重规划回复与请求不符')
        validate(action, {k: v for k, v in record.items() if k not in ('request', 'failure')})
    else:
        validate(action, record)
    return record


def check_request(uid, request, failure, verifier, binding):
    old = original(uid, request['previous'], verifier, 'reject', binding)
    require(request['candidate'] == failure['candidate'] and old['candidate'] != failure['candidate']
            and old['condition'] == failure['condition'] and request['mode'] in ('adjacent', 'handoff'),
            '候选不同或缺少同类复发依据，复查两份反例')


def prepare(uid, action, data, snapshot):
    card, run, path, binding, owner, verifier, coordinator, handoff = snapshot
    validate(action, data)
    target = None
    if action != 'reject':
        event = path[-1]
        require(len(path) >= 2 and event['action'] == 'status_changed' and event['actor_type'] == 'agent'
                and event['actor_id'] == verifier and event['details']['from'] == REVIEW
                and event['details']['to'] == WORK, '未核实最近一次独立退修')
        request = None
        if action == 'request':
            require(run['kind'] == 'direct' and not run['trigger_comment_id'] and not run['wakeup_id']
                    and run['attempt'] == 1, '只在本次正常退修接手时请求重规划')
            request = data
            target = coordinator
        elif action == 'plan':
            require(run['kind'] == 'comment' and handoff, '协调席只接原请求')
            request = original(uid, handoff, owner, 'request', binding, event['id'])
            require(request['candidate'] == data['candidate'], '重规划候选不符')
            data = dict(data, request=handoff, failure=request['failure'])
            target = owner
        elif handoff:
            plan = original(uid, handoff, coordinator, 'plan', binding, event['id'])
            request = original(uid, plan['request'], owner, 'request', binding, event['id'])
            require(plan['failure'] == request['failure'] == data['failure']
                    and plan['candidate'] == request['candidate'], '重规划回复不属于本次退修')
        failure = original(uid, data['failure'], verifier, 'reject', binding, path[-2]['id'])
        if request:
            check_request(uid, request, failure, verifier, binding)
        if action == 'resubmit':
            require(data['candidate'] != failure['candidate'], '须交修复后的新候选')
    packet = dict(action=action, anchor=path[-1]['id'], binding=binding, record=data)
    resolve = resolver({'id': card['workspace_id']}, client)
    prefix = link(resolve, 'agent', target) if target else '/note'
    if target:
        role = 'Coordinator' if action == 'request' else 'Implementer'
        require(resolve('agent', target)[0] == '@Kit Feitato ' + role, '目标与工程角色不符')
    body = prefix + '\n\n## ' + TITLES[action] + MARKER + json.dumps(packet, ensure_ascii=False, indent=2) + '\n~~~'
    transform(body, resolve, allowed=['agent/' + target] if target else [])
    receiver = target or (owner if action == 'reject' else verifier)
    return body, receiver


def send(uid, action, data, parent):
    before = context(uid, action)
    card, run, path = before[:3]
    require(run.get('trigger_comment_id') == parent and not run.get('coalesced_comment_ids'),
            '核对触发评论与回复目标，合并触发须逐条核实')
    body, receiver = prepare(uid, action, data, before)
    key = fingerprint([uid, path[-1]['id'], action])
    latest = context(uid, action)
    require(latest == before and prepare(uid, action, data, latest) == (body, receiver),
            '返修记录、阶段或在途已变化')
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir='.', suffix='.md', delete=False) as draft:
        draft.write(body)
    reply = ('--parent', parent) if parent else ()
    result = client('issue', 'comment', 'add', uid, '--content-file', draft.name,
                    '--idempotency-key', key, *reply)
    cid = result.get('comment', result)['id']
    row = comment(uid, cid)
    require(row['content'] == body and row['author_id'] == run['agent_id'] and row['author_type'] == 'agent'
            and row['source_task_id'] == run['id'] and row.get('parent_id') == parent, '交接回读冲突，禁止补发')
    Path(draft.name).unlink()
    if action in MOVE:
        latest = context(uid, action)
        require(latest[0]['revision'] == card['revision'] + 1 and latest[1:] == before[1:], '发布后原卡有变化，停止换列')
        client('issue', 'status', uid, MOVE[action], output=False)
    after = client('issue', 'get', uid)
    runs = client('issue', 'runs', uid, '--active')
    matches = [r for r in runs if r['agent_id'] == receiver and r['issue_id'] == uid
               and r['workspace_id'] == card['workspace_id'] and (action in MOVE or r.get('trigger_comment_id') == cid)]
    require(after['status'] == MOVE.get(action, WORK) and after['assignee_id'] ==
            (receiver if action in MOVE else card['assignee_id']) and len(matches) == 1
            and all(r['id'] in (run['id'], matches[0]['id']) for r in runs),
            '接手未核实，查评论、在途和原请求，禁止再派')
    return dict(status=after['status'], comment=cid, receiver=receiver, run=matches[0]['id'],
                state=matches[0]['status'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=FIELDS)
    parser.add_argument('issue', type=full_uuid)
    parser.add_argument('record', type=Path)
    parser.add_argument('--parent', type=full_uuid)
    args = parser.parse_args()
    record = json.loads(args.record.read_text(encoding='utf-8'))
    with task_lock():
        print(json.dumps(send(args.issue, args.action, record, args.parent), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (KeyError, IndexError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc) if isinstance(exc, CommandError) else '核对身份、交接与实际接手结果，禁止重复派发')
