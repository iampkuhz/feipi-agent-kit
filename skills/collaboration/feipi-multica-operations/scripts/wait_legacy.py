"""仅从官方 CLI 回读 v14 缺失的登记证据。旧共享键保持只读。"""
from base64 import urlsafe_b64encode, urlsafe_b64decode
from datetime import datetime
import json

# Kit 发布器从同一检出独立装载纯核验函数，不引入操作包的命令入口。
if 'CommandError' not in globals():
    from delivery import CommandError


def require(ok, message):
    if not ok:
        raise CommandError(message)


def instant(value):
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        require(stamp.tzinfo, '旧等待时间缺少时区')
        return stamp
    except (ValueError, TypeError, AttributeError) as error:
        raise CommandError('缺少旧等待的有效时间') from error


def one(rows, message):
    matches = list(rows)
    require(len(matches) == 1, message)
    return matches[0]


def parse(raw):
    require(isinstance(raw, str), '旧等待缺少原登记字符串')
    row = json.loads(raw)
    fields = {'registered', 'stage', 'owner', 'run', 'source', 'reason', 'digest', 'revision', 'at'}
    require(isinstance(row, dict) and set(row) == fields and type(row['revision']) is int
            and all(isinstance(row[k], str) and row[k].strip() for k in fields - {'at', 'revision'})
            and (row['at'] is None or instant(row['at']) > instant(row['registered']))
            and len(row['reason']) <= 100 and json.dumps(row, ensure_ascii=False) == raw,
            '旧等待已消费、被改写或格式不符，禁止重放')
    return row


def property_matches(current, key, fields):
    # 活动只存展示值。选项名、拼接列表、截断文本等不能反推原始值。
    if fields['op'] == 'cleared':
        return key not in current and 'value' not in fields
    value, shown = current.get(key), fields.get('value')
    kind = fields.get('property_type')
    if kind == 'checkbox' and type(value) is bool:
        return shown == json.dumps(value)
    return (kind in ('text', 'date', 'url') and isinstance(value, str)
            and len(value) <= 120 and value == value.strip() and shown == value)


def revision_checkpoint(card, flow, history, block, fingerprint):
    """管理员查验原运行的前后回执后，将完整登记前缀锁在受管工程流程。"""
    prefix = history[:history.index(block) + 1]
    facts = [[e.get(k) for k in ('id', 'type', 'actor_id', 'actor_type', 'action', 'details',
              'source_task_id', 'created_at', 'updated_at', 'revision', 'content', 'parent_id')]
             for e in prefix]
    identity = [card[k] for k in ('workspace_id', 'project_id', 'id', 'assignee_id',
                                  'title', 'description_revision', 'description', 'properties')]
    proof = fingerprint([identity, flow['id'], card['metadata']['kit_external_wait'], facts])
    encoded = urlsafe_b64encode(bytes.fromhex(proof)).decode('ascii').rstrip('=')
    return f'[wc1:{encoded}]'


def registration_revision(card, before, *, pinned=False):
    # 普通字段更新只推进一次。存量记录先记录换列，再记录同一更新的描述。
    # 没有事务 ID，不能从两行时间相近或相远猜测是否独立提交。
    statuses = set()
    count = descriptions = 0
    properties = {}
    for row in before:
        action = row.get('action')
        if action in ('status_changed', 'description_updated', 'property_changed'):
            require(row['type'] == 'activity' and row['actor_type'] in ('member', 'agent')
                    and isinstance(row.get('actor_id'), str) and row['actor_id'].strip(),
                    '缺少修订作者，无法核实独立写入')
        if row['type'] == 'comment' or action == 'created':
            count += 1
        elif action == 'status_changed':
            statuses.add(row['actor_id'])
            count += 1
        elif action == 'description_updated':
            require(row['details'] == {} and (pinned or row['actor_id'] not in statuses),
                    '无法排除合并更新或协作编辑，须查原卡写入回执')
            descriptions += 1
        elif action == 'property_changed':
            # 批量写也对每个实际变更的键执行独立 UPDATE。无法用当前值印证时不计。
            fields = row['details']
            key, op = fields['property_id'], fields['op']
            require(key and op in ('set', 'cleared') and key not in properties,
                    '属性多次写入或来源不明，须查原卡写入回执')
            properties[key] = fields
        # pr_auto_complete_changed 写在独立的 PR 设置表，不推进 issue.revision。
    require(type(card.get('description_revision')) is int and card['description_revision'] == descriptions,
            '描述修订与独立更新轨迹不符，须查原卡写入回执')
    require(all(property_matches(card['properties'], key, fields) for key, fields in properties.items()),
            '属性现状与原卡轨迹不符')
    return count + descriptions + len(properties)


