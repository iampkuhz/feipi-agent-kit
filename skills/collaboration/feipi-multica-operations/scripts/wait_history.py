"""只读审计所有等待。只判断历史已结束、仍有原入口或证据冲突，不生成恢复授权。"""
from base64 import urlsafe_b64encode, urlsafe_b64decode
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re

KEY = 'kit_external_wait'
RECEIPT = 'kit_wait.'
SPLIT_MARK = 'Kit upstream v1 '


def require(condition, message):
    if not condition:
        raise ValueError(message)


def split_markers(posts):
    # 只查等待根帖的完整线程。错层或冲突标记也要拦截，签发链另由逐项入口核实。
    require(all(not r.get('content_truncated') and isinstance(r.get('content'), str) for r in posts),
            '等待线程内容不完整')
    return [r for r in posts if any(line.startswith(SPLIT_MARK) for line in r['content'].splitlines())]


def stamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(result.tzinfo, '等待时间缺少时区')
    return result


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def context_digests(issue, flow):
    ws, uid, pid, owner = (issue[k] for k in ('workspace_id', 'id', 'project_id', 'assignee_id'))
    digest = fingerprint([ws, uid, pid, owner, flow['id'], flow['steps'], issue.get('title'),
                          issue.get('description_revision'), issue.get('description')])
    previous = fingerprint([ws, uid, pid, owner, flow['id'], flow['steps'], issue.get('description')])
    return digest, previous


def wait_digest(digest, wait):
    fields = ('stage', 'source', 'registered', 'run', 'at', 'anchor', 'revision', 'reason')
    payload = [digest, *(wait[k] for k in fields), wait.get('thread')]
    if 'until' in wait:
        payload.append(wait['until'])
    if 'reply_to' in wait:
        payload.append({'reply_to': wait['reply_to']})
    return fingerprint(payload)


def action_digest(card, flow, row):
    """稳定绑定原卡、原席与待恢复动作。保留原 digest 作为跨端一致的回执索引。"""
    identity = [card[k] for k in ('workspace_id', 'project_id', 'id', 'assignee_id')]
    route = [s[:5] for s in steps_key(flow['steps']) if s[0] in (row['stage'], 'blocked')]
    return wait_digest(fingerprint([identity, flow['id'], route, row['owner'], row['digest']]), row)


def prior_input(flow):
    """只还原引入动作摘要以前的原始文字，身份、路由和所有其他字段仍取当前值。"""
    texts = json.loads((Path(__file__).resolve().parents[1] / 'assets/wait-input.json').read_text(encoding='utf-8'))
    steps = [dict(s, instructions=texts[s['status_key']]) if s.get('status_key') in texts else s
             for s in flow['steps']]
    return dict(flow, steps=steps)


def matches(card, flow, row, digest):
    if 'action' in row:
        return row['action'] == action_digest(card, flow, row)
    return (row['digest'] == wait_digest(digest, row)
            or row['digest'] == wait_digest(context_digests(card, prior_input(flow))[0], row))


def registrations(metadata):
    # v14 的前缀基于原始登记字符串，新版前缀基于已绑定的摘要。逐项分组，不用最近一条代替全卡。
    found, used = {}, set()
    for key, raw in metadata.items():
        if key != KEY and not key.startswith(KEY + '.'):
            continue
        require(isinstance(raw, str), '登记格式不完整')
        row = json.loads(raw)
        require(isinstance(row, dict) and all(row.get(k) for k in
                ('registered', 'run', 'owner', 'source', 'reason', 'stage', 'digest'))
                and type(row.get('revision')) is int and row['revision'] > 0 and 'at' in row
                and re.fullmatch('[0-9a-f]{64}', row['digest'])
                and not {'consumed', 'dispatch', 'sealed', 'ticket', 'proof', 'consumed_revision'} & row.keys(),
                '登记或摘要不完整')
        if key != KEY:
            require(row.get('anchor'), '分键等待缺少原阶段')
        prefix = RECEIPT + (fingerprint(raw) if key == KEY else row['digest'])[:20] + '.'
        require(prefix not in found and row['revision'] not in used, '存在竞争登记')
        used.add(row['revision'])
        found[prefix] = (key, row, {})
    for key, raw in metadata.items():
        if key.startswith(RECEIPT):
            prefix, _, suffix = key.rpartition('.')
            require(prefix + '.' in found and re.fullmatch('[0-9a-f]{32}', suffix), '等待回执无对应登记')
            found[prefix + '.'][2][suffix] = json.loads(raw)
    return sorted(found.values(), key=lambda group: group[1]['revision'])


