"""General 原卡的单次委派、原线程回传及原席查验。只在显式提交时写一条评论。"""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile
from uuid import UUID


LABEL = {'request': '请独立复核', 'pass': '复核通过', 'revise': '退回修订', 'unverified': '未能核实'}
ACTIVE = {'queued', 'dispatched', 'waiting_local_directory', 'running'}
OPERATIONS = 'feipi-multica-operations'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def one(rows, reason):
    rows = list(rows)
    require(len(rows) == 1, reason)
    return rows[0]


def authorize(decisions, record, sources, reviewer):
    """原始决定的语义由本轮独立回查。单独的授权或人工验收均不产生委派权限。"""
    auth = decisions['authority'](record, sources)
    require(auth['authorized'] and not any(auth[k] for k in
            ('prerequisite', 'revision_source', 'recheck_sources', 'human_stop')),
            '先核实原始决定、人工等待、修订及前置，不从交接推定授权')
    grants = list(decisions['matches_for'](record, 'independent', kinds=('user', 'rule'),
                                          sources=sources, boundary=True))
    require(record.get('independent') is True and grants and all(
            g['linked'] and g.get('reviewer') == reviewer and g.get('artifact') == record['artifact']
            for g in grants), '缺少同版独立门禁或获准的复核人，不能默认委派')


def check_inputs(read, decisions, record, sources):
    """原卡的成员原件须仍在当前修订。规则适用性、外部决定由运行方另行查证。"""
    key = record['issue']
    rows = decisions['current_sources'](sources)
    expected = {r['ref']: (r['author_id'], r['revision'], r['sha256'])
                for r in rows if r['author_type'] == 'member'}
    card = read('issue', 'get', key)
    observed = {}
    if card.get('creator_type') == 'member':
        observed[key] = (card['creator_id'], card['description_revision'], decisions['digest'](card['description']))
    for root in read('issue', 'comment', 'list', key, '--roots-only', '--summary'):
        count = root['reply_count']
        if count or root.get('content_truncated'):
            thread = read('issue', 'comment', 'list', key, '--thread', root['id'], '--tail', '30')
            require(len(thread) == count + 1, '线程截断，先分页核对原始授权，不自动派发')
        else:
            thread = [root]
        for row in thread:
            require(row['issue_id'] == key and not row.get('deleted_at') and not row.get('content_truncated'),
                    '原件已删除或截断，重新核对原卡')
            if row['author_type'] == 'member':
                observed[row['id']] = (row['author_id'], row['revision'], decisions['digest'](row['content']))
    require(observed == expected and card['revision'] == record['revision'], '成员原件有变更或遗漏，先重核')


def participants(read, ws, owner, reviewer):
    require(owner != reviewer, '负责人不能自审')
    agents = read('agent', 'list')
    online = {r['id'] for r in read('runtime', 'list')
              if r['workspace_id'] == ws and r['status'] == 'online'}
    people = {}
    for uid in (owner, reviewer):
        row = one((a for a in agents if a['id'] == uid), '目标角色不可见或不唯一')
        require(row['workspace_id'] == ws and not row.get('archived_at') and row.get('runtime_bound')
                and row.get('runtime_id') in online, '角色已失效或运行时不可用')
        skills = {s['name'] for s in row['skills'] if s.get('enabled') is True}
        require(OPERATIONS in skills and (uid == owner or 'feitato-mode-verifier' in skills),
                '缺少已启用的操作包或独立验证角色，按项目授权核查，不改权限')
        require(re.fullmatch(r'[\w .·-]+', row['name']), '显示名须另核原生提及格式')
        people[uid] = [row['name'], row['runtime_id'], row['instructions'], row['permission_mode'],
                       row['visibility'], row.get('invocation_targets'), sorted(skills)]
    return people


