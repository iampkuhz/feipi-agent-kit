"""获准的原席一次只交办一项。已有同范围卡、目标不明或登记后中断时只查回。"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import decision
from upstream import classify, comments, MACHINE, single_run
import wait
from wait import CommandError, fingerprint, require
from wait_legacy import one


def inventory(project):
    rows = {}
    while True:
        page = wait.client('issue', 'list', '--project', project, '--include-closed', '--limit', '100',
                           '--offset', str(len(rows)), '--fields', 'id,title,status,revision,project_id')
        for row in page['issues']:
            require(row['project_id'] == project and row['id'] not in rows, '查重期间项目清单变化')
            rows[row['id']] = row
        if not page['has_more']:
            require(page['total'] == len(rows), '查重清单不完整')
            return rows
        require(page['issues'], '缺少后续项目清单')


def routing(card, gap):
    pid, owner, ws = gap['project'], gap['owner'], card['workspace_id']
    require(pid != card['project_id'], '项目内返修沿原流程')
    project = wait.client('project', 'get', pid)
    workflow = wait.client('project', 'workflow', 'get', pid)
    agent = wait.client('agent', 'get', owner)
    require(project['id'] == workflow['project_id'] == pid and not project.get('archived_at')
            and project['status'] == 'in_progress' and project['lead_type'] == 'agent'
            and project['lead_id'] == agent['id'] == owner and not agent.get('archived_at')
            and agent['runtime_bound'] and project['workspace_id'] == agent['workspace_id'] == ws,
            '生产项目或接手角色不符')
    flow = workflow['workflow']
    todo = one((s for s in flow['steps'] if s['status_key'] == 'todo'), '缺少唯一 Todo')
    require(flow['id'] == project['workflow_id'] and flow['workspace_id'] == ws
            and todo['handler'] == {'type': 'project_lead'}, '非项目负责人接单，交还授权路由')
    bindings = [wait.client('project', 'resource', 'list', p) for p in (card['project_id'], pid)]
    paths = []
    for resources, expected in zip(bindings, (card['project_id'], pid)):
        require(all(r['workspace_id'] == ws and r['project_id'] == expected for r in resources),
                '资源归属不符')
        paths.append({r['resource_ref']['local_path'].rstrip('/') for r in resources
                      if r['resource_type'] == 'local_directory'})
    require(not any(a == b or a.startswith(b + '/') or b.startswith(a + '/') for a in paths[0] for b in paths[1]),
            '目录冲突，先交回写域')
    return fingerprint([project['description'], flow, bindings, agent['instructions'], agent['permission_mode'],
                        agent['invocation_targets'], agent['runtime_id'], agent['skills']])


def source_route(card, agent):
    pid = card['project_id']
    actual = wait.client('project', 'workflow', 'get', pid)
    flow = actual['workflow']
    require(actual['project_id'] == pid and flow['workspace_id'] == card['workspace_id'], '原项目路由不符')
    stage = card['status']
    if stage == 'blocked':
        prior = wait.record(card['id'], previous=True)
        require(prior and prior['owner'] == agent and prior.get('anchor') and not prior.get('consumed'),
                '先核实原等待归属')
        wait.check_path(card['id'], prior, False)
        stage = prior['stage']
    steps = {s['status_key']: s.get('handler') for s in flow['steps']}
    if steps.get('todo') == {'type': 'project_lead'}:
        project = wait.client('project', 'get', pid)
        require(project['id'] == pid and project['workspace_id'] == card['workspace_id']
                and not project.get('archived_at') and project['lead_type'] == 'agent'
                and project['lead_id'] == agent and project['workflow_id'] == flow['id']
                and stage in ('in_progress', 'in_review') and steps.get(stage) == {'type': 'none'},
                '原项目负责人或阶段已变化')
        return fingerprint([flow, project['description']])
    require(steps.get(stage) == {'type': 'agent', 'id': agent}, '原席已变化')
    return fingerprint(flow)


def prepare(record, sources, key, body):
    ws, owner, run_id = wait.identity()
    uid = record['issue']
    card = wait.client('issue', 'get', uid)
    require(card['id'] == uid and card['workspace_id'] == ws and card['project_id'] == record['project']
            and card['assignee_type'] == 'agent' and card['assignee_id'] == owner
            and card['status'] in ('in_progress', 'in_review', 'blocked'), '核对原卡、阶段及负责人')
    run = wait.active_run(uid, ws, owner, run_id)
    single_run(run, comments(card, sources))
    gap = one((g for g in record['gaps'] if g['key'] == key), '选定一项独立交付')
    require(gap['kind'] in MACHINE and classify(card, gap, sources) == 'locate_producer',
            '已有生产者、缺授权或非独立机器缺项')
    scope = gap['project'] + '/' + key
    grant = decision.source(dict(gap, scope=scope), 'dispatch', sources=sources)
    require(grant and grant.get('owner') == gap['owner'] and grant.get('artifact') == gap['artifact']
            and grant.get('sha256') == decision.digest(body) and decision.text(body)
            and 'mention://' not in body.casefold() and gap['version'] in body and gap['condition'] in body,
            '缺少目标负责人、脱敏交接或同版交办授权')
    route = fingerprint([source_route(card, owner), routing(card, gap)])
    rows = inventory(gap['project'])
    token = fingerprint([ws, uid, gap['project'], gap['artifact'], gap['version']])[:32]
    title = '跨项目返修 ' + gap['title'] + ' [' + token + ']'
    require(decision.text(gap['title']) and len(title) <= 160 and '\n' not in title
            and 'mention://' not in title.casefold(), '请核对脱敏标题')
    matches = [r['id'] for r in rows.values() if token in r['title'] or gap['title'] in r['title']]
    marker = 'kit_order.' + token
    if marker in wait.client('issue', 'metadata', 'list', uid) or matches:
        return dict(state='reconcile', issues=matches)
    require(not any(g is not gap and g['project'] == gap['project'] and g.get('artifact') == gap['artifact']
                    for g in record['gaps']), '同一产物有多个交办项，先核实范围')
    preview = fingerprint([card['revision'], wait.trigger(run), record, sources, route, rows, title, body])
    return dict(state='preview', preview=preview, request=marker, title=title, target=gap['project'],
                owner=gap['owner'], trigger=fingerprint(wait.trigger(run)), inventory=fingerprint(rows), revision=card['revision'], route=route)


def order(record, sources, key, body, send=None):
    sources = decision.current_sources(sources)
    with wait.task_lock():
        plan = prepare(record, sources, key, body)
        if not send or plan['state'] != 'preview':
            return plan
        require(send == plan['preview'], '预演后目标、授权或查重范围变化')
        uid, pid = record['issue'], plan['target']
        ws, agent, run = wait.identity()
        # CLI 创建无幂等键。先持久化唯一发送意图，丢回执不补发。
        require(plan == prepare(record, sources, key, body), '发送前现场已变化')
        wait.client('issue', 'metadata', 'set', uid, '--key', plan['request'], '--type', 'string',
                    '--value', send, output=False)
        card = wait.client('issue', 'get', uid)
        require(card['revision'] == plan['revision'] + 1 and card['metadata'].get(plan['request']) == send
                and card['assignee_id'] == agent and card['workspace_id'] == ws
                and card['project_id'] == record['project'], '交办登记冲突，只查回')
        gap = next(g for g in record['gaps'] if g['key'] == key)
        require(fingerprint([source_route(card, agent), routing(card, gap)]) == plan['route']
                and fingerprint(inventory(pid)) == plan['inventory'],
                '登记后同范围清单或路由变化，停止交办')
        current = wait.active_run(uid, ws, agent, run)
        single_run(current, comments(card, sources))
        require(wait.client('issue', 'get', uid) == card and fingerprint(wait.trigger(current)) == plan['trigger'],
                '登记后原卡或触发发生变化，停止交办')
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            path = Path(folder) / 'order.md'
            path.write_text(body, encoding='utf-8')
            try:
                wait.client('issue', 'create', '--project', pid, '--status', 'todo',
                            '--title', plan['title'], '--description-file', str(path))
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
        row = one((r for r in inventory(pid).values() if r['title'] == plan['title']),
                  '未核实唯一交办结果，按登记和目标清单查回，禁止补发')
        target = wait.client('issue', 'get', row['id'])
        require(target['id'] == row['id'] and target['project_id'] == pid and target['workspace_id'] == ws
                and target['description'] == body and target['creator_type'] == 'agent'
                and target['creator_id'] == agent and target['assignee_type'] == 'agent'
                and target['assignee_id'] == plan['owner'], '核对已登记的交办结果，禁止补发')
        runs = wait.client('issue', 'runs', target['id'], '--active')
        require(len(runs) <= 1 and all(r['issue_id'] == target['id'] and r['workspace_id'] == ws
                                     and r['agent_id'] == plan['owner'] for r in runs),
                '生产卡运行或身份冲突，禁止补发')
        return dict(state='created', issue=target['id'], status=target['status'], runs=[r['status'] for r in runs])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('record', type=Path)
    parser.add_argument('key')
    parser.add_argument('--sources', required=True, type=Path)
    parser.add_argument('--body', required=True, type=Path)
    parser.add_argument('--send')
    args = parser.parse_args()
    print(json.dumps(order(json.loads(args.record.read_text(encoding='utf-8')),
                           json.loads(args.sources.read_text(encoding='utf-8')), args.key,
                           args.body.read_text(encoding='utf-8'), args.send), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error) if isinstance(error, CommandError) else '缺少读取或交办条件，先查请求记录和生产项目')