def original_run(card, runs, owner, rid):
    matches = [r for r in runs if r['id'] == rid]
    require(len(matches) == 1, '等待缺少唯一原运行')
    run = matches[0]
    require(run['workspace_id'] == card['workspace_id'] and run['issue_id'] == card['id']
            and run['agent_id'] == owner and run['status'] in ('completed', 'failed', 'succeeded'),
            '运行归属或终态不符')
    return run


def window(run, event):
    at = stamp(event['created_at'])
    return (stamp(run.get('started_at') or run['created_at']).replace(microsecond=0)
            <= at <= stamp(run['completed_at']))


def confirm(card, runs, row, receipts, restored, legacy):
    seals = [s for s in receipts.values() if 'sealed' in s]
    require(len(receipts) == 3 and len(seals) == 1, '等待消费、请求和封存不唯一')
    seal, = seals
    request = receipts[seal['sealed']]
    intent = receipts[request['ticket']]
    require(set(intent) == {'ticket', 'consumed', 'consumed_revision', 'proof'}
            and set(request) == {'dispatch', 'ticket'} and type(intent['consumed_revision']) is int
            and set(seal) == ({'sealed', 'sender', 'sender_trigger', 'sealed_at'} if legacy else {'sealed'})
            and request['dispatch'] == seal['sealed'] and request['ticket'] == intent['ticket']
            and intent['ticket'] != request['dispatch'] and intent['consumed'] != row['run']
            and re.fullmatch('[0-9a-f]{64}', intent['proof'])
            and row['revision'] + 3 <= intent['consumed_revision'] <= card['revision'] - 3,
            '等待请求、消费或修订链不符')
    consumer = original_run(card, runs, row['owner'], intent['consumed'])
    sender = consumer
    if legacy:
        sender = original_run(card, runs, row['owner'], seal['sender'])
        require(seal['sender_trigger'][:3] == [sender['id'], sender.get('trigger_comment_id'), sender.get('wakeup_id')]
                and window(sender, {'created_at': seal['sealed_at']})
                and stamp(seal['sealed_at']) <= stamp(restored['created_at']), '原发送凭证不符')
    elif not window(consumer, restored):
        # 中断续办可以由同席的另一次 Run 发出。必须从原生窗口证明唯一，不能猜测发送者。
        matches = [r for r in runs if r['agent_id'] == row['owner'] and r.get('completed_at')
                   and window(r, restored)]
        require(len(matches) == 1, '无法核实实际恢复运行')
        sender = original_run(card, runs, row['owner'], matches[0]['id'])
    require(window(sender, restored) and stamp(consumer['created_at']) >= stamp(row['registered'])
            and (sender == consumer or stamp(consumer['completed_at']) <= stamp(sender['created_at'])),
            '换列不在原席发送时间内')


