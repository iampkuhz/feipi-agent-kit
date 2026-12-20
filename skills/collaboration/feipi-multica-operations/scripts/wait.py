"""原卡外部等待。先登记脱敏意图，身份和阶段变化时停止写入。"""
import argparse
from contextlib import contextmanager
from copy import copy
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import UUID, uuid4

from delivery import client, CommandError
from project import task_identity
import archive
import wait_legacy
import wait_history
from wait_history import KEY, SPLIT_MARK, context_digests, fingerprint, split_markers, wait_digest

POLICY = json.loads((Path(__file__).resolve().parents[1] / 'assets/wakeup-policies.json').read_text())
SENDER = ('sender', 'sender_trigger', 'sealed_at')


def require(ok, message):
    if not ok:
        raise CommandError(message)


def identity():
    task = task_identity()
    require(task, '仅允许使用本轮注入的任务 CLI')
    return task


def active_run(uid, ws, owner, run):
    active = client('issue', 'runs', uid, '--active')
    require(len(active) == 1 and active[0]['id'] == run and active[0]['status'] == 'running' and
            active[0]['issue_id'] == uid and active[0]['workspace_id'] == ws and active[0]['agent_id'] == owner,
            '身份或唯一运行不符')
    return active[0]


def current(key, *, reviewer=None):
    # 独立席只读核验原卡上下文，阶段和登记仍绑定原负责人。写入路径只认本人。
    ws, operator, run = identity()
    require(reviewer is None or reviewer == operator, '重审身份不符')
    issue = client('issue', 'get', key)
    uid, pid = issue['id'], issue['project_id']
    owner = issue['assignee_id']
    require(issue['workspace_id'] == ws and (owner == operator or reviewer is not None)
            and issue['assignee_type'] == 'agent' and issue['blocked_count'] == 0, '身份或依赖不符')
    active = active_run(uid, ws, operator, run)
    flow = client('project', 'workflow', 'get', pid)['workflow']
    require(flow['workspace_id'] == ws and not flow['is_default'], '工作流归属不符')
    steps = {row['status_key']: row.get('handler') or {} for row in flow['steps']}
    require(steps.get('blocked', {}).get('type') == 'none', '阻塞时必须保留负责人')
    owned = [s for s, h in steps.items() if h.get('type') == 'agent' and h.get('id') == owner]
    if steps.get('todo') == {'type': 'project_lead'}:
        project = client('project', 'get', pid)
        require(project['lead_id'] == owner and project['lead_type'] == 'agent', '负责人已变更')
        owned = ['todo'] + [s for s in ('in_progress', 'in_review') if steps.get(s) == {'type': 'none'}]
    digest, previous = context_digests(issue, flow)
    return issue, owned, digest, active, previous, flow


def wakeups(uid):
    return client('issue', 'wakeup', 'list', uid)


def receipt_prefix(wait):
    return 'kit_wait.' + wait.get('legacy', wait['digest'])[:20] + '.'


