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
EXTRA_DELIVERIES = ('coalesced_comment_ids', 'supplement_comment_ids')
DELIVERIES = ('delivered_comment_ids', *EXTRA_DELIVERIES)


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
    decisions['general_sources'](sources, record['issue'], record.get('workflow'))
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
    card = read('issue', 'get', key)
    workflow = record.get('workflow')
    if any(row['author_type'] == 'policy' for row in sources):
        # 对照 maintenance.scope 的现场指纹，不能靠省略或替换 record.workflow 绕过条文核验。
        pid = card['project_id']
        project = read('project', 'get', pid)
        flow = read('project', 'workflow', 'get', pid)['workflow']
        lead = read('agent', 'get', project['lead_id'])
        resources = read('project', 'resource', 'list', pid)
        actual = digest([card['workspace_id'], pid, flow['id'], flow['description'], flow['steps'],
                         lead['id'], lead['instructions'], resources, project['description']])
        require(workflow in (None, actual), '原卡工作流已变化，重新核查条文')
        workflow = actual
    expected = decisions['general_sources'](sources, key, workflow)
    observed = {}
    if card.get('creator_type') == 'member':
        observed[key] = (card['creator_id'], card['description_revision'], decisions['digest'](card['description']))
    rows = list(discussion(read, key))
    for row in rows:
        if row['author_type'] == 'member':
            observed[row['id']] = (row['author_id'], row['revision'], decisions['digest'](row['content']))
    require(observed == expected and card['revision'] == record['revision'], '成员原件有变更或遗漏，先重核')
    return rows


def discussion(read, key):
    seen = set()
    for root in read('issue', 'comment', 'list', key, '--roots-only', '--summary'):
        count = root['reply_count']
        if count or root.get('content_truncated'):
            thread = read('issue', 'comment', 'list', key, '--thread', root['id'], '--tail', '30')
            require(len(thread) == count + 1, '线程截断，先分页核对原帖 ' + root['id'])
        else:
            thread = [root]
        for row in thread:
            require(row['issue_id'] == key and not row.get('deleted_at') and not row.get('content_truncated'),
                    '原件已删除或截断，原席查证原帖 ' + row['id'])
            require(row['id'] not in seen, '原卡评论重复，重核原帖 ' + row['id'])
            seen.add(row['id'])
            yield row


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


def single_trigger(run, anchor, *, sender=None, pending=False):
    """原生重跑也可能是首轮，且沿用原帖。逐次核对运行和实际投递。"""
    attr = run.get('attribution') or {}
    kind = 'comment' if anchor else 'direct'
    evidence = attr.get('evidence') or {}
    require(type(run.get('attempt')) is int and run['attempt'] == 1
            and run['kind'] == run.get('trigger', kind) == kind and run.get('trigger_comment_id') == anchor
            and not any(section.get(k) for section in (run, attr) for k in
                        ('retry_of_task_id', 'rerun_of_task_id', 'wakeup_id', 'wakeup_system_rule',
                         'wakeup_joined', 'autopilot_id', 'autopilot_run_id', *EXTRA_DELIVERIES,
                         'rule_version_id', 'cancelled_by_comment_change')), '重跑、混合唤醒或非单次原生触发，核对原始执行')
    delivered = run.get('delivered_comment_ids')
    require((not anchor and not delivered) or (anchor and delivered == [anchor])
            or (pending and run['status'] != 'running' and not delivered), '投递记录与触发不符')
    require(attr.get('precise') is True, '缺少明确的原生触发归属')
    if anchor:
        require(run.get('trigger_comment_revision', 1) == 1
                and evidence.get('kind') == 'comment' and evidence.get('ref_id') == anchor
                and attr.get('source') in ('delegation', 'direct_human'), '触发原帖或修订不符')
        if sender:
            require(run.get('trigger_author_type', 'agent') == 'agent'
                    and attr.get('delegated_from_task_id') == sender
                    and attr.get('source') == 'delegation', '原生委派归属不符')
    else:
        require(evidence.get('kind') == 'issue_assignment' and evidence.get('ref_id') == run['issue_id']
                and not attr.get('delegated_from_task_id'), '缺少原卡直接指派凭证')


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
            and run['issue_id'] == key and run['workspace_id'] == ws, '本轮执行身份不符')
    anchor = run.get('trigger_comment_id')
    single_trigger(run, anchor)
    if anchor:
        unique_trigger(runs, anchor, current)
    prefix = [ws, pid, key, owner, reviewer, card['description_revision'], card['description'],
              project['description'], flow['id'], flow['description'], steps, people]
    binding = digest([*prefix, record['scope'], record['version'], record['artifact']])
    return dict(key=key, owner=owner, reviewer=reviewer, people=people, binding=binding, prefix=prefix,
                candidate=' / '.join(record[k] for k in ('scope', 'version', 'artifact')),
                revision=card['revision'], run=run, runs=runs, anchor=anchor, card=card)