def retired_registration(read, card, runs, row, registration, restored, following):
    """早期单键没有分键回执。只核对已被后续登记替代的历史，不产生恢复依据。"""
    require(row['at'] is None and registration['status'] == 'completed'
            and following['revision'] > row['revision'] + 2
            and following['run'] != row['run'] and following['source'] != row['source']
            and stamp(restored['created_at']) < stamp(following['registered']),
            '旧等待未被独立新登记取代')
    matches = [r for r in runs if r['agent_id'] == row['owner'] and r.get('completed_at') and window(r, restored)]
    require(len(matches) == 1, '原席历史恢复运行不唯一')
    sender = original_run(card, runs, row['owner'], matches[0]['id'])
    require(sender['status'] == 'completed' and stamp(sender['completed_at']) < stamp(following['registered']),
            '原席恢复未先于后续登记完成')
    posts = read('issue', 'comment', 'list', card['id'], '--thread', row['source'], '--full')
    roots = [p for p in posts if p['id'] == row['source']]
    newer = original_run(card, runs, following['owner'], following['run'])
    require(len(roots) == 1 and roots[0]['issue_id'] == card['id'] and not roots[0].get('parent_id')
            and roots[0]['author_type'] == 'agent' and roots[0]['author_id'] == row['owner']
            and not roots[0].get('deleted_at') and not roots[0].get('content_truncated')
            and stamp(roots[0]['created_at']) <= stamp(row['registered']), '已取代原帖来源不符')
    root = roots[0]
    pristine = root['source_task_id'] == row['run'] and root['revision'] == 1
    if sender['id'] == registration['id']:
        # 同一次运行已原路退出阻塞，后一次同席登记可以修订旧帖。
        # 只认原生更新者、窗口和新登记。旧帖内容绝不成为新等待的依据。
        require(pristine or (root['revision'] > 1 and root['source_task_id'] == newer['id']
                and newer['agent_id'] == sender['agent_id'] and newer['status'] == 'completed'
                and stamp(sender['completed_at']) < stamp(newer['created_at'])
                and stamp(newer['started_at']) <= stamp(root['updated_at']) < stamp(following['registered'])),
                '旧帖修订不属于后续登记')
        return
    require(pristine, '跨运行恢复的旧帖已变化')
    reply = sender.get('trigger_comment_id')
    require(reply and sender['kind'] == 'comment' and sender.get('delivered_comment_ids') == [reply]
            and not sender.get('coalesced_comment_ids') and not sender.get('supplement_comment_ids')
            and stamp(sender['created_at']) > stamp(registration['completed_at'])
            and sum(p['id'] == reply and p['issue_id'] == card['id'] and p['parent_id'] == row['source']
                    and p['author_type'] == 'member' and p['revision'] == 1 and not p.get('deleted_at')
                    and stamp(row['registered']) < stamp(p['created_at']) <= stamp(sender['created_at'])
                    for p in posts) == 1, '缺少原帖直接回复和唯一实际投递')


def pending(read, card, runs):
    """返回唯一未消费登记或 None。其他不确定状态必须可见，禁止释放或重放。"""
    try:
        groups = registrations(card['metadata'])
        if not groups:
            return None
        path = read('issue', 'timeline', card['id'], '--action',
                    'created,status_changed,assignee_changed,project_changed', '--tail', '4000')
        require(path and len(path) < 4000 and path[0]['action'] == 'created'
                and len({r['id'] for r in path}) == len(path), '等待轨迹不完整')
        require(all(e.get('workspace_id', card['workspace_id']) == card['workspace_id']
                    and e.get('issue_id', card['id']) == card['id'] for e in path)
                and all(stamp(a['created_at']) <= stamp(b['created_at']) for a, b in zip(path, path[1:])),
                '等待轨迹归属或时间有冲突')
        moves = [e for e in path if e['action'] == 'status_changed']
        require(moves and moves[-1]['details']['to'] == card['status']
                and all(a['details']['to'] == b['details']['from'] for a, b in zip(moves, moves[1:])),
                '换列轨迹不连续')
        cursor = 0
        for group, (key, row, receipts) in enumerate(groups):
            first = original_run(card, runs, row['owner'], row['run'])
            start = stamp(row['registered'])
            require(stamp(first.get('started_at') or first['created_at']) <= start <= stamp(first['completed_at']),
                    '原登记运行窗口不符')
            positions = [i for i, event in enumerate(path) if i > cursor and event['action'] == 'status_changed'
                         and event['details']['from'] == row['stage'] and event['details']['to'] == 'blocked'
                         and event['actor_type'] == 'agent' and event['actor_id'] == row['owner']
                         and stamp(event['created_at']) >= start.replace(microsecond=0) and window(first, event)
                         and (key == KEY or path[i-1]['id'] == row['anchor'])]
            require(len(positions) == 1, '缺少唯一原席阻塞轨迹')
            index = positions[0]
            retired = not receipts and key == KEY and group + 1 < len(groups)
            if not receipts and not retired:
                require(index == len(path)-1 and card['status'] == 'blocked' and card['assignee_id'] == row['owner']
                        and group == len(groups)-1, '未消费登记与当前轨迹不符')
                return key, row
            cursor = index + 1
            restored = path[cursor]
            require(restored['action'] == 'status_changed' and restored['actor_type'] == 'agent'
                    and restored['actor_id'] == row['owner'] and restored['details']['from'] == 'blocked'
                    and restored['details']['to'] == row['stage']
                    and stamp(restored['created_at']) >= stamp(path[index]['created_at']), '未核实原席恢复轨迹')
            if retired:
                retired_registration(read, card, runs, row, first, restored, groups[group+1][1])
            else:
                confirm(card, runs, row, receipts, restored, key == KEY)
        return None
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError('等待链缺项，保留原入口') from exc