def record(uid, *, previous=False):
    metadata = client('issue', 'metadata', 'list', uid)
    registrations = [json.loads(v) for k, v in metadata.items() if k.startswith(KEY + '.')]
    if registrations:
        wait = max(registrations, key=lambda row: row['revision'])
        require('legacy' not in wait and sum(r['anchor'] == wait['anchor'] or r['revision'] == wait['revision']
                for r in registrations) == 1, '同一阶段存在竞争登记，保留全部记录，停止恢复')
    elif KEY in metadata:
        raw = metadata[KEY]
        if previous:
            # 新的 block 不接管旧事件。即使旧等待早已完成，也保留后续阶段原有的登记路径。
            return json.loads(raw) if isinstance(raw, str) else raw
        wait = dict(wait_legacy.parse(raw), legacy=fingerprint(raw))
    else:
        return None
    prefix = receipt_prefix(wait)
    # 每个候选独立留证。迟到的写入不能替换已核实的发送者。
    rows = {key[len(prefix):]: json.loads(value) for key, value in metadata.items() if key.startswith(prefix)}
    if not rows:
        return wait
    require(not {'consumed', 'consumed_revision', 'ticket', 'proof', 'dispatch', 'sealed'}.intersection(wait), '登记记录与消费凭证冲突')
    sealed = [r['sealed'] for r in rows.values() if 'sealed' in r]
    requests = [r for r in rows.values() if 'dispatch' in r]
    if sealed:
        require(len(sealed) == 1, '多个发送回执，停止恢复')
        requests = [r for r in requests if r['dispatch'] == sealed[0]]
    if requests or sealed:
        require(len(requests) == 1, '无法核实唯一的换列请求')
        request = requests[0]
        require(rows[request['dispatch']] == request, '换列凭证不符')
        intent = rows[request['ticket']]
        if sealed:
            wait['sealed'] = sealed[0]
            if 'legacy' in wait:
                seal = next(r for r in rows.values() if 'sealed' in r)
                require(all(k in seal for k in SENDER), '旧等待缺少发送窗口，禁止重发')
                wait.update({k: seal[k] for k in SENDER})
        wait['dispatch'] = request['dispatch']
    else:
        require(len(rows) == 1, '多个消费意图，停止恢复')
        intent = next(iter(rows.values()))
    require(rows[intent['ticket']] == intent, '消费凭证不符')
    return dict(wait, **{k: intent[k] for k in ('ticket', 'consumed', 'consumed_revision', 'proof')})


def general(flow):
    return any(step.get('status_key') == 'todo' and (step.get('handler') or {}).get('type') == 'project_lead'
               for step in flow['steps'])


def matches(snapshot, wait):
    return wait_history.matches(snapshot[0], snapshot[5], wait, snapshot[2])


def original_registration(card, wait):
    """旧分键没有动作摘要。只在原卡接回时用平台原件核实，不改登记或回执。"""
    uid = card['id']
    try:
        rows = wait_history.registrations(card['metadata'])
        require(rows and rows[-1][0] != KEY and rows[-1][1]['digest'] == wait['digest']
                and all(wait.get(k) == v for k, v in rows[-1][1].items()), '原登记已变化')
        origin = wait_history.original_run(card, client('issue', 'runs', uid), wait['owner'], wait['run'])
        events = client('issue', 'timeline', uid, '--action',
                        'created,status_changed,assignee_changed,project_changed', '--tail', '3')
        path = events[-3:] if 'dispatch' in wait else events[-2:]
        require(origin['status'] == 'completed' and path[0]['id'] == wait['anchor']
                and path[1]['action'] == 'status_changed' and path[1]['details']['to'] == 'blocked'
                and wait_history.window(origin, path[1])
                and wait_history.window(origin, {'created_at': wait['registered']})
                and instant(wait['registered']).replace(microsecond=0) <= instant(path[1]['created_at']), '无法核实原登记运行和换列')
    except (KeyError, TypeError, ValueError, IndexError) as error:
        raise CommandError('无法从原卡核实原登记及运行，请补查原交接') from error


def transferred(snapshot, wait):
    card, flow = snapshot[0], snapshot[5]
    lines = (flow.get('description') or '').splitlines()
    bridge = general(flow) and any(s.startswith('[g1:') for s in lines)
    if wait['at'] or (not bridge and (wait.get('reply_to') or
                                    not any(s.startswith('[workbench wait transfer: ') for s in lines))):
        return False
    try:
        keys = [k for k, r, _ in wait_history.registrations(card['metadata'])
                if r['run'] == wait['run'] and r['digest'] == wait['digest']]
        require(len(keys) == 1, '无法确认接管登记')
        if bridge:
            from general_wait import installed
            return installed(client, card, flow, keys[0], wait)
        if general(flow):
            wait_history.general_owner(client, card, flow, wait)
        return wait_history.transfer_origin(card, flow, keys[0], wait['anchor'], wait['thread'])
    except (ValueError, KeyError, TypeError) as exc:
        raise CommandError('无法核实本卡对应的接管凭证') from exc