def unique_trigger(runs, anchor, task):
    matches = [r['id'] for r in runs if anchor == r.get('trigger_comment_id')
               or any(anchor in (r.get(field) or []) for field in DELIVERIES)]
    require(matches == [task], '同帖存在其他派发、重试、合并投递或补投，核对原回执')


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
            and source['status'] == 'completed' and source['completed_at'], '交接已改动或前席未正常退出')
    sender = None
    if 'request' not in actions:
        request = one((r for r in rows if r['id'] == parent), '缺少委派来源')
        sender = request['source_task_id']
    single_trigger(source, parent, sender=sender)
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
    trigger = one((r for r in rows if r['id'] == anchor), '缺少触发原帖')
    single_trigger(ctx['run'], anchor, sender=trigger.get('source_task_id'))
    revision = ctx['revision'] - 1
    if ctx['run']['agent_id'] == ctx['reviewer']:
        original(ctx, rows, anchor, ['request'], revision)
        return dict(action='review', request=anchor)
    action, request, message = original(ctx, rows, anchor, ['pass', 'revise', 'unverified'], revision)
    require(request, '结论未回复原委派')
    original(ctx, rows, request, ['request'], revision - 1)
    return dict(action=action, request=request, evidence=anchor, conclusion=message)


def review_action(body):
    # 仅识别脚本的完整末行。引用操作命令或在正文讨论动作不产生交接。
    marker = re.search(r'\n\n`General/([a-z]+)/[0-9a-f]{64}`\Z', body)
    return marker.group(1) if marker else None


def check_self_reply(runs, workspace, parent, reply):
    """只有可核实的同席自查才可排除。两帖可来自不同的已结束直接 Run。"""
    reason = f'保留 In Review，原席查证已编辑的原帖 {parent["id"]} 和回帖 {reply["id"]}'
    author = parent.get('author_id')
    require(author and author == reply.get('author_id') and parent['issue_id'] == reply['issue_id'], reason)
    for post in (parent, reply):
        task = post.get('source_task_id')
        require(task and type(post.get('revision')) is int and post['revision'] >= 1
                and post.get('content', '').strip() and not review_action(post['content'])
                and not re.search(r'mention://(?!issue/|project/)', post['content'], re.I), reason)
        source = one((r for r in runs if r['id'] == task), reason)
        require(source.get('agent_id') == author and source.get('workspace_id') == workspace
                and source.get('issue_id') == post['issue_id'] and source.get('status') == 'completed'
                and source.get('completed_at') and source.get('delivered_comment_ids') == []
                and (source.get('attribution') or {}).get('source') == 'direct_human', reason)
        try:
            require(str(UUID(str(author))) == author and str(UUID(str(task))) == task, reason)
            single_trigger(source, None)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(reason) from exc
    refs = {parent['id'], reply['id']}
    for run in runs:
        evidence = (run.get('attribution') or {}).get('evidence') or {}
        require(run.get('trigger_comment_id') not in refs and evidence.get('ref_id') not in refs
                and all(refs.isdisjoint(run.get(field) or []) for field in DELIVERIES), reason)