def check_history(card, history, now):
    require(history and history[0].get('action') == 'created'
            and instant(history[-1]['created_at']) <= now
            and sum(e.get('action') == 'created' for e in history) == 1
            and len({e['id'] for e in history}) == len(history)
            and sum(e['type'] == 'comment' for e in history) < 2000
            and all(instant(a['created_at']) <= instant(b['created_at']) for a, b in zip(history, history[1:])),
            '旧等待轨迹缺失、重复或可能截断，请查原卡')
    status = None
    for row in history:
        require(row['id'] and row.get('issue_id', card['id']) == card['id']
                and row.get('workspace_id', card['workspace_id']) == card['workspace_id']
                and ((row['type'] == 'activity' and row.get('action'))
                     or (row['type'] == 'comment' and not row.get('action') and not row.get('deleted_at')
                         and row.get('actor_id') and row.get('actor_type') and row.get('revision', 0) >= 1)),
                '旧等待轨迹来源不完整或冲突')
        if row.get('updated_at'):
            require(instant(row['created_at']) <= instant(row['updated_at']) <= now, '原卡轨迹更新时间冲突')
        if row.get('action') == 'status_changed':
            src, dest = row['details']['from'], row['details']['to']
            require(isinstance(src, str) and src.strip() and isinstance(dest, str) and dest.strip()
                    and src != dest and (status is None or src == status), '原卡换列轨迹不连续')
            status = dest
    require(status == card['status'], '原卡现状与换列历史不符')


def path_signature(rows):
    # 忽略成员头像、显示名称等展示字段。
    return [[row.get(k) for k in ('id', 'action', 'created_at', 'actor_type', 'actor_id', 'details')]
            for row in rows]