def steps_key(steps):
    """消去 CLI 的空值表示差异。保留所有路由、席位和逐字指令。"""
    rows = []
    for step in steps:
        handler = step.get('handler') or {}
        require(not step.get('route_by_instructions') and set(step) <=
                {'status_key', 'handler', 'next_status_key', 'back_status_key', 'instructions', 'route_by_instructions'}
                and set(handler) <= {'type', 'id'}, '接管步骤含未知字段或非固定路由')
        rows.append((step['status_key'], handler.get('type', 'none'), handler.get('id') or '',
                     step.get('next_status_key') or '', step.get('back_status_key') or '',
                     step.get('instructions') or ''))
    require(len({s[0] for s in rows}) == len(rows) and rows, '接管步骤缺失或重复')
    return rows


def routes(steps):
    rows = steps_key(steps)
    keys = [s[0] for s in rows]
    return [(kind, actor, keys.index(nxt) if nxt else None, keys.index(back) if back else None)
            for _, kind, actor, nxt, back, _ in rows]


def same_route(before, after, row):
    require(routes(before) == routes(after), '原席或前后边不符')
    current = {s[0]: s for s in steps_key(before)}
    target = {s[0]: s for s in steps_key(after)}
    changes = [(a, b) for a, b in zip(current, target) if a != b]
    # 仅预演官方迁移对交付列的单点替换。不建立旧键映射，原等待阶段本身不得改变。
    require(not changes or (len(changes) == 1 and changes[0][1] == 'delivery'
            and target['delivery'][3:5] == ('done', 'in_review')
            and target['in_review'][3] == 'delivery'), '仅允许交付列的受管改键')
    stage = row['stage']
    if current['todo'][1] == 'project_lead':
        # General 只在 Todo 绑定项目负责人，进行中及验收保留同一原席。
        keys = ('backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled')
        require(not changes and tuple(current) == keys and stage in ('todo', 'in_progress', 'in_review')
                and all(s[1:5] == ('project_lead' if k == 'todo' else 'none', '', '', '')
                        for k, s in current.items()), 'General 的原阶段、接手方式或前后边发生变化')
        return 'general'
    require(stage in ('todo', 'in_progress', 'in_review', 'delivery') and stage in current and stage in target
            and current[stage][1:3] == ('agent', row['owner']) and current['blocked'][1] == 'none',
            '原阶段或固定接手人变化')
    return 'engineering'


def general_owner(read, card, flow, row):
    project = read('project', 'get', card['project_id'])
    lines = (flow.get('description') or '').rstrip().splitlines()
    require(lines and lines[-1] == '[workbench workflow key: kit-general]'
            and not flow['is_default'] and project['id'] == card['project_id']
            and project['workspace_id'] == card['workspace_id'] == flow['workspace_id']
            and project['workflow_id'] == flow['id'] and not project['archived_at']
            and project['lead_type'] == card['assignee_type'] == 'agent'
            and project['lead_id'] == row['owner'] == card['assignee_id'],
            'General 项目、流程、原负责人或原卡归属不符')


def transfer_marker(card, flow, key, anchor, thread, origin):
    # 只信任独立复核后写入工作流的单次指纹，绝不从原卡或当前回复取得授权。
    require(anchor and thread and card['workspace_id'] == flow['workspace_id'] and not flow['is_default'],
            '原卡与流程不符')
    data = [card[k] for k in ('workspace_id', 'project_id', 'id', 'assignee_id', 'title',
                               'description_revision', 'description')]
    digest = fingerprint([data, key, card['metadata'][key], anchor, thread, flow['id'], steps_key(flow['steps']), origin])
    # 旧凭据在原流程继续按原文核对。首次签发用完整的两个 SHA-256，避免超出说明字段。
    legacy = f'[workbench wait transfer: {origin} {digest}]'
    if legacy in (flow.get('description') or '').splitlines():
        return legacy
    return compact_marker(origin, digest)


def compact_marker(origin, digest):
    pair = urlsafe_b64encode(bytes.fromhex(origin + digest)).decode('ascii').rstrip('=')
    return f'[workbench wait transfer: {pair}]'