def read_wait(snapshot, observed_path=None):
    card, _, digest, _, previous, _ = snapshot
    uid = card['id']
    wait = record(uid)
    if wait and 'legacy' in wait:
        require(fingerprint(card['metadata'].get(KEY)) == wait['legacy'],
                '旧等待的原卡、授权、负责人、工作流或登记已变化')
        # 只在内存中补齐原生锚点。每轮写前重新核实，绝不覆写旧记录。
        try:
            history = client('issue', 'timeline', uid, '--tail', '4000')
            wait_legacy.bind(card, wait, history, fingerprint, observed_path or transitions(uid),
                             datetime.now(timezone.utc), snapshot[5])
        except (KeyError, TypeError, AttributeError) as error:
            raise CommandError('旧等待缺少原卡轨迹字段，保留原卡查证') from error
        if wait['digest'] != previous:
            # bind 已用原卡、原流程 ID、旧登记原串与完整阻塞前轨迹独立复算 checkpoint。
            origin = wait.get('checkpoint') or transferred(snapshot, wait)
            require(origin, '无法核实原登记及阻塞轨迹')
            wait['original_proof'] = wait_digest(origin, wait)
        wait['digest'] = wait_digest(digest, wait)
    return wait


def transitions(uid):
    return client('issue', 'timeline', uid, '--action', 'created,status_changed,assignee_changed',
                  '--tail', '3')


def check_path(uid, wait, restored):
    # 评论也会推进工单修订号。单独核对登记以来的换列与易主记录，防止同名阶段重入。
    history = transitions(uid)
    path = [wait['stage'], 'blocked']
    if restored:
        path.append(wait['stage'])
    rows = history[-len(path):]
    require(len(rows) == len(path) and rows[0]['id'] == wait['anchor'], '原阶段或指派轨迹已变化')
    for row, src, dest in zip(rows[1:], path, path[1:]):
        require(row['action'] == 'status_changed' and row['actor_type'] == 'agent'
                and row['actor_id'] == wait['owner'] and row['details']['from'] == src
                and row['details']['to'] == dest, '未核实原席换列轨迹')
    return history


OTHER_TRIGGERS = ('wakeup_system_rule', 'wakeup_joined', 'autopilot_id', 'autopilot_run_id')


def trigger(run):
    return tuple(run.get(k) for k in ('id', 'trigger_comment_id', 'wakeup_id', *OTHER_TRIGGERS)) + (
        fingerprint(wait_legacy.provenance(run)),)


def live_trigger(run):
    # 投递可在运行中追加。只用于本次读写核对，不能改变历史发送凭证的 trigger 格式。
    return trigger(run), run.get('delivered_comment_ids'), run.get('supplement_comment_ids')


def checked(uid, snapshot, expected, delta=0, observed_path=None):
    latest = current(uid)
    observed = record(uid, previous=True) if expected and 'anchor' not in expected else read_wait(latest, observed_path)
    require(latest[0]['revision'] == snapshot[0]['revision'] + delta
            and latest[0]['status'] == snapshot[0]['status'] and latest[1:3] == snapshot[1:3] and latest[5] == snapshot[5]
            and live_trigger(latest[3]) == live_trigger(snapshot[3]) and observed == expected,
            '原卡、运行或等待记录已变化，停止写入')
    # 只推进原卡修订及凭证，后续每一步仍对照入口处的唯一运行和投递。
    return (latest[0], *snapshot[1:])


def save(uid, snapshot, prior, value, args):
    checked(uid, snapshot, prior)
    expires = None
    key, payload = KEY + '.' + uuid4().hex, value
    if 'consumed' in value:
        proof, expires = evidence(snapshot[0], value, snapshot[3], args)
        require(proof == value['proof'], '写入前凭证已变化')
        if 'sealed' in value:
            suffix, fields = uuid4().hex, ('sealed',)
            if 'legacy' in value:
                fields += SENDER
        elif 'dispatch' in value:
            suffix, fields = value['dispatch'], ('dispatch', 'ticket')
        else:
            suffix, fields = value['ticket'], ('ticket', 'consumed', 'consumed_revision', 'proof')
        key = receipt_prefix(value) + suffix
        payload = {k: value[k] for k in fields}
    confirm_card(snapshot, expires)
    try:
        client('issue', 'metadata', 'set', uid, '--key', key, '--type', 'string',
               '--value', json.dumps(payload, ensure_ascii=False), output=False)
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    # 只认同一条写入及其修订。回执丢失时不重发。
    return checked(uid, snapshot, value, 1)