def bind(card, wait, history, fingerprint, observed_path, now, flow=None):
    # 存量记录每次元数据变更都推进修订，但没有逐键历史。独立从创建算起，
    # 不以共享键自报的 revision 为起点，防止改写者同时把它向前挪一位。
    check_history(card, history, now)
    registered = instant(wait['registered'])
    changes = [e for e in history if e.get('action') in ('created', 'status_changed', 'assignee_changed')]
    require(path_signature(changes[-3:]) == path_signature(observed_path),
            '原卡完整时间线和换列记录冲突，停止恢复')
    restored = card['status'] == wait['stage']
    require(card['status'] == 'blocked' or restored, '旧等待已离开原阶段')
    pos = len(changes) - (2 if restored else 1)
    require(pos >= 1, '旧等待缺少原阶段和阻塞记录')
    anchor, block = changes[pos-1:pos+1]
    # CLI 时间线精确到秒，登记含微秒。只容许同秒取整，不向前放宽一整秒。
    start = registered.replace(microsecond=0)
    blocked = instant(block['created_at'])
    require(instant(anchor['created_at']) <= registered
            and (blocked >= registered or blocked == start)
            and (anchor['action'] != 'status_changed' or anchor['details']['to'] == wait['stage'])
            and not any(e.get('action') == 'status_changed' and e['details']['to'] == 'blocked'
                        and instant(e['created_at']) >= start for e in changes[:pos])
            and block['action'] == 'status_changed' and block['actor_type'] == 'agent'
            and block['actor_id'] == wait['owner'] and block['details']['from'] == wait['stage']
            and block['details']['to'] == 'blocked', '原席阻塞轨迹不符')
    idx = history.index(block)
    before, after = history[:idx], history[idx+1:]
    require(not any(e.get('action') in ('assignee_changed', 'project_changed', 'title_changed',
                                         'description_updated') and instant(e['created_at']) >= start
                    for e in history), '旧等待后归属或原文有变化')
    # 登记写入与转入 Blocked 是两次请求，期间的评论不能充作登记前证据。
    # 存量时间线只到秒，同秒不能确定写入先后。也不能用登记值反证先后。
    require(all(instant(e['created_at']) < start for e in before
                if e['type'] == 'comment' or e.get('action') in
                ('created', 'status_changed', 'description_updated', 'property_changed')),
            '旧登记与阻塞之间有未核实写入，保留原卡查证')
    # 只为受管工程原帖接受经管理员复查并固定的修订前缀。仍须逐项算出登记修订，
    # 不允许重复属性、增删正文、时间不明、附带定时器或已变更的原件。
    pinned = False
    lines = ((flow or {}).get('description') or '').rstrip().splitlines()
    if (lines and lines[-1] == '[workbench workflow key: kit-engineering]' and not wait['at']
            and any(s.startswith(('[wc1:', '[workbench wait checkpoint: ')) for s in lines)
            and not flow.get('is_default') and flow['workspace_id'] == card['workspace_id']
            and card['project_id'] in flow['project_ids']):
        marker = revision_checkpoint(card, flow, history, block, fingerprint)
        raw = urlsafe_b64decode(marker[5:-1] + '=').hex()
        legacy = f'[workbench wait checkpoint: {raw}]'
        pinned = lines.count(marker) + lines.count(legacy) == 1
        if legacy in lines:
            marker = legacy
        if pinned:
            wait['checkpoint'] = marker
    count = registration_revision(card, before, pinned=pinned)
    require(not any(e.get('action') == 'property_changed' for e in after), '登记后属性已变化')
    receipts = sum(k in wait for k in ('consumed', 'dispatch', 'sealed'))
    comments = sum(e['type'] == 'comment' for e in after)
    require(count == wait['revision'] and card['revision'] == count + 2 + comments + receipts + int(restored),
            '旧等待修订无法逐项核清，保留原卡查证')
    wait.update(anchor=anchor['id'], block=block['id'], blocked_at=block['created_at'])
    # 换列后过滤查询只保留最后三行，使用阻塞之前和阻塞本身两行比较。
    wait['blocked_path'] = path_signature([anchor, block])
    if wait['at']:
        created = one((e for e in after if e.get('action') == 'wakeup_created'
                       and e['actor_id'] == wait['owner']), '旧定时登记不唯一')
        rule = created['details']['wakeup']
        triggered = one((e for e in after if e.get('action') == 'wakeup_triggered'
                         and e['details']['wakeup']['id'] == rule['id']), '缺少唯一原生定时触发')
        event = triggered['details']
        require(created['actor_type'] == 'agent' and rule['kind'] == 'at' and rule['mode'] == 'once'
                and rule['agent_id'] == wait['owner'] and triggered['actor_type'] == 'system'
                and instant(rule['next_fire_at']) == instant(wait['at']).replace(microsecond=0)
                and event['wakeup'] == rule and event['events'] == ['time.due'] and event['count'] == 1
                and instant(triggered['created_at']) >= instant(wait['at']),
                '旧定时事件已变化、未到期或非计划触发')
        wait.update(wake=rule['id'], fired=event['task_id'], scheduled=created['created_at'],
                    creator=rule.get('created_by'), creator_agent=rule.get('created_by_agent_id'),
                    fired_at=triggered['created_at'])
    else:
        root = one((e for e in before if e['id'] == wait['source']), '旧等待缺少登记前的原帖')
        require(root['type'] == 'comment' and root['actor_type'] == 'agent' and root['actor_id'] == wait['owner']
                and root.get('source_task_id') == wait['run'] and not root.get('parent_id')
                and root['revision'] == 1 and not root.get('deleted_at')
                and instant(root['created_at']) <= registered, '旧等待原帖已失效或不属登记运行')
        answers = {e['id']: fingerprint([e['id'], e['actor_id'], e['revision'], e['created_at'], e['content'],
                                            e.get('updated_at')])
                   for e in after if e['type'] == 'comment' and e.get('parent_id') == root['id']
                   and e.get('actor_type') == 'member' and not e.get('deleted_at')}
        wait.update(thread=fingerprint([root['revision'], root['content']]), posted=root['created_at'],
                    post_updated=root.get('updated_at'), answers=answers)


