"""在试点计划内固定原卡和原席，扩围时用原生执行和完整讨论重新取证。"""
import re

from lib.bindings import require
from lib.maintenance_checks import thread
from lib.maintenance_recovery import fingerprint


def pilot_binding(client, engine, pilot, manager, receipt=None):
    card = client('issue', 'get', pilot)
    routes = engine['projects'](client, {'workspace': client.workspace})
    project = card.get('project_id')
    require(card['id'] == pilot and card['workspace_id'] == client.workspace and project in routes,
            '试点工作区或项目归属不符')
    item, flow = routes[project]
    rows = client('issue', 'timeline', pilot, '--action', 'created,status_changed,assignee_changed,project_changed',
                  '--tail', '4000')
    moves = [r for r in rows if r['action'] in ('created', 'status_changed')]
    require(moves and moves[0]['action'] == 'created' and len(rows) < 4000, '试点历史不全')
    stage = card['status']
    anchor = moves[-1]
    if receipt is not None:
        handoff = verify_replay(client, engine, pilot, manager, receipt)
        before = [r for r in moves if engine['epoch'](r['created_at']) < handoff]
        require(before and not any(engine['epoch'](r['created_at']) == handoff for r in rows),
                '交接与阶段变化先后不明')
        anchor = before[-1]
        require(not any(r['action'] in ('assignee_changed', 'project_changed')
                        for r in rows[rows.index(anchor) + 1:]), '试点期间归属有变化，须回查原席')
        if anchor['action'] == 'status_changed':
            stage = anchor['details']['to']
        elif len(moves) > 1:
            stage = moves[1]['details']['from']
    require(stage in engine['STAGES'] and stage != 'blocked'
            and (anchor['action'] == 'created' or anchor['details']['to'] == stage), '试点阶段与轨迹不符')
    owner = engine['owner'](item, flow, stage)
    require(owner and owner != manager and card['assignee_type'] == 'agent' and card['assignee_id'] == owner,
            '无法证实试点原阶段的实际接手席')
    op = fingerprint([client.workspace, project, pilot, stage, anchor['id']])
    if receipt is not None:
        require(receipt['owner'] == owner and receipt['operation'] == op, '首卡交接人与绑定或请求不符')
    return dict(operation=op, owner=owner, flow=fingerprint([flow['id'], flow['steps']]))


def comment_inputs(run):
    # 触发、计划合并、实际投递及后续补充可能分别出现在不同运行。
    ids = {run.get('trigger_comment_id')}
    for field in ('coalesced_comment_ids', 'delivered_comment_ids', 'supplement_comment_ids'):
        values = run.get(field, [])
        if values is None and field != 'delivered_comment_ids':
            continue
        require(isinstance(values, list) and all(isinstance(v, str) and v for v in values)
                and len(values) == len(set(values)), '试点评论投递字段无法核实')
        ids.update(values)
    return ids


def verify_replay(client, engine, uid, manager, receipt):
    # 必须独立回查每个线程。仅按指定交接评论数 Run 会漏掉同一请求的第二条交接。
    operation = receipt.get('operation')
    batch, replay = receipt.get('batch'), receipt.get('replay_batch')
    require(all(isinstance(k, str) and re.fullmatch(pattern, k) for pattern, k in
                ((r'[0-9a-f]{64}', operation), (r'[0-9a-f]{32}', batch), (r'[0-9a-f]{32}', replay)))
            and batch != replay and receipt.get('evidence') and type(receipt.get('replay_count')) is int
            and receipt['replay_count'] == 0, '试点请求号、批次或重放证据不符')
    scan = ('issue', 'comment', 'list', uid, '--roots-only', '--summary')
    roots = client(*scan)
    posts = [(root['id'], c) for root in roots for c in thread(client, uid, root)]
    require(len({c['id'] for _, c in posts}) == len(posts)
            and all(c['issue_id'] == uid for _, c in posts), '试点讨论缺失或重复')
    manager_posts = [(root, c) for root, c in posts if c['author_type'] == 'agent'
                     and c['author_id'] == manager and operation in c['content']]
    replay_text = f"Kit replay {operation} {batch} {replay} {receipt['run']} 0"
    reports = [c for root, c in manager_posts if root == receipt['root']
               and c['id'] == receipt.get('replay_comment') and c['content'].strip() in (replay_text, '/note\n\n' + replay_text)]
    handoffs = [(root, c) for root, c in manager_posts if c not in reports]
    require(len(handoffs) == 1 and len(reports) == 1, '同一请求交接不唯一或缺少原席完成后的复跑记录')
    root, handoff = handoffs[0]
    report = reports[0]
    require(root == receipt['root'] and handoff['id'] == receipt['comment']
            and handoff['revision'] == receipt['revision'] == report['revision'] == 1
            and batch in handoff['content'] and not handoff.get('deleted_at') and not report.get('deleted_at'),
            '需求席原交接或复跑记录已变化')
    runs = client('issue', 'runs', uid)
    # 人工复制请求、合并触发、重试和回放报告自身触发的 Run 也算在这一请求内。
    references = {c['id'] for _, c in posts if operation in c['content']}
    epoch = engine['epoch']
    sent = epoch(handoff['created_at'])
    matched = [r for r in runs if references.intersection(comment_inputs(r))]
    require(all('delivered_comment_ids' in r or (r.get('completed_at') and epoch(r['completed_at']) < sent)
                for r in runs), '交接后缺少实际投递记录，保留试点范围')
    require(len(matched) == 1 and len({r['id'] for r in runs}) == len(runs)
            and all(r['workspace_id'] == client.workspace and r['issue_id'] == uid
                    and r['status'] in engine['FINISHED'] for r in runs), '试点仍在途或同一交接存在重复执行')
    run = matched[0]
    require(run['id'] == receipt['run'] and run['agent_id'] == receipt['owner'] != manager
            and run['status'] == 'completed' and run.get('trigger_comment_id') == handoff['id']
            and run.get('delivered_comment_ids') == [handoff['id']]
            and not run.get('supplement_comment_ids') and run.get('trigger_comment_revision', 1) == 1
            and not run.get('coalesced_comment_ids') and run.get('attempt', 1) == 1
            and not any(run['id'] in (obj.get('rerun_of_task_id'), obj.get('retry_of_task_id'))
                        for r in runs for obj in (r, r.get('attribution') or {})),
            '试点运行不属于原请求或存在重试')
    require(sent <= epoch(run['created_at']) <= epoch(run['completed_at']) < epoch(report['created_at'])
            and client(*scan) == roots and client('issue', 'runs', uid) == runs,
            '复跑早于原席完成或取证期间发生变化')
    return sent
