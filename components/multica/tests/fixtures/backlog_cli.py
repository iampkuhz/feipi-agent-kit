#!/usr/bin/env python3
"""用隔离数据模拟 Multica 查询及原子提交。"""
from contextlib import closing
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import sys
from time import monotonic, sleep
from uuid import UUID


ADMISSION = 'kit-backlog-admission-v1'
RECEIPT = 'kit-backlog-take-v1'
RUNTIME = str(UUID(int=9))


def snapshot(fixture, card, db=None):
    analyst = fixture['workflow']['workflow']['steps'][1]['handler']['id']
    data = {
        'protocol': ADMISSION, 'result': 'ready', 'issue_id': card['id'], 'workspace_id': card['workspace_id'],
        'project_id': card['project_id'], 'revision': card['revision'],
        'analyst_id': analyst, 'runtime_id': RUNTIME,
        'agent_capacity': {'limit': 100, 'occupied': 0},
        'runtime_capacity': {'limit': 100, 'occupied': 0}, 'runtime_online': True,
        'active_work': False, 'effective_wakeup': False, 'write_domain_busy': False,
    }
    data.update(fixture.get('admission', {}))
    if db is not None:
        for field in ('agent', 'runtime'):
            key = 'analyst_id' if field == 'agent' else 'runtime_id'
            used, = db.execute(f'SELECT count(*) FROM runs WHERE {key}=? AND active=1', (data[key],)).fetchone()
            capacity = data[field + '_capacity']
            data[field + '_capacity'] = dict(capacity, occupied=capacity['occupied'] + used)
        domain = fixture.get('write_domain')
        if domain:
            target = PurePosixPath(domain)
            owners = db.execute('SELECT write_domain FROM runs WHERE write_domain IS NOT NULL AND active=1')
            data['write_domain_busy'] = any(
                target.is_relative_to(owner) or PurePosixPath(owner).is_relative_to(target) for owner, in owners)
    return data


def rejection(data):
    for flag, reason in (
        ('active_work', 'active_run'), ('effective_wakeup', 'effective_wakeup'),
        ('write_domain_busy', 'write_domain_busy'),
    ):
        if data[flag]:
            return reason
    if not data['runtime_online']:
        return 'runtime_unavailable'
    for resource in ('agent', 'runtime'):
        quota = data[resource + '_capacity']
        if quota['occupied'] >= quota['limit']:
            return resource + '_capacity_full'
    return None


def dependency_rejection(card):
    details, count = card['blocked_by'], card['blocked_count']
    if not isinstance(details, list) or type(count) is not int:
        return 'dependency_snapshot_inconsistent'
    states = {}
    for ref in details:
        if not isinstance(ref, dict) or not isinstance(ref.get('id'), str) or type(ref.get('closed')) is not bool:
            return 'dependency_snapshot_inconsistent'
        if states.setdefault(ref['id'], ref['closed']) != ref['closed']:
            return 'dependency_snapshot_inconsistent'
    if count != sum(not closed for closed in states.values()):
        return 'dependency_snapshot_inconsistent'
    return 'dependencies_pending' if count else None


def shared_reply(path, fixture, card, args, intent=None):
    with closing(sqlite3.connect(path, timeout=15)) as db, db:
        db.execute('''CREATE TABLE IF NOT EXISTS runs (
            issue_id TEXT PRIMARY KEY, marker TEXT UNIQUE, run_id TEXT,
            analyst_id TEXT, runtime_id TEXT, write_domain TEXT, active INTEGER DEFAULT 1
        )''')
        if args == ['--admission']:
            return snapshot(fixture, card, db)
        db.execute('BEGIN IMMEDIATE')
        existing = db.execute('SELECT run_id FROM runs WHERE issue_id=? AND marker=?',
                              (card['id'], intent['marker'])).fetchone()
        data = snapshot(fixture, card, db)
        checked = '--require-admission' in args
        receipt = {'protocol': ADMISSION if checked else RECEIPT, 'issue_id': card['id'], 'marker': intent['marker']}
        if existing:
            return dict(receipt, result='dispatched', run_id=existing[0])
        if checked:
            data.update(fixture.get('submit_admission', {}))
            current = dict(card, **fixture.get('submit_issue', {}))
            reason = dependency_rejection(current) or rejection(data)
            if current['revision'] != intent['expected_revision'] or not current['metadata']['kit.backlog.approved']:
                reason = 'qualification_changed'
            if args[-1] != data['runtime_id']:
                reason = 'runtime_changed'
            if reason:
                return dict(receipt, result='not_admitted', reason=reason)
        run_id = str(UUID(int=UUID(card['id']).int + 1000))
        db.execute('''INSERT INTO runs (issue_id, marker, run_id, analyst_id, runtime_id, write_domain)
            VALUES (?, ?, ?, ?, ?, ?)''',
                   (card['id'], intent['marker'], run_id, data['analyst_id'], data['runtime_id'],
                    fixture.get('write_domain')))
        return dict(receipt, result='dispatched', run_id=run_id)