def instant(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def timer_instruction(run):
    return ('Kit wait ' + run + '。按平台操作包 references/engineering-waits.md 重读原等待记录和实物。只恢复原阶段。')


def timer_owner(rule, uid, wait, run):
    return (rule['issue_id'] == uid and rule['workspace_id'] == run['workspace_id']
            and rule['created_by_agent'] is True and rule['source_agent_id'] == rule['agent_id'] == wait['owner']
            and rule['source_task_id'] == wait['run'] and rule['revision'] == 1
            and rule['instruction'] == timer_instruction(wait['run'])
            and rule['mode'] == 'once' and rule['kind'] == 'at'
            and not any(rule.get(k) for k in ('disabled_at', 'last_error', 'paused_reason', 'parent_comment_id')))


def evidence_proof(card, wait, facts):
    # 保护本次消费与发送间核实的授权。登记到接回期间允许补充背景。
    if 'action' in wait:
        facts = [*facts, fingerprint([card.get('title'), card.get('description')])]
    return fingerprint(facts)


def evidence(card, wait, run, args, transition=None, *, refresh=False, reply_run=None):
    uid = card['id']
    require(args.evidence == wait['source'] and args.verified, '须重读同一来源并核实缺项确已解除')
    require(not any(run.get(k) for k in OTHER_TRIGGERS), '当前运行来自其他触发入口')
    if getattr(args, 'upstream', None):
        require(not wait['at'] and not args.reply and not run.get('wakeup_id')
                and not any(w.get('enabled') is not False for w in wakeups(uid)), '已有其他恢复入口')
        from upstream import verify_split
        return verify_split(*args.upstream), None
    comment = run.get('trigger_comment_id')
    require((not comment or comment == args.reply) and (wait['at'] or not run.get('wakeup_id')),
            '当前运行与原凭证来源不符')
    rules = wakeups(uid)
    require(not any(w.get('enabled') is not False for w in rules), '存在其他未完成等待')

    def proof(source, facts):
        if 'legacy' in wait:
            if not wait['at']:
                require(wait['answers'].get(source['id']) == fingerprint(facts), '原帖答复与换列后时间线不符')
            try:
                runs = client('issue', 'runs', uid)
                now = datetime.now(timezone.utc)
                facts.append(wait_legacy.event(wait, run, runs, source, trigger, now))
                if transition:
                    wait_legacy.confirm_sender(wait, transition, runs, run, trigger, now)
            except (KeyError, TypeError, AttributeError) as error:
                raise CommandError('旧等待缺少原生运行或事件字段，保留原卡查证') from error
        return evidence_proof(card, wait, facts)

    if wait['at']:
        matches = [w for w in rules if w.get('source_task_id') == wait['run']
                   and (w.get('instruction') or '').startswith('Kit wait ' + wait['run'] + '。')]
        require(len(matches) == 1 and not args.reply, '未定位唯一的原定时入口')
        rule = matches[0]
        now = datetime.now(timezone.utc)
        require(rule['agent_id'] == wait['owner'] and rule['issue_id'] == uid
                and rule['kind'] == POLICY['external']['kind'] and rule['mode'] == POLICY['external']['mode']
                and rule['last_task_id'] == wait.get('consumed', run['id'])
                and ((run.get('wakeup_id') == rule['id'] and rule['last_task_id'] == run['id'])
                     or (wait.get('consumed') and run['id'] != wait['consumed'] and not run.get('wakeup_id')))
                and not rule.get('timed_out_at') and now >= instant(wait['at'])
                and (not rule.get('expires_at') or now < instant(rule['expires_at'])),
                '唤醒未到期、已失效或不属于本次等待')
        expires = rule.get('expires_at')
        facts = [rule['id'], rule['revision'], rule['last_task_id'], rule['instruction'], expires]
        if 'legacy' not in wait:
            events = client('issue', 'wakeup', 'runs', uid, rule['id'])
            require(timer_owner(rule, uid, wait, run) and not rule.get('next_fire_at') and rule['fire_count'] == 1
                    and len(events) == 1 and events[0]['id'] == rule['last_task_id']
                    and events[0]['triggers'] == ['time.due']
                    and instant(wait['at']) <= instant(events[0]['created_at']) <= now,
                    '须核实唯一的原生 time.due 及原席定时规则')
            if wait['source'].startswith('actions:'):
                require(wait.get('until') and now < instant(wait['until']), '封存核查已超时，只诊断')
                if refresh:
                    args.receipt = archive.verify(wait['source'], args, now)
                facts.append(args.receipt)
                expires = min(filter(None, [expires, wait['until'], args.receipt['expires_at']]), key=instant)
                check_expiry(expires)
        return proof(rule, facts), expires

    row, facts = reply_evidence(uid, wait, run, args.reply, require_origin=getattr(args, 'require_origin', False))
    if reply_run is not None:
        require(reply_run.get('trigger_comment_revision', 1) == row['revision'],
                'General 接管答复版本与触发不符')
    return proof(row, facts), None


def reply_evidence(uid, wait, run, reply, *, split=False, require_origin=False):
    replies = client('issue', 'comment', 'list', uid, '--thread', wait['source'], '--full')
    thread = thread_proof(replies, uid, wait)
    if require_origin:
        from general_wait import original
        require(original(replies, uid, wait), '原帖与登记运行不符')
    if not split:
        require(not split_markers(replies), '已有拆分重审，须核实全部缺项')
    if 'legacy' in wait:
        require(any(r['id'] == wait['source'] and r.get('source_task_id') == wait['run']
                    and r['created_at'] == wait['posted'] and r.get('updated_at') == wait['post_updated']
                    for r in replies), '旧原帖与时间线不符')
    require(thread == wait['thread'], '等待评论或原触发评论已更改')
    answers = [r for r in replies if r['id'] == reply and r['issue_id'] == uid
               and r.get('parent_id') == wait['source'] and r['author_type'] == 'member'
               and not r.get('deleted_at') and instant(r['created_at']) > instant(wait['registered'])]
    require(len(answers) == 1, '未找到原线程有效成员答复')
    row = answers[0]
    if wait.get('reply_to') and wait.get('consumed', run['id']) == run['id']:
        require(run.get('kind') == 'comment' and run.get('trigger_comment_id') == reply
                and not run.get('coalesced_comment_ids')
                and run.get('trigger_comment_revision', row['revision']) == row['revision'],
                '须由等待帖的同版直接答复触发')
    facts = [row['id'], row['author_id'], row['revision'], row['created_at'], row['content']]
    if 'legacy' in wait:
        facts.append(row.get('updated_at'))
    return row, facts


def thread_proof(rows, uid, wait):
    parent = wait.get('reply_to')
    posts = [r for r in rows if r['id'] == wait['source'] and r['issue_id'] == uid
             and r.get('parent_id') == parent and r['author_type'] == 'agent'
             and r['author_id'] == wait['owner'] and not r.get('deleted_at')]
    require(len(posts) == 1, '须使用原卡本席的等待评论')
    post = posts[0]
    facts = [post['revision'], post['content']]
    if parent:
        triggers = [r for r in rows if r['id'] == parent and r['issue_id'] == uid and not r.get('deleted_at')]
        require(len(triggers) == 1 and post.get('source_task_id') == wait['run'] and post['revision'] == 1,
                '须由登记运行直接回复原触发评论')
        original = triggers[0]
        facts.extend([parent, original['author_type'], original['author_id'], original['revision'],
                      original['content'], original.get('parent_id'), original.get('source_task_id')])
    return fingerprint(facts)


def check_expiry(expires):
    require(not expires or datetime.now(timezone.utc) < instant(expires), '定时凭证已过期，停止恢复')


def confirm_card(snapshot, expires=None):
    # 时间线、凭证和运行查询结束后再读原卡，使决定使用最后观察到的修订。
    original = snapshot[0]
    run = active_run(original['id'], *identity())
    require(live_trigger(run) == live_trigger(snapshot[3]) and run['agent_id'] == original['assignee_id']
            and run['workspace_id'] == original['workspace_id'], '核实期间运行或触发来源已变化')
    card = client('issue', 'get', original['id'])
    fields = ('id', 'workspace_id', 'project_id', 'assignee_type', 'assignee_id', 'status',
              'revision', 'blocked_count', 'title', 'description_revision', 'description', 'properties', 'metadata')
    require(all(card.get(k) == original.get(k) for k in fields), '核实期间原卡已变化，停止恢复')
    check_expiry(expires)


def move(uid, snapshot, dest, wait, args):
    expires = None
    checked(uid, snapshot, wait)
    if dest != 'blocked':
        # 记录可能发出的请求。此边界后的结果未知时只对账，不再发出换列。
        sending = dict(wait, dispatch=uuid4().hex)
        snapshot = save(uid, snapshot, wait, sending, args)
        # 只有从同一消费修订恰好前进一次的请求能取得发送权，保留该 UUID 供跨进程查回。
        wait = dict(sending, sealed=sending['dispatch'])
        if 'legacy' in wait:
            wait.update(sender=snapshot[3]['id'], sender_trigger=list(trigger(snapshot[3])),
                        sealed_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat())
        snapshot = save(uid, snapshot, sending, wait, args)
        check_path(uid, wait, False)
        checked(uid, snapshot, wait)
        proof, expires = evidence(snapshot[0], wait, snapshot[3], args, refresh=True)
        require(proof == wait['proof'], '消费后证据已变化')
    else:
        require(not any(w.get('enabled') is not False for w in wakeups(uid)), '出现其他入口')
    confirm_card(snapshot, expires)
    if 'legacy' in wait:
        # 核完原卡，再核换列原件。CLI 无条件写入，外部写者必须停写至查回结束。
        latest = check_path(uid, wait, False)
        require(wait_legacy.path_signature(latest[-2:]) == wait['blocked_path'], '发送前原卡换列记录已变化')
        check_expiry(expires)
    try:
        client('issue', 'status', uid, dest, '--no-start', output=False)
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    after = current(uid)
    require(after[0]['status'] == dest and after[0]['revision'] == snapshot[0]['revision'] + 1
            and after[1:3] == snapshot[1:3] and after[5] == snapshot[5]
            and live_trigger(after[3]) == live_trigger(snapshot[3]) and read_wait(after) == wait,
            '未核实换列，核对回执，禁止重发')
    return after, wait


def confirmed_result(args, snapshot, wait, read_only):
    card = snapshot[0]
    uid = card['id']
    require(card['status'] == wait['stage'] and wait['dispatch'] == wait.get('sealed')
            and card['revision'] >= wait['consumed_revision'] + 3,
            '换列结果未知，只查原卡，禁止重发')
    history = check_path(uid, wait, True)
    event = history[-1]
    latest = checked(uid, snapshot, wait, 0, history)
    proof, expires = evidence(latest[0], wait, latest[3], args, event, refresh=True)
    require(proof == wait['proof'], '换列后来源或凭证已变化，只查原卡')
    confirm_card(latest, expires)
    result = dict(status=card['status'], transition=event['id'], revision=card['revision'], read_only=read_only)
    if wait['source'].startswith('actions:') and 'until' in wait:
        result['archive'] = args.receipt
    return result


def general_reply_run(card, wait, run, reply):
    def first_attempt(item):
        return item.get('attempt') == 1 and not any(
            row.get(k) for row in (item, item.get('attribution') or {})
            for k in ('retry_of_task_id', 'rerun_of_task_id'))

    # 只有消费意图时可续做，但不能借新运行抹去消费运行收到的补投。
    if wait.get('consumed', run['id']) != run['id']:
        require(run.get('kind') == 'direct' and first_attempt(run) and not any(run.get(k) for k in (
            'trigger_comment_id', 'delivered_comment_ids', 'coalesced_comment_ids', 'supplement_comment_ids')),
            'General 续做运行存在其他投递或触发')
        try:
            runs = client('issue', 'runs', card['id'])
            run = wait_history.original_run(card, runs, wait['owner'], wait['consumed'])
        except (ValueError, KeyError, TypeError) as exc:
            raise CommandError('无法核对 General 原消费运行，保留凭证') from exc
    # 原流程的 v14 单键可能没有投递字段，仍须通过 wait_legacy.event 的原生归因核验。
    historical = ('legacy' in wait and 'consumed' in wait and 'original_proof' not in wait
                  and 'delivered_comment_ids' not in run)
    require(reply and run.get('kind') == 'comment' and run.get('trigger_comment_id') == reply
            and first_attempt(run) and (historical or run.get('delivered_comment_ids') == [reply])
            and not run.get('coalesced_comment_ids') and not run.get('supplement_comment_ids'),
            'General 接管只接受原帖唯一直接答复')
    return run


def resume(args, before, wait):
    card, owned, digest, run, _, _ = before
    uid, stage = card['id'], card['status']
    require(wait and wait.get('anchor') and wait['stage'] in owned and wait['stage'] not in
            ('done', 'cancelled', 'backlog', 'blocked') and wait['owner'] == run['agent_id']
            and wait['run'] != run['id'] and wait['revision'] < card['revision'],
            '等待记录已过期，核对原卡')
    args = copy(args)
    if 'action' in wait:
        require(matches(before, wait), '原等待的目标、负责人、路由或依据发生变化')
    elif not matches(before, wait):
        if not transferred(before, wait):
            original_registration(card, wait)
        args.require_origin = True
    if 'dispatch' in wait:
        require(wait.get('consumed'), '缺少消费记录，禁止重发')
        return confirmed_result(args, before, wait, True)
    require(stage == 'blocked', '原阶段已变化')
    reply_run = None
    # 流程即使已回退，成员答复仍须核对最初投递。逐项续办由 evidence 重验原消费席的签发链。
    pending_reply = (wait.get('consumed') and not wait['at'] and not wait.get('reply_to')
                     and not getattr(args, 'upstream', None))
    if general(before[5]) and (pending_reply or wait.get('original_proof')
                               or getattr(args, 'require_origin', False)):
        reply_run = general_reply_run(card, wait, run, args.reply)
    check_path(uid, wait, False)
    proof, _ = evidence(card, wait, run, args, refresh=True, reply_run=reply_run)
    if 'consumed' in wait:
        require(wait['consumed'] and wait['proof'] == proof, '须使用消费时的同版凭证')
        require(card['revision'] == wait['consumed_revision'], '消费后原卡修订已变化')
    else:
        require(not {'proof', 'consumed_revision', 'ticket', 'sealed'}.intersection(wait),
                '无法核实消费记录')
        consumed = dict(wait, consumed=run['id'], proof=proof, ticket=uuid4().hex,
                        consumed_revision=card['revision'] + 1)
        before = save(uid, before, wait, consumed, args)
        wait = consumed
    check_path(uid, wait, False)
    require(evidence(card, wait, run, args)[0] == proof, '消费后证据已变化')
    after, sending = move(uid, before, wait['stage'], wait, args)
    return confirmed_result(args, after, sending, False)


@contextmanager
def task_lock():
    # 同一 Run 的多个进程共用注入的任务目录。崩溃退出自动释放，不创建锁文件。
    directory = Path(os.environ.get('MULTICA_TASK_ENV_FILE') or __file__).resolve().parent
    lock = os.open(directory, os.O_RDONLY)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise CommandError('已有交接操作在执行，禁止并发写入') from exc
        yield
    finally:
        os.close(lock)


def handle(args):
    with task_lock():
        return handle_locked(args)


def handle_locked(args):
    before = current(args.issue)
    card, owned, digest, run, _, _ = before
    uid, stage = card['id'], card['status']
    if args.action == 'block':
        prior = record(uid, previous=True)
        require(stage in owned and stage not in ('done', 'cancelled', 'backlog', 'blocked'), '不属于本阶段')
        require(not any(w.get('enabled') is not False for w in wakeups(uid)), '已有其他唤醒')
        if args.at:
            require(args.at.tzinfo and args.at > datetime.now(timezone.utc), '核查时间须在未来')
        require(args.source and args.reason and len(args.reason) <= 100, '先记录缺项与真实证据入口')
        history = transitions(uid)
        require(history, '无法核实原阶段记录')
        intent = dict(registered=datetime.now(timezone.utc).isoformat(), stage=stage, owner=run['agent_id'],
                      run=run['id'], source=args.source, reason=args.reason, revision=card['revision'],
                      anchor=history[-1]['id'], at=args.at.isoformat() if args.at else None)
        if run.get('trigger_comment_id') or run.get('kind') == 'comment':
            require(run.get('kind') == 'comment' and run.get('trigger_comment_id') and not run.get('coalesced_comment_ids'),
                    '须核实唯一的原触发评论')
            intent['reply_to'] = run['trigger_comment_id']
        if args.source.startswith('actions:'):
            archive.source(args.source)
            require(args.at and args.until and args.until.tzinfo and args.until > args.at,
                    '封存须提供一次核查时间和更晚的失效时间')
            intent['until'] = args.until.isoformat()
        if not args.at:
            thread = client('issue', 'comment', 'list', uid, '--thread', args.source, '--full')
            intent['thread'] = thread_proof(thread, uid, intent)
        intent['digest'] = wait_digest(digest, intent)
        intent['action'] = wait_history.action_digest(card, before[5], intent)
        require(not prior or (prior['run'] != run['id'] and prior.get('anchor') != intent['anchor']),
                '本次运行或原阶段已登记等待，先核对原记录')
        fresh = save(uid, before, prior, intent, args)
        after, _ = move(uid, fresh, 'blocked', intent, args)
        check_path(uid, intent, False)
        if args.at:
            require(not any(w.get('enabled') is not False for w in wakeups(uid)), '出现其他入口')
            confirm_card(after, intent['at'])
            policy = POLICY['external']
            try:
                client('issue', 'wakeup', 'create', uid, '--kind', policy['kind'], '--at', intent['at'],
                       '--mode', policy['mode'], '--agent-id', run['agent_id'], '--instruction',
                       timer_instruction(run['id']))
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
            matches = [w for w in wakeups(uid) if w.get('enabled') is not False]
            require(len(matches) == 1 and timer_owner(matches[0], uid, intent, run)
                    and matches[0]['enabled'] and matches[0]['fire_count'] == 0
                    and instant(matches[0]['next_fire_at']) == args.at,
                    '唤醒登记结果未知，请查原操作，保留等待记录')
        confirm_card(after)
        return dict(status=after[0]['status'], resume=stage, via='at' if args.at else POLICY['reply'])
    return resume(args, before, read_wait(before))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('block', 'resume'))
    parser.add_argument('issue')
    parser.add_argument('--source', help='答复用原卡等待评论 UUID，定时用可复查资源标识')
    parser.add_argument('--reason', help='脱敏缺项')
    parser.add_argument('--at', type=instant)
    parser.add_argument('--until', type=instant, help='封存核查失效时间')
    parser.add_argument('--attempt', type=int, help='实际成功的封存 attempt')
    parser.add_argument('--artifact-id', type=int, help='该次生成的制品 ID')
    parser.add_argument('--archive', type=Path, help='下载的原始 ZIP')
    parser.add_argument('--reply', type=lambda s: str(UUID(s)))
    parser.add_argument('--evidence')
    parser.add_argument('--verified', action='store_true', help='当前 Agent 已核实同版真实交付')
    args = parser.parse_args()
    if args.until and (args.action != 'block' or not (args.source or '').startswith('actions:')):
        parser.error('--until 只用于登记 actions: 封存')
    if args.action == 'block' and not args.at:
        require(args.source and str(UUID(args.source)) == args.source, '缺少原卡评论 UUID')
    print(json.dumps(handle(args), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error) if isinstance(error, CommandError) else '请核对当前身份、阶段及原始回执')
