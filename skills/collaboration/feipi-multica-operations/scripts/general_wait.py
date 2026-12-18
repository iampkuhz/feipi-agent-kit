"""仅接续 General v1 原帖登记，v2 只在 Todo 增加原席复查说明。"""
from base64 import urlsafe_b64encode
from copy import deepcopy
import json
import re

if 'history' not in globals():
    import wait_history as history

context_digests, fingerprint = history.context_digests, history.fingerprint
general_owner, require, wait_digest = history.general_owner, history.require, history.wait_digest

# 受管 v1 的七列、处理方式和逐字指令。固定 CLI 的实际表示，不能从目标反推授权。
V1 = '4e4de6606b1388687e4f636c629ac4eea323ff59ed513761ae2d85df2e4804f8'
ADDITION = (' 收到异常重审交回时，从工作区 $feipi-multica-operations 包根读 '
            'references/reassessment.md「原席接回」，先核对当前版本与唯一入口。')


def marker(card, flow, key):
    """源流程预演和目标流程接回使用同一原始登记。不能由卡片授权接回。"""
    lines = flow['description'].splitlines()
    scopes = [s for s in lines if s.startswith('[maintenance scope:')]
    require(len(scopes) == 1 and re.fullmatch(r'\[maintenance scope: [a-f0-9]{64}\]', scopes[0])
            and lines[-1] == '[workbench workflow key: kit-general]' and not flow['is_default']
            and flow['workspace_id'] == card['workspace_id'] and card['project_id'] in flow['project_ids'],
            'General 受管范围不符')
    steps = deepcopy(flow['steps'])
    if lines[-2] == '[workbench workflow version: 2]':
        text = steps[1]['instructions']
        require(text.endswith(ADDITION), 'General 目标指令不符')
        steps[1]['instructions'] = text[:-len(ADDITION)]
    else:
        require(lines[-2] == '[workbench workflow version: 1]', '非 General v1 原登记')
    require(fingerprint(steps) == V1 and key.startswith(history.KEY + '.'), '非原版流程或独立登记')
    raw = card['metadata'][key]
    row = json.loads(raw)
    prior = context_digests(card, dict(flow, steps=steps))[0]
    require(row['stage'] in ('in_progress', 'in_review') and row['at'] is None and row['thread']
            and row['anchor'] and row['owner'] == card['assignee_id']
            and row['digest'] == wait_digest(prior, row), '原帖等待与原卡不符')
    steps[1]['instructions'] += ADDITION
    proof = fingerprint([scopes[0], prior, key, raw, steps])
    return '[g1:' + urlsafe_b64encode(bytes.fromhex(proof)).decode('ascii').rstrip('=') + ']'


def installed(read, card, flow, key, row):
    lines = flow['description'].splitlines()
    general_owner(read, card, flow, row)
    return (lines[-2] == '[workbench workflow version: 2]' and lines.count(marker(card, flow, key)) == 1)


def original(posts, uid, row):
    roots = [p for p in posts if p['id'] == row['source']]
    return (len(roots) == 1 and roots[0]['issue_id'] == uid and roots[0]['revision'] == 1
            and roots[0].get('source_task_id') == row['run'] and not roots[0].get('deleted_at')
            and roots[0]['author_type'] == 'agent' and roots[0]['author_id'] == row['owner']
            and roots[0].get('parent_id') == row.get('reply_to'))


def preview(read, card, flow, thread_proof):
    """管理员发布前后只读验原件。回复、消费或在途时不得签发。"""
    uid = card['id']
    runs = read('issue', 'runs', uid)
    waiting = history.pending(read, card, runs)
    require(waiting and card['status'] == 'blocked' and not card['blocked_count'], '非独立等待')
    key, row = waiting
    general_owner(read, card, flow, row)
    run = history.original_run(card, runs, row['owner'], row['run'])
    require(run['status'] == 'completed' and card['revision'] == row['revision'] + 2
            and not read('issue', 'runs', uid, '--active')
            and not any(w['enabled'] or w.get('paused_reason') for w in read('issue', 'wakeup', 'list', uid)),
            '等待有其他执行、唤醒或写入')
    path = read('issue', 'timeline', uid, '--action', 'created,status_changed,assignee_changed', '--tail', '3')
    require(len(path) >= 2 and path[-2]['id'] == row['anchor']
            and path[-1]['details']['from'] == row['stage'] and path[-1]['details']['to'] == 'blocked'
            and path[-1]['actor_id'] == row['owner'] and history.window(run, path[-1]), '阻塞轨迹不符')
    args = ('issue', 'comment', 'list', uid, '--thread', row['source'], '--full')
    posts = read(*args)
    require(not history.split_markers(posts) and thread_proof(posts, uid, row) == row['thread']
            and original(posts, uid, row)
            and not any(p.get('parent_id') == row['source'] and p['author_type'] == 'member' for p in posts),
            '等待原帖变化或已有直接答复')
    require(read('project', 'workflow', 'get', card['project_id'])['workflow'] == flow
            and read('issue', 'runs', uid) == runs and read(*args) == posts
            and read('issue', 'get', uid) == card, '预演期间原件有变化')
    result = marker(card, flow, key)
    return dict(marker=result, installed=installed(read, card, flow, key, row), dispatch=False)