def context(read, identity, record, reviewer, successor=None):
    ws, actor, current = identity
    key, pid = record['issue'], record['project']
    for value in (key, pid, reviewer, current, ws, actor):
        require(str(UUID(value)) == value, '须用原系统完整 UUID')
    require(record['scope'] in ('implement', 'proposal') and all(
        re.fullmatch(r'[\w./:+-]+', record[k]) for k in ('version', 'artifact')), '缺少明确范围或脱敏候选')
    card = read('issue', 'get', key)
    project = read('project', 'get', pid)
    owner = project['lead_id']
    require(card['id'] == key and card['workspace_id'] == project['workspace_id'] == ws
            and card['project_id'] == project['id'] == pid and not project.get('archived_at')
            and card['assignee_type'] == project['lead_type'] == 'agent' and card['assignee_id'] == owner
            and actor in (owner, reviewer) and card['status'] == 'in_review'
            and card['blocked_count'] == 0 and not card.get('blocked_by')
            and card['revision'] == record['revision'], '原卡归属、负责人、阶段、依赖或修订不符')
    route = read('project', 'workflow', 'get', pid)
    flow = route['workflow']
    steps = flow['steps']
    require(route['project_id'] == pid and not route['uses_default'] and flow['workspace_id'] == ws
            and flow['id'] == project['workflow_id'] and not flow['is_default']
            and flow['name'] == 'General' and flow['description'].endswith('[workbench workflow key: kit-general]')
            and [s['status_key'] for s in steps] ==
            ['backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled']
            and all(s['handler']['type'] == ('project_lead' if s['status_key'] == 'todo' else 'none')
                    and not s.get('route_by_instructions') and not s.get('new_status') for s in steps),
            '仅接受 Todo 由项目负责人接手的 General')
    people = participants(read, ws, owner, reviewer)
    require(not any(w.get('enabled') is not False for w in read('issue', 'wakeup', 'list', key)),
            '原卡已有恢复入口，禁止并发委派')
    runs = read('issue', 'runs', key)
    require(all(r['status'] in ACTIVE | {'completed', 'cancelled', 'failed', 'succeeded'} for r in runs),
            '未知运行状态，须查原卡')
    run = one((r for r in runs if r['status'] in ACTIVE and r['id'] != successor), '前席未退出或在途不唯一，只读核查')
    require(run['id'] == current and run['agent_id'] == actor and run['status'] == 'running'
            and run['issue_id'] == key and run['workspace_id'] == ws and run['attempt'] == 1
            and not run.get('coalesced_comment_ids') and not run.get('cancelled_by_comment_change'),
            '本轮执行身份不符或为重试、合并触发')
    anchor = run.get('trigger_comment_id')
    require((run['kind'] == 'comment' and anchor and run['delivered_comment_ids'] == [anchor])
            or (run['kind'] == 'direct' and not anchor and not run.get('delivered_comment_ids')),
            '须核对原生单次触发与投递记录')
    if anchor:
        require(run.get('trigger_comment_revision', 1) == 1 or actor == owner,
                '原委派已编辑')
        unique_trigger(runs, anchor, current)
    binding = digest([ws, pid, key, owner, reviewer, card['description_revision'], card['description'],
                      project['description'], flow['id'], flow['description'], steps, people,
                      record['scope'], record['version'], record['artifact']])
    return dict(key=key, owner=owner, reviewer=reviewer, people=people, binding=binding,
                candidate=' / '.join(record[k] for k in ('scope', 'version', 'artifact')),
                revision=card['revision'], run=run, runs=runs, anchor=anchor, card=card)


def unique_trigger(runs, anchor, task):
    matches = [r['id'] for r in runs if anchor == r.get('trigger_comment_id')
               or anchor in (r.get('delivered_comment_ids') or []) or anchor in (r.get('coalesced_comment_ids') or [])]
    require(matches == [task], '同帖存在其他派发、重试或合并投递，核对原回执')


def render(ctx, action, message, sender, parent, revision):
    require(message.strip() and 'mention://' not in message.lower() and '\r' not in message,
            '只填脱敏结论、交付位置和证据，不附其他提及')
    request = action == 'request'
    uid = ctx['reviewer' if request else 'owner']
    tag = digest([ctx['binding'], sender, parent, revision, action, message])
    label = ctx['people'][uid][0]
    instruction = ('仅做委托范围的只读验证，原线程交回负责人。' if request else '请原负责人核对证据后接回。')
    return (f'**General · {LABEL[action]}。** [@{label}](mention://agent/{uid}) {instruction}\n\n'
            f'{message}\n\n已释放写域。候选 `{ctx["candidate"]}`。按操作包 `references/general-review.md` 核对原帖与 Run。'
            f'\n\n`General/{action}/{tag}`')


