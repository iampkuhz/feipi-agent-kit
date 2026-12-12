#!/usr/bin/env python3
"""以本轮测试目录中的配置模拟原生 CLI 回执。"""
import json
import os
from pathlib import Path
import sys

path = Path(os.environ['MULTICA_FIXTURE'])
state = json.loads(path.read_text(encoding='utf-8'))
args = sys.argv[1:]

if Path(sys.argv[0]).name == 'gh':
    endpoint = args[1]
    if '/pulls/' in endpoint:
        response = state['pr']
    elif '/git/ref/' in endpoint:
        response = {'object': {'sha': state['tip']}}
    elif '/compare/' in endpoint:
        response = {'status': state['comparison']}
    else:
        response = {'full_name': 'owner/repo', 'default_branch': 'main'}
    print(json.dumps(response))
    sys.exit(0)

if args[:2] == ['--server-url', 'https://multica.invalid']:
    args = args[2:]
if args[:2] == ['--workspace-id', '00000000-0000-4000-8000-000000000001']:
    args = args[2:]
assert args[-2:] == ['--output', 'json']
args = args[:-2]
command = tuple(args[:2])
agents = state['agents']
workspace = '00000000-0000-4000-8000-000000000001'
runtime = '00000000-0000-4000-8003-000000000001'
response = None
if command == ('workspace', 'list'):
    response = [{'id': workspace, 'name': '试点'}]
elif command == ('runtime', 'list'):
    response = [{'id': runtime, 'name': '试点执行机', 'provider': 'codex', 'runtime_mode': 'local', 'workspace_id': workspace}]
elif command == ('skill', 'list'):
    response = [{'id': 'skill-id', 'name': 'feipi-multica-manage-tasks'},
                {'id': 'sharpen-id', 'name': 'feitato-sharpen-task'},
                {'id': 'tdd-id', 'name': 'feitato-verify-bug-fix-with-tdd'},
                {'id': 'bench-id', 'name': 'feitato-verify-benchmarks'},
                {'id': 'mode-id', 'name': 'feitato-mode'}]
elif command == ('agent', 'list'):
    response = list(agents.values())
elif command == ('agent', 'create') or command == ('agent', 'update'):
    pairs = args[2:] if command[1] == 'create' else args[3:]
    options = {flag[2:].replace('-', '_'): value for flag, value in zip(pairs[::2], pairs[1::2], strict=True)}
    if 'max_concurrent_tasks' in options:
        options['max_concurrent_tasks'] = int(options['max_concurrent_tasks'])
    agent_id = args[2] if command[1] == 'update' else f'00000000-0000-4000-8000-{len(agents)+1:012}'
    if command[1] == 'create':
        agents[agent_id] = {'id': agent_id, 'workspace_id': workspace, 'runtime_id': runtime}
    agents[agent_id].update(options)
    state['writes'].append([command[1], agent_id])
    response = agents[agent_id]
elif args[:3] == ['agent', 'skills', 'list']:
    response = agents[args[3]].get('skills', [])
elif args[:3] == ['agent', 'skills', 'set']:
    agents[args[3]]['skills'] = [{'id': value, 'enabled': True}
                               for value in args[4].split('=', 1)[1].split(',') if value]
    state['writes'].append(['skills', args[3]])
elif command == ('issue', 'create'):
    assert args[args.index('--pr-auto-complete')+1] == 'off'
    assert sys.stdin.read().strip()
    properties = dict(args[i+1].split('=', 1) for i,v in enumerate(args) if v=='--property')
    response = {'id': 'issue-id', 'workspace_id': workspace, 'identifier': 'T-1',
                'project_id': args[args.index('--project')+1],
                'status': args[args.index('--status')+1], 'properties': properties}
    state['issue'] = response
    state['writes'].append(['create-issue', properties])
elif command == ('issue', 'get'):
    response = state['issue']
elif args[:3] == ['issue', 'property', 'set']:
    state['issue']['properties'][args[args.index('--name')+1]]=args[args.index('--value')+1]
elif args[:3] == ['issue', 'property', 'list']:
    response = [{'name': key, 'type': 'text', 'value': value} for key, value in state['issue']['properties'].items()]
elif command == ('issue', 'pull-requests'):
    response = {'auto_complete': {'issue_disabled': True}, 'pull_requests': [
        {'repo_owner': 'owner', 'repo_name': 'repo', 'number': 9, 'provider': 'github'}]}
elif command == ('issue', 'status'):
    state['issue']['status'] = args[3]
    state['writes'].append(['status', args[3]])
    response = state['issue']
elif args[:3] == ['project', 'workflow', 'get']:
    response = {'workflow': {'steps': [{'status_key': 'in_review', 'next_status_key': 'started_2'},
                                       {'status_key': 'started_2', 'next_status_key': 'done'}]}}
elif command == ('project', 'get'):
    response = {'id': args[2], 'workspace_id': workspace}
elif command == ('issue-status', 'list'):
    response = [{'key': 'started_2', 'name': '待合入', 'category': 'in_progress'}]
elif command == ('workflow', 'list'):
    response = list(state['workflows'].values())
elif command in (('workflow', 'create'), ('workflow', 'update')):
    if state.get('fail_workflow'):
        sys.exit(3)
    workflow_id = ('00000000-0000-4000-8001-000000000001' if command[1] == 'create' else args[2])
    response = state['workflows'].setdefault(workflow_id, {'id': workflow_id})
    if command[1] == 'create':
        response['name'] = args[args.index('--name')+1]
    response['steps'] = json.loads(Path(args[args.index('--steps-file')+1]).read_text())
    state['writes'].append([command[1] + '-workflow', workflow_id])
elif args[:3] == ['project', 'workflow', 'set']:
    state['workflows'][args[4]]['project_ids'] = [args[3]]
    state['writes'].append(['bind-workflow', args[3]])
else:
    sys.exit(f'Fixture 不支持命令：{args[:3]}')
path.write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')
print(json.dumps(response, ensure_ascii=False))
