"""工程版本归属与发布回填。读取真实绑定，写前再核对，失败后仅查回。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

import mentions
import project
from delivery import CommandError, FIELDS as DELIVERY_FIELDS


def require(ok, message):
    if not ok:
        raise CommandError(message)


PARENT, SHIP, OPTIONAL = 'kit_release', 'kit_release_ship', 'kit_release_optional'
MARKER = re.compile(r'\[workbench workflow key: kit-engineering(?:-device-[0-9a-f]{10})?\]')
VERSION = re.compile(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,79}')
FIELDS = ('id,identifier,workspace_id,project_id,title,status,parent_issue_id,stage,'
          'assignee_id,metadata,revision,blocked_by,blocked_count')


def route(read, ws, pid):
    p = read('project', 'get', pid)
    binding = read('project', 'workflow', 'get', pid)
    flow = binding['workflow']
    require(p['id'] == binding['project_id'] == pid and p['workspace_id'] == flow['workspace_id'] == ws
            and p['workflow_id'] == flow['id'] and not p['archived_at']
            and p['status'] in ('planned', 'in_progress') and pid in flow['project_ids']
            and flow['is_default'] is False and not binding['uses_default']
            and MARKER.fullmatch((flow['description'] or '').rstrip().split('\n')[-1]),
            '只允许在当前项目绑定的受管工程流程操作版本')
    steps = {s['status_key']: s for s in flow['steps']}
    stages = ['todo', 'in_progress', 'in_review', steps['in_review']['next_status_key']]
    require(len(steps) == len(flow['steps']) == 8 and len(set(stages)) == 4
            and set(steps) == set(stages + ['backlog', 'blocked', 'done', 'cancelled'])
            and all(not s.get('route_by_instructions') for s in steps.values())
            and all(steps[k]['handler']['type'] == 'none' for k in set(steps) - set(stages))
            and all(steps[k]['handler']['type'] == 'agent' for k in stages)
            and [steps[k]['next_status_key'] for k in stages] == stages[1:] + ['done']
            and [steps[k]['back_status_key'] for k in stages] == ['backlog'] + stages[:-1],
            '工程席位或路由不符')
    seats = [steps[k]['handler']['id'] for k in stages]
    require(all(seats) and len(set(seats)) == 4, '工程四席不独立')
    return flow['id'], seats, stages[-1]


def inventory(read, ws, pid):
    rows, total = {}, None
    while True:
        page = read('issue', 'list', '--project', pid, '--include-closed', '--limit', '100',
                    '--offset', str(len(rows)), '--fields', FIELDS)
        if total is None:
            total = page['total']
        require(page['offset'] == len(rows) and page['total'] == total, '工单分页发生变化')
        for row in page['issues'] or []:
            require(row['workspace_id'] == ws and row['project_id'] == pid and row['id'] not in rows,
                    '工单列表重复或归属不符')
            rows[row['id']] = row
        if not page['has_more']:
            require(total == len(rows), '版本清单不完整')
            return rows
        require(page['issues'] and len(rows) < total, '版本清单分页异常')


def marker(row, key):
    return (row['metadata'] or {}).get(key)


def open_card(row):
    return row['status'] not in ('done', 'cancelled')


def snapshot(read, ws, pid, version=None):
    flow, seats, delivery = route(read, ws, pid)
    rows = inventory(read, ws, pid)
    parents = [r for r in rows.values() if marker(r, PARENT)]
    if version is None:
        active = [p for p in parents if open_card(p)]
        require(len(active) == 1, '当前版本未确定，保留独立登记，核实项目计划')
        version = marker(active[0], PARENT)
    require(isinstance(version, str) and VERSION.fullmatch(version), '版本须取自已确认的发行计划')
    matches = [p for p in parents if marker(p, PARENT) == version]
    gates = [r for r in rows.values() if marker(r, SHIP) == version]
    require(len(matches) == len(gates) == 1, '缺少唯一的版本父卡或发布卡，核实未标记和已结历史')
    parent, gate = matches[0], gates[0]
    require(parent['id'] != gate['id'] and parent['parent_issue_id'] is None
            and parent['assignee_id'] is None and parent['status'] in ('backlog', 'done')
            and not marker(parent, SHIP) and not marker(gate, PARENT)
            and gate['parent_issue_id'] == parent['id'] and gate['stage'] is None
            and not marker(parent, OPTIONAL) and not marker(gate, OPTIONAL)
            and gate['status'] != 'cancelled' and (parent['status'] == 'backlog' or gate['status'] == 'done'), '版本归属、状态或执行人异常')
    parts = [r for r in rows.values() if r['parent_issue_id'] == parent['id'] and r != gate]
    require(not any(marker(r, SHIP) or marker(r, PARENT) or marker(r, OPTIONAL) not in (None, version)
                    for r in parts), '版本下存在冲突的归属')
    required = {r['id']: r['revision'] for r in parts if not marker(r, OPTIONAL)}
    optional = sorted(r['id'] for r in parts if marker(r, OPTIONAL))
    # 可选项的日常进度不改变已验范围。必需项重开、依赖移除或增补都使旧回执失效。
    dependencies = {b['id']: b['status'] for b in gate['blocked_by']}
    original = read('issue', 'get', parent['id'])
    require(all(original[k] == parent[k] for k in ('id', 'workspace_id', 'project_id', 'revision')),
            '父卡在核对期间发生变化')
    before = (original['description'] or '').partition('## 版本交付 · ')[0].rstrip()
    detail = read('issue', 'get', gate['id'])
    require(all(detail[k] == gate[k] for k in ('id', 'workspace_id', 'project_id', 'revision', 'parent_issue_id')),
            '发布卡发生变化')
    scope = [ws, pid, flow, seats, delivery, version, before, parent['id'], gate['id'], detail['description_revision'],
             required, optional, dependencies]
    digest = sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()
    plan = dict(version=version, delivery=delivery, parent=parent['id'], ship=gate['id'], scope=digest,
                required=sorted(required), optional=optional, parent_status=parent['status'],
                ship_status=gate['status'])
    return plan, rows, seats


def quiet(read, uid):
    require(not read('issue', 'runs', uid, '--active')
            and not any(w['enabled'] or w.get('paused_reason') for w in read('issue', 'wakeup', 'list', uid)),
            '仍有执行或唤醒，保留现场')


def provision(read, ws, pid, version, parent_body, ship_body):
    """同一项目的唯一登记者持有写权。遇到旧版或半成品只查回。"""
    require(version and VERSION.fullmatch(version), '先核实明确的目标版本')
    baseline = route(read, ws, pid)
    rows = inventory(read, ws, pid)
    if any(marker(r, k) == version for r in rows.values() for k in (PARENT, SHIP)):
        plan = snapshot(read, ws, pid, version)[0]
        require(plan['parent_status'] == 'backlog' and plan['ship_status'] != 'done', '版本已结束')
        return plan
    token = re.compile(re.escape(version) + r'(?![0-9A-Za-z.-])', re.I)
    require(not any(token.search(r['title']) and (not r['parent_issue_id'] or '发布' in r['title'])
                    for r in rows.values()), '有未标记的同版候选，先核对历史和实际归属')
    name = read('project', 'get', pid)['title'].split(' · ')[-1]
    resolve = mentions.resolver({'id': ws}, read)
    for body in (parent_body, ship_body):
        require(token.search(body) and mentions.transform(body, resolve, allowed=[])[0] == body,
                '两份正文须写明目标版本且无提及')
    parent_id = None
    for key, title, body in ((PARENT, f'{name} {version}｜研发与交付汇总', parent_body),
                             (SHIP, f'{version}｜整版验收与发布', ship_body)):
        require(route(read, ws, pid) == baseline and rows == inventory(read, ws, pid), '登记期间项目发生变化')
        link = ['--parent', parent_id] if parent_id else []
        new = read('issue', 'create', '--project', pid, '--title', title, '--description', body,
                   '--status', 'backlog', '--pr-auto-complete', 'off', *link)
        uid = new['id']
        card = read('issue', 'get', uid)
        require(uid not in rows and card['workspace_id'] == ws and card['project_id'] == pid
                and card['status'] == 'backlog' and card['assignee_id'] is None and card['title'] == title
                and card['parent_issue_id'] == parent_id and card['description'] == body
                and read('issue', 'pull-requests', uid)['auto_complete']['issue_disabled'] is True
                and not read('issue', 'runs', uid), '登记结果不符，仅查回已有卡')
        quiet(read, uid)
        require(route(read, ws, pid) == baseline, '工作流已变更')
        read('issue', 'metadata', 'set', uid, '--key', key, '--type', 'string', '--value', version)
        current = inventory(read, ws, pid)
        require(marker(current[uid], key) == version and set(current) == set(rows) | {uid}
                and all(current[i] == rows[i] for i in rows if i != parent_id), '登记期间有并发改动，先查回')
        rows = current
        parent_id = parent_id or uid
    return snapshot(read, ws, pid, version)[0]


def child_idle(read, ws, uid, analyst):
    active = read('issue', 'runs', uid, '--active')
    if active:
        identity = project.task_identity()
        require(len(active) == 1 and identity == (ws, analyst, active[0]['id'])
                and active[0]['issue_id'] == uid and active[0]['workspace_id'] == ws
                and active[0]['agent_id'] == analyst and active[0]['status'] == 'running',
                '不可改挂正在由他人执行的需求')
    require(not any(w['enabled'] or w.get('paused_reason') for w in read('issue', 'wakeup', 'list', uid)),
            '已存在唤醒，先核实原入口')


def attach(read, ws, pid, version, uid, expected):
    def check():
        plan, rows, seats = snapshot(read, ws, pid, version)
        parent, gate, child = rows[plan['parent']], rows[plan['ship']], rows[uid]
        require(parent['id'] == expected and parent['status'] == 'backlog' and open_card(gate)
                and open_card(child) and not marker(child, PARENT) and not marker(child, SHIP)
                and child['stage'] is None and child['parent_issue_id'] in (None, expected)
                and marker(child, OPTIONAL) in (None, version)
                and not any(r['parent_issue_id'] == uid for r in rows.values()),
                '目标版本已变化或不允许重挂此卡')
        return plan, child, seats[0]
    plan, child, analyst = check()
    if child['parent_issue_id'] is None:
        quiet(read, expected)
        quiet(read, plan['ship'])
        child_idle(read, ws, uid, analyst)
        require(check() == (plan, child, analyst), '挂接前工单发生变化')
        read('issue', 'update', uid, '--parent', expected, '--no-start')
        current = read('issue', 'get', uid)
        require(current['parent_issue_id'] == expected and all(current[k] == child[k] for k in
                ('id', 'project_id', 'workspace_id', 'assignee_id', 'status')), '挂接读回不符，查原请求')
        child_idle(read, ws, uid, analyst)
    return dict(parent=expected, issue=uid, ship=plan['ship'])


def receipts(read, gate, plan, seats, head=None):
    records = {}
    # 只接收当前两席在同一发布卡上各自留下的最后一份原始回执。
    for post in sorted(read('issue', 'comment', 'list', gate, '--full'), key=lambda p: p['created_at']):
        if post.get('parent_id') or post['author_type'] != 'agent' or post['author_id'] not in seats[-2:]:
            continue
        lines = [line for line in post['content'].splitlines() if line.startswith('Kit release v1 ')]
        if not lines:
            continue
        require(len(lines) == 1 and post['issue_id'] == gate and post['revision'] == 1
                and post.get('source_task_id') and not post.get('content_truncated'), '须用未编辑的原始发布回执')
        records[post['author_id']] = post, json.loads(lines[0][len('Kit release v1 '):])
    require(set(records) == set(seats[-2:]), '缺少独立验证或正式交付回执')
    (review, verified), (close, result) = (records[s] for s in seats[-2:])
    require(review['created_at'] < close['created_at'] and review['source_task_id'] != close['source_task_id']
            and result['review'] == review['id'] and verified['result'] == 'accepted'
            and result['result'] == 'released' and result['candidate'] == verified['candidate']
            and re.fullmatch('[0-9a-f]{40}|[0-9a-f]{64}', result['candidate'])
            and all(x['scope'] == plan['scope'] and x['version'] == plan['version']
                    and re.fullmatch(r'https://[^\s()<>\[\]]+', x['evidence']) for x in (verified, result)),
            '候选、范围、发布时间或证据不一致')
    if head is None:
        require('head' not in verified and 'head' not in result, '涉及 PR 时须用 delivery.py close 核验实际合入')
        require(not read('issue', 'pull-requests', gate)['pull_requests']
                and not any(r['name'] == DELIVERY_FIELDS['review']['name'] and r.get('value')
                            for r in read('issue', 'property', 'list', gate)),
                '有关联 PR 或独立合入回执，须用 delivery.py close 核实')
    else:
        require(re.fullmatch('[0-9a-f]{40}', head) and verified.get('head') == result.get('head') == head,
                '发布证据与已验 PR head 不一致')
    return verified, result, close['id']


def finish(read, ws, pid, version, ship, *, preflight=False, head=None):
    plan, rows, seats = snapshot(read, ws, pid, version)
    parent, gate = rows[plan['parent']], rows[plan['ship']]
    require(gate['id'] == ship and gate['status'] == (plan['delivery'] if preflight else 'done')
            and gate['assignee_id'] == seats[-1]
            and not gate['blocked_count'] and not parent['blocked_count']
            and all(b['status'] == 'done' for b in gate['blocked_by'])
            and set(plan['required']) <= {b['id'] for b in gate['blocked_by']}
            and not set(plan['optional']).intersection(b['id'] for b in gate['blocked_by'])
            and all(rows[i]['status'] == 'done' for i in plan['required']), '尚未核齐发布卡及必需交付')
    proof = receipts(read, ship, plan, seats, head)
    verified, result, comment = proof
    uid = parent['id']
    record = read('issue', 'get', uid)
    require(record['id'] == uid and record['revision'] == parent['revision']
            and record['project_id'] == pid and record['workspace_id'] == ws, '父卡发生变化')
    section = ('## 版本交付 · ' + version + '\n\n'
               f"由 [{gate['identifier']}](mention://issue/{ship}) 完成发布验收。"
               f"候选 `{result['candidate']}`。[独立验收]({verified['evidence']}) · "
               f"[发布与安装回验]({result['evidence']})\n\n交付回执 `{comment}`")
    before = record['description'] or ''
    if parent['status'] == 'done':
        require(not preflight and before.endswith(section), '已关闭的父卡与本次回执不符，不重开')
        return dict(parent=uid, changed=False)
    require('## 版本交付 · ' not in before, '已有回填，核对原请求')
    identity = project.task_identity()
    require(identity and identity[:2] == (ws, seats[-1]), '只有本次发布协调席可回填')
    body = before + ('\n\n' if before else '') + section
    resolve = mentions.resolver({'id': ws}, read)
    require(mentions.transform(body, resolve, allowed=[])[0] == body, '回填引用需核实')
    quiet(read, uid)
    latest, current, owners = snapshot(read, ws, pid, version)
    require(latest == plan and current[uid] == parent and current[ship] == gate and seats == owners
            and receipts(read, ship, plan, seats, head) == proof, '发布范围或回执发生变化')
    active = read('issue', 'runs', ship, '--active')
    require(len(active) == 1 and active[0]['id'] == identity[2] and active[0]['status'] == 'running'
            and active[0]['issue_id'] == ship and active[0]['workspace_id'] == ws
            and active[0]['agent_id'] == seats[-1], '核实发布卡唯一在途协调席')
    if preflight:
        return dict(parent=uid, ready=True, changed=False)
    read('issue', 'update', uid, '--description', body, '--description-base-revision',
         str(record['description_revision']), '--status', 'done', '--no-start')
    saved = read('issue', 'get', uid)
    require(saved['description'] == body and saved['status'] == 'done'
            and all(saved[k] == record[k] for k in ('id', 'workspace_id', 'project_id', 'assignee_id')),
            '父卡回填读回不一致，查原请求')
    quiet(read, uid)
    return dict(parent=uid, changed=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace-id')
    parser.add_argument('--profile')
    parser.add_argument('--project', required=True, type=project.full_uuid)
    parser.add_argument('--version')
    parser.add_argument('action', choices=('plan', 'provision', 'attach', 'preflight', 'finish'))
    parser.add_argument('--issue', type=project.full_uuid)
    parser.add_argument('--parent', type=project.full_uuid)
    parser.add_argument('--parent-body', type=Path)
    parser.add_argument('--ship-body', type=Path)
    args = parser.parse_args()
    workspace, read = project.native_workspace(args.profile, args.workspace_id)
    scope = read, workspace['id'], args.project, args.version
    if args.action == 'plan':
        data = snapshot(*scope)[0]
    elif args.action == 'provision':
        require(args.parent_body and args.ship_body, '先按项目规则准备父卡和发布卡正文')
        data = provision(*scope, args.parent_body.read_text(encoding='utf-8').strip(),
                         args.ship_body.read_text(encoding='utf-8').strip())
    elif args.action == 'attach':
        require(args.version and args.issue and args.parent, '挂接须指定版本、需求与父卡 UUID')
        data = attach(*scope, args.issue, args.parent)
    else:
        require(args.version and args.issue, '收尾须指定版本及发布卡 UUID')
        data = finish(*scope, args.issue, preflight=args.action == 'preflight')
    print(json.dumps(data, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, TypeError, KeyError, AttributeError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(f'版本核查中止，写入结果未知时只查回原卡：{exc}')