def original(ctx, rows, cid, actions, revision):
    row = one((r for r in rows if r['id'] == cid), '缺原交接，检查完整线程，禁止重派')
    task = row.get('source_task_id')
    source = one((r for r in ctx['runs'] if r['id'] == task), '缺来源 Run')
    author = ctx['owner' if 'request' in actions else 'reviewer']
    parent = row.get('parent_id')
    require(row['issue_id'] == source['issue_id'] == ctx['key'] and source['workspace_id'] == ctx['run']['workspace_id']
            and row['author_type'] == 'agent' and row['author_id'] == source['agent_id'] == author
            and source['id'] != ctx['run']['id'] and row['revision'] == 1
            and not row.get('deleted_at') and not row.get('content_truncated')
            and source['status'] == 'completed' and source['completed_at'] and source['attempt'] == 1
            and not source.get('cancelled_by_comment_change') and not source.get('coalesced_comment_ids')
            and source.get('trigger_comment_id') == parent
            and (source['kind'], source['delivered_comment_ids']) ==
            (('comment', [parent]) if parent else ('direct', [])), '交接已改动、前席未正常退出或触发归属不符')
    if parent:
        unique_trigger(ctx['runs'], parent, task)
    body = row['content']
    message = body.partition('\n\n')[2].rpartition('\n\n已释放写域。')[0]
    action = one((a for a in actions if body == render(ctx, a, message, task, parent, revision)),
                 '原卡、角色、版本、候选、正文或阶段不符')
    return action, parent, message


def receive(read, ctx):
    anchor, key = ctx['anchor'], ctx['key']
    require(anchor, '必须由原交接评论直接触发')
    rows = read('issue', 'comment', 'list', key, '--thread', anchor, '--tail', '30')
    revision = ctx['revision'] - 1
    if ctx['run']['agent_id'] == ctx['reviewer']:
        original(ctx, rows, anchor, ['request'], revision)
        return dict(action='review', request=anchor)
    action, request, message = original(ctx, rows, anchor, ['pass', 'revise', 'unverified'], revision)
    require(request, '结论未回复原委派')
    original(ctx, rows, request, ['request'], revision - 1)
    return dict(action=action, request=request, evidence=anchor, conclusion=message)


def verify_return(read, identity, record, reviewer):
    ctx = context(read, identity, record, reviewer)
    require(identity[1] == ctx['owner'], '仅原负责人能接回')
    result = receive(read, ctx)
    return dict(reviewer=reviewer, version=record['version'], artifact=record['artifact'],
                passed=result['action'] == 'pass', **result)


def prepare(read, identity, record, reviewer, action, message):
    ctx = context(read, identity, record, reviewer)
    ws, actor, current = identity
    key, parent = ctx['key'], ctx['anchor']
    if action == 'request':
        require(actor == ctx['owner'] == record.get('operator'), '须由原负责人委派，不能代签或自审')
        last = one(read('issue', 'timeline', key, '--tail', '1'), '缺本轮换列凭证')
        require(last.get('action') == 'status_changed' and last['actor_type'] == 'agent'
                and last['actor_id'] == actor and last['details']['from'] == 'in_progress'
                and last['details']['to'] == 'in_review'
                and datetime.fromisoformat(last['created_at'].replace('Z', '+00:00')) >=
                datetime.fromisoformat(ctx['run']['started_at'].replace('Z', '+00:00')),
                '仅在本轮首次进入验收后委派，已发或中断先查原请求')
        anchor, target = last['id'], reviewer
    else:
        require(actor == reviewer and receive(read, ctx)['action'] == 'review', '只接受受派席原帖回传')
        anchor, target = parent, ctx['owner']
    body = render(ctx, action, message, current, parent, record['revision'])
    # 同一阶段各结论共用一把键，换正文、换人或丢回执均不能据此补派。
    return dict(body=body, receiver=target, parent=parent, key=digest([ws, key, anchor]),
                binding=ctx['binding'], source=current)


