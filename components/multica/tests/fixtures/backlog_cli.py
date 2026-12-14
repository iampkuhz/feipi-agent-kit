#!/usr/bin/env python3
"""以分页列表、当前快照和 Run 回执模拟 Multica 只读命令。"""
import json
import os
from pathlib import Path
import sys


fixture = json.loads(Path(os.environ['BACKLOG_TEST_FIXTURE']).read_text(encoding='utf-8'))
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
    protocol = 'kit-backlog-take-v1'
    receipt_file = Path(os.environ['BACKLOG_TEST_FIXTURE']).with_name('native-receipt.json')
    if args[3:] == ['--submit']:
        intent = json.load(sys.stdin)
        with receipt_file.with_name('submissions.jsonl').open('a', encoding='utf-8') as log:
            log.write(json.dumps(intent) + '\n')
        assert intent['expected_revision'] == 1 and intent['project_id'] == fixture['project_id']
        mode = fixture['dispatch']
        if mode in ('lost', 'success'):
            result = {'protocol': protocol, 'result': 'dispatched', 'issue_id': args[2], 'marker': intent['marker'],
                      'run_id': '00000000-0000-0000-0000-000000000081'}
            receipt_file.write_text(json.dumps(result), encoding='utf-8')
            if mode == 'lost':
                sys.exit(1)
        elif mode == 'retry':
            result = {'protocol': protocol, 'result': 'retryable_not_applied', 'reason': 'transaction_rolled_back'}
        else:
            sys.exit(1)
    elif args[3:4] == ['--marker']:
        result = json.loads(receipt_file.read_text(encoding='utf-8')) if receipt_file.exists() else {}
        if result.get('marker') != args[4]:
            result = {'protocol': protocol, 'result': 'unknown'}
            if fixture.get('receipt_missing'):
                result['reason'] = 'receipt_missing'
    else:
        if args[2] in fixture.get('unavailable', []):
            sys.exit(1)
        result = {'protocol': protocol, 'result': 'ready'}
else:
    sys.exit('只读替身拒绝未知命令')
print(json.dumps(result))
