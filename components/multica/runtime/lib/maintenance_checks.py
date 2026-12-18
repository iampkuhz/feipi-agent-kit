"""只在 General 原卡当前运行内换列。自动检查有独立前置卡时登记一次结束条件。"""
from datetime import datetime, timezone
import os
import json
from pathlib import Path
from runpy import run_path
from tempfile import NamedTemporaryFile
import subprocess
import time
from uuid import UUID

from lib.bindings import require
from lib.cli import CommandError, in_task_context, run_json
from lib.project_run import checkout_path, current_task, launch_id
from lib.maintenance_review import recheck, review_receipt, submission_key
from lib.maintenance_recovery import (DECISIONS, MAX_RETURNS, SKILL, WAKE, binding, evaluate, fingerprint, registered_check,
                                      review_key, verified)


GENERAL_REVIEW = run_path(str(SKILL / 'scripts/general_review.py'))


def update(client, *args):
    return run_json([client.cli, 'issue', *args, '--output', 'json'])


def save_intent(path, data):
    """同目录原子替换私有记录。"""
    with NamedTemporaryFile('w', dir=path.parent, delete=False) as out:
        json.dump(data, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def thread(client, key, root):
    """按根评论的回复数读齐所有页，包括已解决讨论及较早的回复。"""
    ref, count = root['id'], root.get('reply_count')
    require(type(count) is int and count >= 0, '无法确认回复数量')
    if not count and not root.get('content_truncated'):
        return [root]
    rows, cursor = {}, ()
    while True:
        page = client('issue', 'comment', 'list', key, '--thread', ref, '--tail', '30', *cursor)
        roots = [row for row in page if row['id'] == ref]
        require(len(roots) == 1 and roots[0].get('reply_count', count) == count
                and all(roots[0].get(k) == root.get(k) for k in
                ('issue_id', 'author_type', 'author_id', 'revision')), '原帖在回查期间变化')
        replies = [row for row in page if row['id'] != ref]
        for row in replies:
            require(row['id'] not in rows, '回复分页重复，须重新回查')
            rows[row['id']] = row
        if len(rows) == count:
            return [roots[0], *rows.values()]
        require(replies and len(rows) < count, '回复清单变化或不完整')
        oldest = min(replies, key=lambda row: (row['created_at'], row['id']))
        cursor = ('--before', oldest['created_at'], '--before-id', oldest['id'])


def member_inputs(client, card):
    key = card['id']
    observed, comments = {}, {}
    if card.get('creator_type') == 'member':
        observed[key] = (card['creator_id'], card['description_revision'], DECISIONS['digest'](card['description']))
    scan = ('issue', 'comment', 'list', key, '--roots-only', '--summary')
    roots = client(*scan)
    require(isinstance(roots, list), '未取得原卡评论清单')
    for root in roots:
        require(root.get('issue_id') == key, '评论不属于原卡')
        if root.get('author_type') != 'member' and root.get('reply_count') == 0:
            continue
        for item in thread(client, key, root):
            ref = item['id']
            require(item.get('issue_id') == key and str(UUID(ref)) == ref, '原卡评论定位不符')
            if item['author_type'] == 'member':
                require(ref not in observed and not item.get('content_truncated')
                        and type(item.get('revision')) is int, '成员输入不完整或重复')
                comments[ref] = item
                observed[ref] = (item['author_id'], item['revision'], DECISIONS['digest'](item['content']))
    # 读页期间可能插入回复，旧总数恰等于页长也不能当成已读齐。
    require(client(*scan) == roots, '回查期间原帖或回复变化，运行方须刷新后重核')
    return observed, comments


def verify_sources(client, card, sources, workflow):
    """原生 CLI 刷新完整输入，语义只取运行方独立核实的私有清单。"""
    observed, comments = member_inputs(client, card)
    try:
        expected = DECISIONS['general_sources'](sources, card['id'], workflow)
    except ValueError as exc:
        raise CommandError(str(exc)) from exc
    changed = sorted(ref for ref in observed.keys() | expected.keys() if observed.get(ref) != expected.get(ref))
    require(not changed, '已刷新原卡，运行方须重核新增、更正或缺失的成员输入，不索取审批。'
            + '、'.join(ref for ref in changed if ref in observed))
    return comments


def check_return_run(active, anchor):
    """每次在途查询单独验投递，不改变撤回等待已保存的提交指纹。"""
    try:
        GENERAL_REVIEW['single_trigger'](active, anchor)
    except (ValueError, KeyError, TypeError) as exc:
        raise CommandError(f'接回投递不符，保留原卡，核对回帖 {anchor}。{exc}') from exc


def local_gate(client, card, run, record, *, review_anchor=None):
    """从实际项目资源找交付目标，检查点不能指定另一个仓库。"""
    if record.get('scope') != 'implement' or record.get('delivery') == 'non_code':
        return
    resources = client('project', 'resource', 'list', card['project_id'])
    local = [item for item in resources if item['resource_type'] == 'local_directory']
    bound = [item for item in local
             if os.path.lexists(Path(item['resource_ref']['local_path']).parent / 'local-delivery.json')]
    if bound or record.get('delivery') == 'local':
        require(len(bound) == len(local) == 1 and bound[0].get('id'), '缺少唯一的本地交付绑定')
        repo = checkout_path(bound[0])
        delivery = run_path(str(SKILL / 'scripts/local_delivery.py'))
        identity = delivery['project_identity'](repo)
        require(identity.get('launch') == launch_id(repo, bound[0]), '交付副本与运行目录不符')
        proof = delivery['gate'](repo, dict(card, delivery_resource=bound[0]['id']), run, client)
        require(proof['head'] == record['artifact'], '验收候选与本地交付不符')
        active = client('issue', 'runs', card['id'], '--active')
        require(len(active) == 1 and active[0]['id'] == run and active[0]['status'] == 'running'
                and active[0]['agent_id'] == card['assignee_id'] and active[0]['issue_id'] == card['id']
                and active[0]['workspace_id'] == card['workspace_id'], '交付运行不符')
        if review_anchor:
            check_return_run(active[0], review_anchor)
        require(delivery['check_launch'](repo, identity, active[0], client) == bound[0]['id'],
                '交付资源已切换')
        return proof


def independent_return(client, card, run, record, sources, *, delivery=None):
    """仅允许原卡实际回传推进验收，离线 review 字段不能单独放行。"""
    gate = GENERAL_REVIEW
    lead = card['assignee_id']
    require(record.get('operator') == lead and record.get('reviewer'), '缺原负责人或指定的独立验证席')
    try:
        gate['authorize'](DECISIONS, record, sources, record['reviewer'])
        expected = dict(record, issue=card['id'], project=card['project_id'], revision=card['revision'])
        receipt = gate['verify_return'](client, (client.workspace, lead, run), expected, record['reviewer'],
                                        delivery=delivery)
    except (ValueError, KeyError, TypeError) as exc:
        raise CommandError(f'独立回传未证实，保留原卡。{exc}') from exc
    require(receipt == record.get('review'), '原线程证据与检查点不符')
    return receipt


def advance(client, checkpoint, now, scope, write=update, journal=None, *, sources=(), started=None):
    if started is None:
        started = time.monotonic()

    def unexpired(deadline):
        # 系统时钟前跳立即生效，回拨不能延长本轮凭证。保留起点的亚秒精度。
        return max(now + (time.monotonic() - started), time.time()) < deadline

    record = checkpoint['record']
    tied = record['binding']
    pid, key, run = tied['project_id'], tied['id'], checkpoint['current_run']
    lead, version = scope(client, pid)
    require(in_task_context() and current_task() == run and lead == os.environ.get('MULTICA_AGENT_ID')
            and tied['workspace_id'] == client.workspace and record.get('workflow') == version,
            '须由当前项目 General 负责人执行，流程指纹必须与接手时一致')

    def read():
        item = client('issue', 'get', key)
        require(item['id'] == key and item['project_id'] == pid and item['workspace_id'] == client.workspace
                and item['assignee_id'] == lead and item['assignee_type'] == 'agent'
                and item['blocked_count'] == 0, '原卡身份或依赖发生变化')
        return item

    def sole_run():
        active = client('issue', 'runs', key, '--active')
        require(current_task() == run and len(active) == 1 and active[0]['id'] == run and active[0]['agent_id'] == lead
                and active[0]['status'] == 'running', '只允许原卡当前唯一运行')
        if review_anchor:
            check_return_run(active[0], review_anchor)
        return active

    def wakeups():
        return client('issue', 'wakeup', 'list', key)

    card = read()
    require(card['status'] in ('todo', 'in_progress', 'in_review', 'blocked'), '原卡阶段不允许推进')
    review_anchor = None
    active = sole_run()
    submission = submission_key(active[0])
    wakes = wakeups()
    sources = DECISIONS['current_sources'](sources)
    comments = verify_sources(client, card, sources, version)
    require(binding(card, lead) == tied and fingerprint(card['description']) == record['description'],
            '旧阶段、旧正文或旧版本')
    decision = evaluate(card, lead, active, wakes, record, now, run, sources=sources)
    require(decision['reason'] != 'check_sources', '运行方须重核当前原件与决定条目，不索取审批或放行')
    mandated = DECISIONS['source'](record, 'independent', kinds=('user', 'rule'),
                                   sources=sources, boundary=True)
    require(not mandated or record.get('independent') is True, '原件要求独立验证，不能改作自验')
    if card['status'] == 'in_progress' and record.get('independent') is True:
        require(not (record.get('review') or {}).get('evidence'), '不能复用旧回传送审，先核对新候选')
    independent = card['status'] == 'in_review' and record.get('independent') is not False
    if independent and decision['reason'] == 'await_independent' and (record.get('review') or {}).get('action') == 'revise':
        decision = dict(reason='independent_revision', target='in_progress')
    target = decision.get('target')
    source = record.get('check_source')
    # 纯判断可消费现场重验的同步检查，跨 Run 写回必须证明异步来源。
    registered = registered_check(wakes, record)
    route = decision.get('review_for', record.get('review_for'))
    if card['status'] == 'in_review' and (registered or route == 'checks'):
        require(source and record.get('event')
                and record.get('check_expires') and registered,
                '检查续接缺少原登记、来源或事件，先查原始回执')
    register = (target == 'in_review' and decision.get('review_for') == 'checks'
                and record.get('gates_passed') is False and record.get('risk') == 'low'
                and record.get('automatic') is True and source)
    allowed = {'todo': {'start': ('in_progress',)},
               'in_progress': {'review': ('in_review',)},
               'in_review': {'continue_stage': ('in_progress',), 'new_scope': ('in_progress',),
                             'revise': ('in_progress',), 'independent_revision': ('in_progress',),
                             'verified': ('done',), 'accepted': ('done',)},
               'blocked': {'resume': ('todo', 'in_progress', 'in_review')}}
    require(target in allowed[card['status']].get(decision['reason'], ()),
            '没有可自动执行的状态变更，核实决定或门禁')
    if independent and decision['reason'] != 'revise':
        review_anchor = (record.get('review') or {}).get('evidence')
        require(review_anchor, '缺少原线程独立回传')
        check_return_run(active[0], review_anchor)
    resuming = decision['reason'] == 'resume'
    if resuming:
        # 外部答复和定时事件由操作包 wait.py 独占消费，不能凭离线 event 另行恢复。
        wait, event = record['wait'], record['event']
        require(wait['kind'] == 'dependency' and not source, '答复和定时等待须从原登记入口恢复')
        source = wait['source']
        require(str(UUID(source)) == source and source != key and event.get('issue') == key
                and event.get('run') == run, '恢复凭证不属于原卡或当前运行')
        other = client('issue', 'get', source)
        require(other['workspace_id'] == client.workspace and other['id'] == source
                and other['project_id'] == pid and other['status'] == 'done'
                and type(event.get('revision')) is int and event['revision'] == other['revision'],
                '前置卡归属、交付或修订不符')
    if target == 'in_review' and decision.get('review_for') == 'checks':
        require(register, '须先确定唯一自动检查来源，其他检查沿原项目门禁')
    local = route == 'local' and card['status'] in ('in_progress', 'in_review')
    # 仅为已满足本地验收条件的交付物保留撤回等待的依据。
    retain = (card['status'] == 'in_progress' and route == 'acceptance' and not source
              and verified(record) and record.get('automatic') is True
              and record.get('risk') == 'low' and record.get('independent') is False)
    updated = pause = None
    if local or retain:
        require(journal, '同一运行验收须保留提交记录')
        path = Path(str(journal) + '.review')
        if card['status'] == 'in_review':
            require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
                    and not path.stat().st_mode & 0o077, '未找到原运行私有验收记录')
            prior = json.loads(path.read_text())
            updated, pause = recheck(record, prior, active[0], sources, comments, card)
    consuming = card['status'] == 'in_review' and bool(source)
    if register or consuming:
        require(str(UUID(source)) == source and source != key, '检查来源须是独立前置卡')
        other = client('issue', 'get', source)
        require(other['workspace_id'] == client.workspace and other['id'] == source
                and other['project_id'] == pid and other['status'] != 'cancelled', '前置归属或状态不符')
        if register:
            expires = record['check_expires']
            require(type(expires) is int and expires > now and not registered and not card.get('blocked_by'),
                    '到期、已有入口或曾登记检查，先查原记录')
            deadline = datetime.fromtimestamp(expires, timezone.utc).isoformat()
            # 仅传递脱敏关联键。前置到达 done 仍须复读实际产物。
            marker = fingerprint([key, source, record['version'], record['artifact'], version, expires])
            instruction = (f'General 自动检查 [{review_key(record)}] {marker}。先读取项目 Workflow 的 Todo 指令。'
                           f'仅复核本卡和前置 {source} 的当前版本、有效成果和授权。'
                           '取消、过期、旧事件只诊断，不放行。完成门禁后按原范围续接，不重派。')
        else:
            event = record['event']
            marker = fingerprint([key, source, record['version'], record['artifact'], version,
                                  record['check_expires']])
            links = [w for w in wakes if marker in (w.get('instruction') or '')]
            require(len(links) == 1 and links[0]['enabled'] is False
                    and links[0]['agent_id'] == lead and links[0]['id'] == event['wakeup'],
                    '本版未查到原唤醒记录')
            receipts = client('issue', 'wakeup', 'runs', key, links[0]['id'])
            require(any(run in (r.get('task_id'), r.get('run_id')) for r in receipts),
                    '当前 Run 并非原检查唤醒')
            require(other['status'] == 'done' and event['revision'] == other['revision']
                    and event['expires'] == record['check_expires'] and event.get('evidence')
                    and event['evidence'] in record['checks'], '前置尚未验收或已变化')
    if register:
        require(journal, '须提供私有登记文件以查回换列和唤醒')
        verify_sources(client, card, sources, version)
        journal = Path(journal)
        if journal.exists():
            require(journal.is_file() and not journal.is_symlink() and not journal.stat().st_mode & 0o077,
                    '必须提供私有登记文件')
            prior = json.loads(journal.read_text())
            require(prior['state'] == 'registered' and prior['issue'] == key and prior['marker'] != marker
                    and any(w['id'] == prior['wakeup'] and w['enabled'] is False for w in wakes),
                    '已有等待意图，先核对登记和 Run，不重复写入')
        intent = dict(issue=key, owner=lead, source=source, stage='in_review', run=run,
                      expires=expires, marker=marker, state='prepared')
        save_intent(journal, intent)
    require(scope(client, pid) == (lead, version) and submission_key(sole_run()[0]) == submission
            and wakeups() == wakes and read() == card, '写入前发生漂移')
    require(verify_sources(client, card, sources, version) == comments, '写入前原始评论变化')
    if retain or updated:
        require(submission_key(sole_run()[0]) == submission and read() == card, '触发归属或原卡变化')
    if updated:
        require(json.loads(path.read_text()) == prior, '验收记录发生变化')
        if updated != prior:
            save_intent(path, updated)
        if pause:
            return pause
    if consuming or resuming:
        require(client('issue', 'get', source) == other, '写入前检查来源变化')
    if consuming or resuming or register:
        deadline_epoch = wait['expires'] if resuming else record['check_expires']
        if not unexpired(deadline_epoch):
            if register:
                save_intent(journal, dict(intent, state='expired_before_status'))
            raise CommandError('写入前凭证已过期，未提交换列')
    # 仅使用现场核实的本地回执。检查点不能指定回写前的修订。
    delivery = local_gate(client, card, run, record, review_anchor=review_anchor) if target == 'done' else None
    if review_anchor:
        expected = 'revise' if decision['reason'] == 'independent_revision' else 'pass'
        receipt = independent_return(client, card, run, record, sources, delivery=delivery)
        require(receipt['action'] == expected, '原线程复核结论不支持本次换列')
        if expected == 'revise':
            count = len(receipt['independent_evidence'])
            require(count <= MAX_RETURNS, f"独立退修已达上限 {MAX_RETURNS}，原席保留 In Review，"
                    f"核对回帖 {receipt['evidence']}、范围及修订依据后再继续，不新增人审")
            decision['independent_returns'] = count
        if delivery is not None:
            require(local_gate(client, card, run, record, review_anchor=review_anchor) == delivery,
                    '接回时本地交付发生变化')
        require(read() == card and submission_key(sole_run()[0]) == submission, '接回时原卡或触发变化')
    try:
        write(client, 'status', key, target, '--no-start')
    except (CommandError, OSError, subprocess.SubprocessError):
        pass
    # 原生换列无预期修订参数。多出的修订即使目标列相同也不能视为本次验收成功。
    try:
        after = read()
        require(after['status'] == target and after['revision'] == card['revision'] + 1
                and after['description'] == card['description']
                and after.get('description_revision') == card.get('description_revision'),
                f"预期 {target} r{card['revision'] + 1}，实际 {after['status']} r{after['revision']}")
        require(verify_sources(client, after, sources, version) == comments and read() == after,
                '换列后原始输入或修订变化')
    except (CommandError, OSError, subprocess.SubprocessError, KeyError, TypeError) as exc:
        raise CommandError(f'换列回读冲突，查证原卡、成员输入与实际副作用，禁止重发或自动回滚。{exc}') from exc
    result = dict(decision, binding=binding(after, lead))
    if (local or retain) and target == 'in_review':
        receipt = review_receipt(record, run, result['binding'], sources, retain, after, comments, submission)
        save_intent(path, receipt)
    if updated:
        save_intent(path, dict(updated, confirmed=result['binding']))
    if register:
        intent.update(binding=result['binding'])
        save_intent(journal, intent)
        verify_sources(client, after, sources, version)
        require(sole_run() and wakeups() == wakes and scope(client, pid) == (lead, version)
                and binding(read(), lead) == result['binding'], '登记前阶段或接手者变化')
        if not unexpired(expires):
            save_intent(journal, dict(intent, state='expired_before_wakeup'))
            raise CommandError('已确认换列至 in_review，凭证过期未创建唤醒。查回原卡和登记记录，禁止重发')
        try:
            write(client, 'wakeup', 'create', key, '--agent-id', lead, '--mode', WAKE['checks']['mode'],
                  '--until-issue', source, '--until-issue-state', WAKE['checks']['until'], '--expires-at', deadline,
                  '--on-timeout', WAKE['checks']['timeout'], '--instruction', instruction)
        except (CommandError, OSError, subprocess.SubprocessError):
            pass
        matches = [w for w in wakeups() if marker in (w.get('instruction') or '')]
        require(len(matches) == 1 and matches[0]['agent_id'] == lead and matches[0]['mode'] == 'once',
                '未核实唯一原生唤醒，查回原登记，禁止重复创建')
        result.update(wakeup=matches[0]['id'], binding=binding(read(), lead))
        save_intent(journal, dict(intent, state='registered', wakeup=result['wakeup']))
    return result