def confirm(read, identity, record, plan, response):
    ws, actor, current = identity
    key, target = record['issue'], plan['receiver']
    cid = response.get('comment', response)['id']
    rows = read('issue', 'comment', 'list', key, '--thread', cid, '--tail', '30')
    row = one((c for c in rows if c['id'] == cid), '无法查回交接原帖')
    require(row['issue_id'] == key and row['author_id'] == actor and row['author_type'] == 'agent'
            and row.get('source_task_id') == current and row.get('parent_id') == plan['parent']
            and row['revision'] == 1 and not row.get('deleted_at') and row['content'] == plan['body'],
            '原帖、回复位置或完整正文不符')
    outcomes = response.get('trigger_outcomes') or response.get('comment', {}).get('trigger_outcomes')
    if outcomes:
        outcome = one(outcomes, '派发回执不唯一')
        require(outcome.get('status') == 'queued' and outcome.get('target_type') == 'agent'
                and outcome.get('target_id') == target, '交接未确认，核实调用权限或在途。'
                + str(outcome.get('status')) + ' ' + str(outcome.get('reason_code')))
    runs = read('issue', 'runs', key)
    handoff = one((r for r in runs if r.get('trigger_comment_id') == cid),
                  '未核实唯一接手 Run，查原请求与派发结果')
    require(handoff['workspace_id'] == ws and handoff['issue_id'] == key and handoff['agent_id'] == target
            and handoff['kind'] == 'comment' and handoff['status'] in ACTIVE and handoff['attempt'] == 1
            and not handoff.get('coalesced_comment_ids') and not handoff.get('cancelled_by_comment_change')
            and all(r['id'] in (current, handoff['id']) for r in runs if r['status'] in ACTIVE),
            '未核实唯一接手或有其他在途')
    after = context(read, identity, dict(record, revision=record['revision'] + 1), record['reviewer'], handoff['id'])
    require(after['binding'] == plan['binding'] and handoff['id'] in
            [r['id'] for r in after['runs'] if r['status'] in ACTIVE], '交接中角色或路由发生变化')
    unique_trigger(after['runs'], cid, handoff['id'])
    return dict(comment=cid, receiver=target, run=handoff['id'], state=handoff['status'], status=after['card']['status'])


def send(read, identity, record, reviewer, action, message, plan):
    who = identity()
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir='.', suffix='.md', delete=False) as out:
        out.write(plan['body'])
    draft = Path(out.name)
    require(prepare(read, who, record, reviewer, action, message) == plan and identity() == who
            and draft.read_text(encoding='utf-8') == plan['body'], '写前发现漂移')
    parent = ('--parent', plan['parent']) if plan['parent'] else ()
    active = one(read('issue', 'runs', record['issue'], '--active'), '提交前出现其他在途')
    require(active['id'] == who[2] and active['status'] == 'running' and active['agent_id'] == who[1]
            and read('issue', 'get', record['issue'])['revision'] == record['revision']
            and identity() == who, '提交前执行或修订变化')
    response = read('issue', 'comment', 'add', record['issue'], '--content-file', str(draft),
                    '--idempotency-key', plan['key'], *parent)
    require(identity() == who, '当前任务身份已变化')
    result = confirm(read, who, record, plan, response)
    draft.unlink()
    return result


def main():
    from delivery import client
    from mentions import resolver, transform
    from wait import identity, task_lock
    import decision

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=[*LABEL, 'receive'])
    parser.add_argument('record', type=Path)
    parser.add_argument('--sources', type=Path)
    parser.add_argument('--message', type=Path)
    parser.add_argument('--send', help='传入本轮预览摘要，提交一次')
    args = parser.parse_args()
    record = json.loads(args.record.read_text(encoding='utf-8'))
    reviewer = record['reviewer']
    who = identity()
    if args.action == 'receive':
        require(not args.send, '查验不写入')
        if who[1] == reviewer:
            return receive(client, context(client, who, record, reviewer))
        return verify_return(client, who, record, reviewer)
    require(args.message, '请提供 UTF-8 交接正文')
    message = args.message.read_text(encoding='utf-8').strip()
    if args.action == 'request':
        require(args.sources, '请先核对原始授权与复核席位')
        sources = json.loads(args.sources.read_text(encoding='utf-8'))
        authorize(vars(decision), record, sources, reviewer)
        check_inputs(client, vars(decision), record, sources)
    with task_lock():
        plan = prepare(client, who, record, reviewer, args.action, message)
        body, refs = transform(plan['body'], resolver({'id': who[0]}, client),
                               allowed={'agent/' + plan['receiver']})
        require(body == plan['body'] and sum(refs.values()) == 1, '仅允许唯一接收人')
        if not args.send:
            return dict(body=body, preview=digest(plan), parent=plan['parent'])
        require(args.send == digest(plan), '预览与发送对象不同')
        return send(client, identity, record, reviewer, args.action, message, plan)


if __name__ == '__main__':
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f'交接未确认。先核实原卡、回执与在途，禁止补派。{exc}')