def review_requests(runs, posts, workspace):
    """只按历史投递找原帖。旧 Run 的双方都可能已经离任，不能用现任席位筛选。"""
    tasks = {r['id']: r for r in runs}
    delegated = {}
    for run in runs:
        attr = run.get('attribution') or {}
        sender = attr.get('delegated_from_task_id')
        trigger = run.get('trigger_comment_id')
        post = posts.get(trigger, {})
        if not trigger and run['kind'] != 'comment':
            continue
        if not sender and attr.get('source') != 'delegation' and post.get('author_type') != 'agent':
            continue
        ref = (attr.get('evidence') or {}).get('ref_id')
        source = tasks.get(sender, {})
        prior = source.get('trigger_comment_id')
        locations = '、'.join(dict.fromkeys(x for x in (trigger, ref, prior, post.get('parent_id')) if x))
        require(trigger and trigger == ref and post and source and post.get('source_task_id') == sender
                and post.get('author_type') == 'agent' and post.get('author_id') == source['agent_id']
                and post.get('revision') == 1 and trigger not in delegated,
                f'保留 In Review，原席查证历史 Run {run["id"]} 及关联原帖 {locations}')
        delegated[trigger] = prior

    # 两轮间的新委派也会直接回复上一轮结论。先排除编辑和残缺，再按原帖末尾的动作辨别方向。
    # 同时从评论端查漏，缺失的 Run 不能使原帖从历史中消失。
    refs = set()
    for post in posts.values():
        if post['author_type'] != 'agent':
            continue
        cid, parent = post['id'], post.get('parent_id')
        action = review_action(post['content'])
        if action in LABEL:
            require(cid in delegated, f'原席查证重复或缺失投递的原帖 {cid}、回复目标 {parent}')
            if action == 'request':
                refs.add(cid)
            else:
                request = delegated[cid]
                require(request and parent == request, f'原席查证委派 {request}、回传 {cid} 和回复目标 {parent}')
                refs.add(request)
        elif cid not in delegated and parent:
            original = posts.get(parent, {})
            require(original.get('author_type'), f'原席查证缺失的原帖 {parent} 和回帖 {cid}')
            if original['author_type'] == 'agent' and (post.get('revision') != 1 or original.get('revision') != 1):
                check_self_reply(runs, workspace, original, post)
    return refs


def historical_verdict(ctx, rows, ref, reply):
    """重建原候选并核对整对原文。只有核验通过后才按结论和范围分类。"""
    body = reply['content']
    action = review_action(body)
    require(action in ('pass', 'revise', 'unverified'), '历史结论不可还原')
    candidate = body.rpartition('。候选 `')[2].partition('`')[0]
    parts = candidate.split(' / ')
    require(len(parts) == 3 and parts[0] in ('proposal', 'implement'), '缺少历史候选')
    prior = dict(ctx, candidate=candidate, binding=digest([*ctx['prefix'], *parts]))
    # 原帖只保留修订摘要。在原卡实际修订区间内还原，再查两端原文。
    message = body.partition('\n\n')[2].rpartition('\n\n已释放写域。')[0]
    sender = reply['source_task_id']
    revision = next((n for n in range(ctx['revision'] - 1, 0, -1)
                     if body == render(prior, action, message, sender, ref, n)), None)
    require(revision, '历史版本、角色或原件变化')
    original(prior, rows, ref, ['request'], revision - 1)
    original(prior, rows, reply['id'], [action], revision)
    receiver = one((r for r in ctx['runs'] if r.get('trigger_comment_id') == reply['id']),
                   '独立接回记录不唯一')
    require(receiver['agent_id'] == ctx['owner'] and receiver['issue_id'] == ctx['key']
            and receiver['workspace_id'] == ctx['run']['workspace_id']
            and (receiver == ctx['run'] or (receiver['status'] == 'completed' and receiver['completed_at'])),
            '未证实原席接回')
    single_trigger(receiver, reply['id'], sender=sender)
    unique_trigger(ctx['runs'], reply['id'], receiver['id'])
    return action, parts[0]