fixture = json.loads(Path(os.environ['BACKLOG_TEST_FIXTURE']).read_text(encoding='utf-8'))
shared = fixture.get('shared_admission_db')
if shared and Path(shared).exists():
    with closing(sqlite3.connect(shared, timeout=15)) as db:
        try:
            moved = {issue_id for issue_id, in db.execute('SELECT issue_id FROM runs')}
        except sqlite3.OperationalError:
            # 尚无提交，另一进程可能刚打开数据库。
            moved = set()
        for card in fixture['issues']:
            if card['id'] in moved:
                card.update(status='todo', revision=card['revision'] + 1)
raw = sys.argv[1:]
if 'profile' in fixture:
    assert raw[:2] == ['--profile', fixture['profile']]
    raw = raw[2:]
workspace_flag, workspace, *args, output_flag, output = raw
with Path(os.environ['BACKLOG_TEST_CALLS']).open('a', encoding='utf-8') as log:
    log.write(json.dumps(args) + '\n')
assert (workspace_flag, workspace) == ('--workspace-id', fixture['workspace_id'])
assert (output_flag, output) == ('--output', 'json')

if args == ['workspace', 'get']:
    result = {'id': fixture['workspace_id']}
elif args == ['project', 'workflow', 'get', fixture['project_id']]:
    result = fixture['workflow']
elif args[:2] == ['issue', 'list']:
    options = dict(zip(args[2::2], args[3::2]))
    assert options['--project'] == fixture['project_id']
    assert options['--status'] == 'backlog'
    assert options['--metadata'] == fixture['marker_key'] + '=true'
    assert options['--sort'] == 'created_at' and options['--direction'] == 'asc'
    marker = fixture['marker_key']
    ids = [row['id'] for row in fixture['issues'] if row['status'] == 'backlog'
           and row['metadata'].get(marker) is True]
    ids += fixture.get('stale_list_ids', [])
    offset, limit = int(options['--offset']), int(options['--limit'])
    result = {'issues': [{'id': value} for value in ids[offset:offset + limit]],
              'offset': offset, 'has_more': offset + limit < len(ids)}
elif args[:2] == ['issue', 'get'] and len(args) == 3:
    if args[2] == fixture.get('fail_get'):
        sys.exit(1)
    result = next(row for row in fixture['issues'] if row['id'] == args[2])
elif args[:2] == ['issue', 'runs'] and args[3:] == ['--active']:
    result = fixture['active'].get(args[2], [])
elif args[:2] == ['issue', 'runs'] and len(args) == 3:
    if args[2] == fixture.get('fail_runs'):
        sys.exit(1)
    result = fixture.get('runs', {}).get(args[2], [])
elif args[:2] == ['issue', 'timeline'] and args[3:6] == ['--action', 'status_changed', '--since']:
    result = fixture.get('timeline', {}).get(args[2], [])
elif args[:2] == ['issue', 'backlog-take'] and 'dispatch' in fixture:
    protocol = RECEIPT
    issue = next(row for row in fixture['issues'] if row['id'] == args[2])
    receipt_file = Path(os.environ['BACKLOG_TEST_FIXTURE']).with_name('native-receipt.json')
    if args[3:4] == ['--submit']:
        intent = json.load(sys.stdin)
        with receipt_file.with_name('submissions.jsonl').open('a', encoding='utf-8') as log:
            log.write(json.dumps(intent) + '\n')
        assert intent['expected_revision'] == 1 and intent['project_id'] == fixture['project_id']
        mode = fixture['dispatch']
        if '--require-admission' in args:
            protocol = ADMISSION
        if shared:
            result = shared_reply(shared, fixture, issue, args[3:], intent)
        elif mode in ('lost', 'success'):
            result = {'protocol': protocol, 'result': 'dispatched', 'issue_id': args[2], 'marker': intent['marker'],
                      'run_id': '00000000-0000-0000-0000-000000000081'}
            receipt_file.write_text(json.dumps(result), encoding='utf-8')
            if mode == 'lost':
                sys.exit(1)
        elif mode == 'retry':
            result = {'protocol': protocol, 'result': 'retryable_not_applied', 'reason': 'transaction_rolled_back',
                      'issue_id': args[2], 'marker': intent['marker']}
        else:
            sys.exit(1)
    elif args[3:4] == ['--marker']:
        result = json.loads(receipt_file.read_text(encoding='utf-8')) if receipt_file.exists() else {}
        if result.get('marker') != args[4]:
            result = {'protocol': ADMISSION, 'result': 'unknown', 'issue_id': args[2], 'marker': args[4]}
            if fixture.get('receipt_missing'):
                result['reason'] = 'receipt_missing'
    else:
        if args[2] in fixture.get('unavailable', []):
            sys.exit(1)
        if args[3:] != ['--admission'] or fixture.get('legacy_ready'):
            result = {'protocol': protocol, 'result': 'ready'}
        else:
            result = shared_reply(shared, fixture, issue, args[3:]) if shared else snapshot(fixture, issue)
            if fixture.get('admission_barrier'):
                barrier = Path(fixture['admission_barrier'])
                (barrier / args[2]).touch()
                deadline = monotonic() + 8
                while len(list(barrier.iterdir())) < 2:
                    if monotonic() > deadline:
                        sys.exit('并发夹具未到达容量查询')
                    sleep(0.02)
    result.update(fixture.get('receipt_override', {}).get(args[3], {}))
else:
    sys.exit('只读替身拒绝未知命令')
print(json.dumps(result))
