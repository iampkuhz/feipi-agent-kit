"""只在 General 原卡当前运行内换列。自动检查有独立前置卡时登记一次结束条件。"""
from datetime import datetime, timezone
import os
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import subprocess
from uuid import UUID

from lib.bindings import require
from lib.cli import CommandError, in_task_context, run_json
from lib.project_run import current_task
from lib.maintenance_recovery import DECISIONS, WAKE, binding, evaluate, fingerprint, registered_check, review_key


def update(client, *args):
    return run_json([client.cli, 'issue', *args, '--output', 'json'])


def save_intent(path, data):
    """同目录原子替换私有记录。"""
    with NamedTemporaryFile('w', dir=path.parent, delete=False) as out:
        json.dump(data, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def verify_sources(client, card, sources, workflow):
    """只读原卡。对代录语义的复核仍由运行方对照原决定完成。"""
    for row in sources:
        if row.get('author_type') == 'policy':
            require(row.get('sha256') == workflow, '须重新核对当前强制规则')
            continue
        if row.get('author_type') != 'member':
            continue
        key, ref = card['id'], row['ref']
        if ref == key:
            # 编辑后的 Description 不能从建卡人反推本次编辑人。
            require(card.get('description_revision') == 0 and row['revision'] == 0
                    and card.get('creator_type') == 'member' and card.get('creator_id') == row.get('author_id')
                    and DECISIONS['digest'](card['description']) == row.get('sha256'),
                    '建卡原件已变或作者不符，须重新查证')
            continue
        require(str(UUID(ref)) == ref, '须提供原卡评论定位')
        comments = client('issue', 'comment', 'list', key, '--thread', ref, '--tail', '30')
        matches = [c for c in comments if c.get('id') == ref and c.get('issue_id') == key]
        require(len(matches) == 1, '未读到唯一原始评论，须重新查证')
        comment = matches[0]
        require(comment.get('author_type') == 'member' and comment.get('author_id') == row.get('author_id')
                and comment.get('revision') == row['revision'] and not comment.get('content_truncated')
                and DECISIONS['digest'](comment['content']) == row.get('sha256'),
                '原始评论的身份、修订或正文已变')


def advance(client, checkpoint, now, scope, write=update, journal=None):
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
        return active

    def wakeups():
        return client('issue', 'wakeup', 'list', key)

    card = read()
    require(card['status'] in ('todo', 'in_progress', 'in_review', 'blocked') and binding(card, lead) == tied
            and fingerprint(card['description']) == record['description'], '旧阶段、旧正文或旧版本')
    active = sole_run()
    wakes = wakeups()
    sources = DECISIONS['current_sources'](checkpoint.get('sources', []))
    verify_sources(client, card, sources, version)
    decision = evaluate(card, lead, active, wakes, record, now, run, sources=sources)
    target = decision.get('target')
    source = record.get('check_source')
    # 纯判断可消费现场重验的同步检查，跨 Run 写回必须证明异步来源。
    registered = registered_check(wakes, record)
    if card['status'] == 'in_review' and (registered or record.get('review_for') == 'checks'):
        require(record.get('review_for') == 'checks' and source and record.get('event')
                and record.get('check_expires') and registered,
                '检查续接缺少原登记、来源或事件，先查原始回执')
    register = (target == 'in_review' and decision.get('review_for') == 'checks'
                and record.get('gates_passed') is False and record.get('risk') == 'low'
                and record.get('automatic') is True and source)
    allowed = {'todo': {'start': ('in_progress',)},
               'in_progress': {'review': ('in_review',)},
               'in_review': {'continue_stage': ('in_progress',), 'new_scope': ('in_progress',),
                             'revise': ('in_progress',), 'verified': ('done',), 'accepted': ('done',)},
               'blocked': {'resume': ('todo', 'in_progress', 'in_review')}}
    require(target in allowed[card['status']].get(decision['reason'], ()),
            '没有可自动执行的状态变更，核实决定或门禁')
    if target == 'in_review' and decision.get('review_for') == 'checks':
        require(register, '须先确定唯一自动检查来源，其他检查沿原项目门禁')
    local = decision.get('review_for') == 'local' or (
        card['status'] == 'in_review' and record.get('review_for') == 'local')
    if local:
        require(journal, '同一运行验收须保留提交记录')
        path = Path(str(journal) + '.review')
        if card['status'] == 'in_review':
            require(path.is_file() and not path.is_symlink() and not path.stat().st_mode & 0o077
                    and json.loads(path.read_text()) == dict(run=run, binding=tied, artifact=review_key(record)),
                    '本次验收的交付物、版本或原运行已经变化，禁止结案')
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
            require(card['status'] == 'in_review' and record.get('review_for') == 'checks'
                    and other['status'] == 'done' and event['revision'] == other['revision']
                    and event['expires'] == record['check_expires'] and event.get('evidence')
                    and event['evidence'] in record['checks'], '前置尚未验收或已变化')
    verify_sources(client, card, sources, version)
    if register and journal:
        journal = Path(journal)
        if journal.exists():
            require(journal.is_file() and not journal.is_symlink() and not journal.stat().st_mode & 0o077,
                    '必须提供私有登记文件')
            prior = json.loads(journal.read_text())
            require(prior['state'] == 'registered' and prior['issue'] == key and prior['marker'] != marker
                    and any(w['id'] == prior['wakeup'] and w['enabled'] is False for w in wakes),
                    '已有等待意图，先核对登记和 Run，不重复写入')
        save_intent(journal, dict(issue=key, owner=lead, source=source, stage='in_review',
                                  expires=expires, marker=marker, state='prepared'))
    require(scope(client, pid) == (lead, version) and sole_run() and wakeups() == wakes
            and read() == card, '写入前发生漂移')
    if consuming:
        require(client('issue', 'get', source) == other, '写入前检查来源变化')
    try:
        write(client, 'status', key, target, '--no-start')
    except (CommandError, OSError, subprocess.SubprocessError):
        pass
    after = read()
    require(after['status'] == target and after['revision'] > card['revision']
            and after['description'] == card['description'], '状态回执不符，不重发')
    result = dict(decision, binding=binding(after, lead))
    if local and target == 'in_review':
        save_intent(path, dict(run=run, binding=result['binding'], artifact=review_key(record)))
    if register:
        verify_sources(client, after, sources, version)
        require(sole_run() and wakeups() == wakes and scope(client, pid) == (lead, version)
                and binding(read(), lead) == result['binding'], '登记前阶段或接手者变化')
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
        if journal:
            save_intent(journal, dict(issue=key, marker=marker, state='registered', wakeup=result['wakeup']))
    return result