def provenance(run):
    attr = run.get('attribution') or {}
    return [{k: run[k] for k in ('kind', 'created_at', 'attempt', 'trigger', 'trigger_thread_id',
             'trigger_author_type', 'trigger_comment_revision', 'coalesced_comment_ids',
             'started_at', 'retry_of_task_id', 'rerun_of_task_id') if k in run},
            {k: attr.get(k) for k in ('source', 'precise', 'evidence', 'retry_of_task_id',
             'rerun_of_task_id', 'delegated_from_task_id', 'rule_version_id')},
            [(attr.get(k) or {}).get('id') for k in ('initiator', 'originator')]]


def check_registration_run(wait, old):
    start, end = instant(old['started_at']), instant(old['completed_at'])
    require(old['status'] == 'completed'
            and instant(old['created_at']) <= start <= instant(wait['registered']) <= end
            and start <= instant(wait['blocked_at']) <= end
            and (start <= instant(wait['posted']) if not wait['at']
                 else instant(wait['blocked_at']) <= instant(wait['scheduled']) <= end),
            '未证实旧登记运行已完成及阻塞归属')
    return end


def registration(card, raw, history, fingerprint, path, now, run, flow=None):
    row = parse(raw)
    bind(card, row, history, fingerprint, path, now, flow)
    check_registration_run(row, run)
    return row


