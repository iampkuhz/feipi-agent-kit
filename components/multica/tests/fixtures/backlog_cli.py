#!/usr/bin/env python3
"""以分页列表、当前快照和 Run 回执模拟 Multica 只读命令。"""
import json
import os
from pathlib import Path
import sys


workspace_flag, workspace, *args, output_flag, output = sys.argv[1:]
fixture = json.loads(Path(os.environ['BACKLOG_TEST_FIXTURE']).read_text(encoding='utf-8'))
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
else:
    sys.exit('只读替身拒绝未知命令')
print(json.dumps(result))