def revision_history(read, ctx, scope, rows=None):
    """按独立委派去重，不采信检查点计数或换列次数。"""
    if rows is None:
        rows = list(discussion(read, ctx['key']))
    posts = {row['id']: row for row in rows}
    evidence = {}
    for ref in sorted(review_requests(ctx['runs'], posts, ctx['run']['workspace_id'])):
        try:
            require(ref in posts, '委派原帖缺失')
            request = posts[ref]
            review = one((r for r in ctx['runs'] if r.get('trigger_comment_id') == ref), '验证 Run 缺失或重复')
            unique_trigger(ctx['runs'], ref, review['id'])
            require(request['author_id'] == ctx['owner'] and review['agent_id'] == ctx['reviewer'],
                    '历史负责人或验证席与当前角色不符')
            reply = one((r for r in rows if r.get('parent_id') == ref and r['author_type'] == 'agent'
                         and r.get('source_task_id') == review['id']), '独立回传缺失或重复')
            require(reply['revision'] == request['revision'] == 1, '历史交接有编辑')
            action, prior_scope = historical_verdict(ctx, rows, ref, reply)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f'保留 In Review，原席查证原委派 {ref}。{exc}') from exc
        if action == 'revise' and prior_scope == scope:
            evidence[ref] = reply['id']
    return evidence


def before_delivery(ctx, rows, record, proof):
    """只还原本轮唯一交付结果之前的接回修订。proof 来自 local_gate 的现场核验。"""
    reason = '须核实接回后同卡、本轮唯一的本地交付结果，保留原卡'
    require(record['scope'] == 'implement' and proof['stage'] == 'in_review'
            and proof['issue'] == ctx['key'] and proof['project'] == record['project']
            and proof['head'] == record['artifact'] and proof['revision'] == ctx['revision'] - 1, reason)
    post = one((row for row in rows if row.get('source_task_id') == ctx['run']['id']), reason)
    body = post['content']
    require(post['author_type'] == 'agent' and post['author_id'] == ctx['owner'] and post['revision'] == 1
            and post.get('parent_id') in (None, ctx['anchor']) and not review_action(body)
            and not re.search(r'mention://(?!issue/|project/)', body, re.I)
            and proof['head'] in body and proof['receipt'] in body, reason)
    return dict(ctx, revision=proof['revision'])


def verify_return(read, identity, record, reviewer, *, delivery=None):
    ctx = context(read, identity, record, reviewer)
    require(identity[1] == ctx['owner'], '仅原负责人能接回')
    rows = list(discussion(read, ctx['key']))
    # 当前卡、Run 和全量历史仍以现场修订为准。普通 receive 不接受修订偏移。
    original_ctx = ctx if delivery is None else before_delivery(ctx, rows, record, delivery)
    result = receive(read, original_ctx)
    require(delivery is None or result['action'] == 'pass', '仅通过复核后可回写本地交付结果')
    evidence = revision_history(read, ctx, record['scope'], rows)
    if result['action'] == 'revise':
        require(evidence.get(result['request']) == ctx['anchor'], '退修历史缺少本次回传')
        result['independent_evidence'] = evidence
    return dict(reviewer=reviewer, version=record['version'], artifact=record['artifact'],
                passed=result['action'] == 'pass', **result)


def prepare(read, identity, record, reviewer, action, message, *, rows=None):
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
        # 重新送验前也核对上一轮。预览复用已查的原件，发送前则重新读取。
        revision_history(read, ctx, record['scope'], rows)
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
    single_trigger(handoff, cid, sender=current, pending=True)
    require(handoff['workspace_id'] == ws and handoff['issue_id'] == key and handoff['agent_id'] == target
            and handoff['status'] in ACTIVE
            and all(r['id'] in (current, handoff['id']) for r in runs if r['status'] in ACTIVE),
            '未核实唯一接手或有其他在途')
    after = context(read, identity, dict(record, revision=record['revision'] + 1), record['reviewer'], handoff['id'])
    successor = handoff['id']
    handoff = one((r for r in after['runs'] if r['id'] == successor), '接手执行有变')
    single_trigger(handoff, cid, sender=current, pending=True)
    require(after['binding'] == plan['binding'] and handoff['status'] in ACTIVE
            and handoff['agent_id'] == target and handoff['issue_id'] == key
            and handoff['workspace_id'] == ws, '交接中角色或路由发生变化')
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
    single_trigger(active, plan['parent'])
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
    rows = None
    if args.action == 'request':
        require(args.sources, '请先核对原始授权与复核席位')
        sources = json.loads(args.sources.read_text(encoding='utf-8'))
        authorize(vars(decision), record, sources, reviewer)
        rows = check_inputs(client, vars(decision), record, sources)
    with task_lock():
        plan = prepare(client, who, record, reviewer, args.action, message, rows=rows)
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