def event(wait, run, runs, source, trigger, now):
    def lookup(key):
        match = one((r for r in runs if r['id'] == key), '旧等待缺少唯一原运行')
        require(all(match[k] == run[k] for k in ('workspace_id', 'issue_id', 'agent_id')), '原运行已易主')
        return match

    old = lookup(wait['run'])
    end = check_registration_run(wait, old)
    require([r['id'] for r in runs if r['status'] in ('queued', 'dispatched', 'running',
            'waiting_local_directory')] == [run['id']], '查回时存在其他在途运行')
    active = lookup(run['id'])
    require(active['status'] == 'running' and not active.get('completed_at')
            and trigger(active) == trigger(run), '在途运行和完整历史的当前归属或触发不符')
    original = lookup(wait.get('consumed', run['id']))
    if original['id'] != run['id']:
        attr = run.get('attribution') or {}
        completed = instant(original['completed_at'])
        require(original['status'] in ('completed', 'failed') and run.get('kind') == 'direct'
                and instant(original.get('started_at', original['created_at'])) <= completed <= instant(run['created_at'])
                and run.get('trigger', 'direct') == 'direct' and not run.get('wakeup_id')
                and not any(run.get(k) for k in ('trigger_comment_id', 'trigger_thread_id',
                             'trigger_author_type', 'trigger_comment_revision'))
                and attr.get('precise') is True and attr.get('source') == 'direct_human'
                and not attr.get('rule_version_id') and not attr.get('delegated_from_task_id')
                and attr['initiator']['id'] and attr['initiator']['id'] == attr['originator']['id']
                and attr.get('evidence') == dict(kind='issue_assignment', ref_id=run['issue_id']),
                '仅允许原席查回已消费事件')
    for item in (original, run):
        attr = item.get('attribution') or {}
        created = instant(item['created_at'])
        require((item['status'] != 'running' or not item.get('completed_at'))
                and created <= instant(item.get('started_at', item['created_at'])) <= now
                and item.get('attempt') == 1 and not any(item.get(k) for k in
                ('wakeup_system_rule', 'wakeup_joined', 'autopilot_id', 'autopilot_run_id', 'coalesced_comment_ids'))
                and not any(row.get(k) for row in (item, attr) for k in ('retry_of_task_id', 'rerun_of_task_id')),
                '旧等待不接受重试、重跑或合并触发')
    attr = original['attribution']
    when = instant(original['created_at'])
    require(attr['precise'] is True and not attr.get('rule_version_id')
            and end <= when <= instant(run['created_at']) <= now,
            '未核实事件来源或触发时间')
    if wait['at']:
        actor, kind = source['created_by'], 'issue_wakeup'
        scheduled, fired = instant(wait['scheduled']), instant(wait['fired_at'])
        created = instant(source['created_at'])
        updated = instant(source['updated_at'])
        require(instant(wait['registered']) <= created <= end and created <= instant(wait['at'])
                and scheduled in (created, created.replace(microsecond=0))
                and fired <= updated <= now and instant(source.get('last_fired_at', wait['fired_at'])) == fired
                and source.get('created_by_agent') is True
                and source.get('source_agent_id') == wait['owner']
                and wait['creator'] == actor and wait['creator_agent'] == wait['owner'],
                '定时原件与登记、触发时间或归属冲突')
        instruction = ('Kit wait ' + wait['run'] +
                       '。按平台操作包 references/engineering-waits.md 重读原等待记录和实物。只恢复原阶段。')
        require(original['kind'] == 'direct' and original.get('trigger', 'wakeup') == 'wakeup'
                and not any(original.get(k) for k in ('trigger_comment_id', 'trigger_thread_id',
                            'trigger_author_type', 'trigger_comment_revision'))
                and source['instruction'] == instruction and not source.get('next_fire_at')
                and original.get('wakeup_id') == wait['wake'] == source['id']
                and original['id'] == wait['fired'] and attr['source'] == 'trigger_owner'
                and attr.get('delegated_from_task_id') == wait['run'] and source['revision'] == 1
                and source['workspace_id'] == run['workspace_id'] and source['fire_count'] == 1
                and not source.get('disabled_at') and not source.get('last_error')
                and not source.get('paused_reason') and not source.get('parent_comment_id')
                and instant(wait['scheduled']) <= instant(wait['at']) <= when
                and end <= instant(wait['fired_at']) <= when, '旧定时规则已变化或来源不符')
    else:
        actor, kind = source['author_id'], 'comment'
        require(original['kind'] == 'comment' and not original.get('wakeup_id')
                and original.get('trigger_comment_id') == source['id'] and source['revision'] == 1
                and original.get('trigger_thread_id', wait['source']) == wait['source']
                and original.get('trigger_comment_revision', 1) == 1
                and original.get('trigger_author_type', 'member') == 'member'
                and original.get('trigger', 'comment') == 'comment'
                and attr['source'] == 'direct_human' and not attr.get('delegated_from_task_id')
                and end <= instant(source['created_at']) <= when, '旧等待答复非本次原生触发或已修改')
    require(actor and attr['initiator']['id'] == attr['originator']['id'] == actor
            and attr['evidence'] == dict(kind=kind, ref_id=source['id']), '旧等待实际触发者或来源不符')
    clock = [source['created_at'], source['updated_at'], source.get('last_fired_at')] if wait['at'] else None
    return [clock, wait['legacy'], wait['block'], wait['blocked_at'], wait.get('original_proof', wait['digest']), old['id'],
            old['started_at'], old['completed_at'], wait.get('posted'), wait.get('post_updated'), wait.get('scheduled'),
            wait.get('fired_at'), trigger(original)]


def confirm_sender(wait, transition, runs, current, trigger, now):
    sender = one((r for r in runs if r['id'] == wait['sender']), '无法核实实际换列运行')
    require(all(sender[k] == current[k] for k in ('workspace_id', 'issue_id', 'agent_id'))
            and trigger(sender) == tuple(wait['sender_trigger']), '实际换列运行的来源已变化')
    end = now
    if sender['id'] != current['id']:
        end = instant(sender['completed_at'])
        require(sender['status'] in ('failed', 'completed') and end <= instant(current['created_at']),
                '原换列运行尚未结束或接管时间矛盾')
    else:
        require(sender['status'] == 'running', '换列运行已结束')
    require(instant(sender.get('started_at', sender['created_at'])).replace(microsecond=0)
            <= instant(wait['sealed_at']) <= instant(transition['created_at']) <= end <= now,
            '换列时间不在原发送窗口内，只查原卡，不得重发')