def transfer_origin(card, flow, key, anchor, thread):
    origins = []
    for line in (flow.get('description') or '').splitlines():
        match = re.fullmatch(r'\[workbench wait transfer: ([a-f0-9]{64}) [a-f0-9]{64}\]', line)
        compact = re.fullmatch(r'\[workbench wait transfer: ([A-Za-z0-9_-]{86})\]', line)
        if compact:
            origin = urlsafe_b64decode(compact[1] + '==')[:32].hex()
            # 独立复算，混用新旧两种有效表示也算重复。
            clean = dict(flow, description='')
            if line == transfer_marker(card, clean, key, anchor, thread, origin):
                origins.append(origin)
        elif match and line == transfer_marker(card, flow, key, anchor, thread, match[1]):
            origins.append(match[1])
    require(len(origins) <= 1, '重复或冲突的接管指纹')
    return origins[0] if origins else None


def original_thread(read, card, row):
    require(row['at'] is None and not row.get('reply_to'), '定时或嵌套来源另按原入口核实')
    posts = read('issue', 'comment', 'list', card['id'], '--thread', row['source'], '--full')
    require(not split_markers(posts), '已有拆分重审，保留原流程逐项核实')
    roots = [c for c in posts if c['id'] == row['source']]
    require(len(roots) == 1, '缺少唯一原帖')
    root = roots[0]
    require(root['issue_id'] == card['id'] and root['author_type'] == 'agent'
            and root['author_id'] == row['owner'] and root['source_task_id'] == row['run']
            and root['revision'] == 1 and not root.get('parent_id') and not root.get('deleted_at')
            and stamp(root['created_at']) <= stamp(row['registered'])
            and not any(c['author_type'] == 'member' for c in posts), '原帖已变更、已有答复或来源不符')
    return fingerprint([root['revision'], root['content']])


def verified_origin(card, flow, key, row, anchor, thread):
    digest, previous = context_digests(card, flow)
    registered = row['digest'] == previous if key == KEY else matches(card, flow, row, digest)
    installed = transfer_origin(card, flow, key, anchor, thread)
    if registered:
        require(not installed or installed == digest, '原始流程的接管来源不符')
        return digest
    require(installed, '当前流程已不能核实原凭证')
    return installed


def transfer_plan(read, card, flow, target, waiting, runs, now, legacy_registration):
    """预演、写前、回读逐次核对同一份原证。目标指纹不能证明原等待仍可恢复。"""
    uid = card['id']
    key, row = waiting
    require(card['status'] == 'blocked' and card['assignee_type'] == 'agent' and not card['blocked_count']
            and all(r['status'] in ('completed', 'failed', 'cancelled', 'succeeded') for r in runs),
            '等待归属、依赖或运行状态有变化')
    run = original_run(card, runs, row['owner'], row['run'])
    require(run['status'] == 'completed', '登记未正常结束')
    general = same_route(flow['steps'], target, row) == 'general'
    if general:
        general_owner(read, card, flow, row)
    path = read('issue', 'timeline', uid, '--action', 'created,status_changed,assignee_changed', '--tail', '3')
    require(len(path) >= 2 and path[-1]['details']['to'] == 'blocked', '原阶段不符')
    thread = original_thread(read, card, row)
    if key == KEY:
        history = read('issue', 'timeline', uid, '--tail', '4000')
        row = legacy_registration(card, card['metadata'][key], history, fingerprint, path, now, run, flow)
        require(not row.get('answers'), '原帖已有成员答复')
    require(row['thread'] == thread and row['anchor'] == path[-2]['id'], '原帖或阶段锚点变化')
    origin = verified_origin(card, flow, key, row, row['anchor'], thread)
    before = transfer_marker(card, flow, key, row['anchor'], thread, origin)
    destination = dict(flow, steps=target)
    after = transfer_marker(card, destination, key, row['anchor'], thread, origin)
    installed = transfer_origin(card, destination, key, row['anchor'], thread)
    require(not installed or installed == origin, '目标接管来源有冲突')
    require(read('issue', 'runs', uid) == runs and original_thread(read, card, row) == thread
            and read('issue', 'get', uid) == card, '原卡、运行或原帖在核对中变化')
    if general:
        general_owner(read, card, flow, row)
    return dict(marker=after, before=before, installed=before == after and installed == origin,
                original=fingerprint([card['metadata'], path, row['run'], row['source'], thread]),
                revision=card['revision'], dispatch=False,
                **({'checkpoint': row['checkpoint']} if row.get('checkpoint') else {}))
