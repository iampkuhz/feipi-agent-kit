#!/usr/bin/env python3
"""以本轮测试目录中的配置模拟原生 CLI 回执。"""
import json
import os
from pathlib import Path
import sys

def multica(args, state):
    profile = None
    if args[:1] == ['--profile']:
        profile = args[1]
        args = args[2:]
    server = state.get('daemon_servers', {}).get(profile, 'https://multica.invalid')
    if args[:1] == ['--server-url']:
        assert args[1] == server
        args = args[2:]
    requested_workspace = os.environ.get('MULTICA_WORKSPACE_ID')
    if args[:1] == ['--workspace-id']:
        requested_workspace = args[1]
        args = args[2:]
    assert args[-2:] == ['--output', 'json']
    args = args[:-2]
    command = tuple(args[:2])
    if command[0] == 'project' and command != ('project', 'list'):
        assert os.environ.get('MULTICA_TASK_ENV_FILE'), '组件发布只需判断工作区有无项目'
    agents = state['agents']
    workspace = state.get('expected_workspace', '00000000-0000-4000-8000-000000000001')
    runtime = state.get('expected_runtime', '00000000-0000-4000-8003-000000000001')
    runtime_profiles = state.get('expected_runtime_profiles', {})
    if command not in (('daemon', 'status'), ('workspace', 'list')):
        assert requested_workspace == workspace, (command, requested_workspace, workspace)
        if command == ('runtime', 'list'):
            assert profile in state.get('runtime_list_profiles', [state.get('expected_profile', profile)])
        elif command == ('skill', 'import') and state.get('skill_import_profiles'):
            assert profile in state['skill_import_profiles']
        elif command == ('agent', 'update') and runtime_profiles:
            target = args[args.index('--runtime-id') + 1] if '--runtime-id' in args else agents[args[2]]['runtime_id']
            assert profile == runtime_profiles[target]
        elif command == ('agent', 'skills') and runtime_profiles:
            assert profile == runtime_profiles[agents[args[3]]['runtime_id']]
        elif command[1] in ('list', 'get') and command[0] in ('agent', 'skill', 'workflow', 'squad', 'project'):
            assert profile in state.get('workspace_read_profiles', [state.get('expected_profile', profile)])
        else:
            assert profile == state.get('expected_profile', profile)
    response = None
    if command == ('daemon', 'status'):
        reported = state.get('daemon_workspaces', {'desktop': [{'id': workspace, 'runtimes': [runtime]}]}).get(profile, [])
        running = bool(reported) and not state.get('stopped')
        response = {'status': 'running' if running else 'stopped', 'server_url': server,
                    'daemon_id': state.get('daemon_id'),
                    'workspaces': reported if running else []}
    elif command == ('workspace', 'list'):
        response = state.get('workspace_names', [{'id': workspace, 'name': 'Kit 测试工作区'}])
    elif command == ('runtime', 'list'):
        if profile in state.get('failed_runtime_profiles', []):
            sys.exit('Fixture 无法列出 runtime')
        response = state.get('runtime_rows', [{'id': runtime, 'name': 'Codex', 'provider': 'codex',
                                               'runtime_mode': 'local', 'workspace_id': workspace,
                                               'status': 'online'}])
    elif command == ('skill', 'list'):
        response = [{key: row[key] for key in ('id', 'name', 'updated_at')} for row in state['skills'].values()]
    elif command == ('skill', 'get'):
        assert not state.get('forbid_skill_details'), '同版本重复发布应复用 Skill 列表'
        response = state['skills'][args[2]]
    elif command == ('skill', 'import'):
        from zipfile import ZipFile
        with ZipFile(args[args.index('--file') + 1]) as archive:
            name = Path(archive.filename).stem
            skill_id = name
            revision = state['skills'].get(skill_id, {}).get('revision', 0) + 1
            row = {'id': skill_id, 'name': name, 'workspace_id': workspace,
                   'revision': revision, 'updated_at': str(revision), 'content': archive.read('SKILL.md').decode(),
                   'files': [{'path': path, 'content': archive.read(path).decode()} for path in archive.namelist()
                             if path != 'SKILL.md']}
        state['skills'][skill_id] = row
        state['writes'].append(['import', skill_id])
        response = {'skill': row}
    elif command == ('property', 'list'):
        response = list(state['properties'].values())
    elif command == ('property', 'create'):
        name = args[args.index('--name') + 1]
        response = {'id': f'field-{len(state["properties"])}', 'name': name,
                    'type': args[args.index('--type') + 1], 'description': args[args.index('--description') + 1]}
        state['properties'][name] = response
        state['writes'].append(['property', name])
    elif command == ('property', 'update'):
        response = next(row for row in state['properties'].values() if row['id'] == args[2])
        response['description'] = args[args.index('--description') + 1]
        state['writes'].append(['property-update', response['name']])
    elif command == ('agent', 'list'):
        response = [] if profile in state.get('hidden_agent_profiles', []) else list(agents.values())
    elif command == ('agent', 'get'):
        assert profile not in state.get('hidden_agent_profiles', [])
        if state.get('change_proxy_on_recheck') and agents[args[2]]['name'] == 'Coordinator':
            if state.get('proxy_seen'):
                agents[args[2]]['instructions'] = '并发修改'
            state['proxy_seen'] = True
        response = {'runtime_bound': True, 'has_custom_env': False, 'mcp_config': None,
                    'mcp_config_redacted': False, 'runtime_config': {}, 'disabled_runtime_skills': [],
                    **agents[args[2]]}
    elif command == ('agent', 'create') or command == ('agent', 'update'):
        pairs = args[2:] if command[1] == 'create' else args[3:]
        options = {flag[2:].replace('-', '_'): value for flag, value in zip(pairs[::2], pairs[1::2], strict=True)}
        if 'max_concurrent_tasks' in options:
            options['max_concurrent_tasks'] = int(options['max_concurrent_tasks'])
        for key in ('custom_args', 'conversation_starters'):
            if key in options:
                options[key] = json.loads(options[key])
        agent_id = args[2] if command[1] == 'update' else f'00000000-0000-4000-8000-{len(agents)+1:012}'
        if 'runtime_id' in options and not runtime_profiles:
            assert options['runtime_id'] == runtime
        if command[1] == 'create':
            assert 'runtime_id' in options
            agents[agent_id] = {'id': agent_id, 'workspace_id': workspace}
            if state.get('paired_owner'):
                agents[agent_id].update(owner_id=state['paired_owner'], visibility='private', invocation_targets=[])
        agents[agent_id].update(options)
        state['writes'].append([command[1], agent_id])
        if state.get('interrupt_agent_update'):
            import signal
            assert os.getpid() == os.getpgrp(), '应由发布入口直接接收前台信号'
            signal.raise_signal(signal.SIGINT)
        response = agents[agent_id]
    elif command == ('agent', 'restore'):
        response = agents[args[2]]
        assert response['archived_at']
        response['archived_at'] = None
        state['writes'].append(['restore', args[2]])
    elif args[:3] == ['agent', 'skills', 'list']:
        assert not state.get('forbid_agent_skill_details'), '已同步 Agent 应复用列表中的 Skill 挂载'
        response = agents[args[3]].get('skills', [])
    elif args[:3] == ['agent', 'skills', 'add']:
        assert args[4] == '--skill-ids'
        attached = agents[args[3]].setdefault('skills', [])
        for key in args[5].split(','):
            assert key not in {s['id'] for s in attached}
            attached.append({'id': key, 'name': state['skills'][key]['name'], 'enabled': True})
        state['writes'].append(['add-skills', args[3]])
        if state.pop('lost_skill_reply', False):
            sys.exit('已写入，回执丢失')
    elif args[:3] == ['agent', 'skills', 'set']:
        agents[args[3]]['skills'] = [{'id': value, 'enabled': True, 'name': state['skills'][value]['name']}
                                   for value in args[4].split('=', 1)[1].split(',') if value]
        state['writes'].append(['skills', args[3]])
    elif command == ('issue', 'list'):
        response = dict(issues=[], has_more=False, total=0, offset=0)
    elif command == ('issue', 'get'):
        response = state['issue']
    elif args[:3] == ['issue', 'property', 'set']:
        state['issue']['properties'][args[args.index('--name')+1]]=args[args.index('--value')+1]
    elif args[:3] == ['issue', 'property', 'list']:
        response = [{'name': key, 'type': 'text', 'value': value} for key, value in state['issue']['properties'].items()]
    elif command == ('issue', 'pull-requests'):
        response = {'auto_complete': {'issue_disabled': state.get('auto_off', True)}, 'pull_requests': [
            {'repo_owner': 'owner', 'repo_name': 'repo', 'number': 9, 'provider': 'github'}]}
    elif command == ('issue', 'status'):
        state['issue']['status'] = args[3]
        state['writes'].append(['status', args[3]])
        response = state['issue']
    elif args[:3] == ['project', 'workflow', 'get']:
        response = {'workflow': {'steps': [{'status_key': 'in_review', 'next_status_key': 'delivery'},
                                           {'status_key': 'delivery', 'next_status_key': 'done'}]}}
    elif command == ('issue-status', 'list'):
        response = state.get('statuses', [{'key': 'delivery', 'name': 'Delivery', 'category': 'in_progress'}])
    elif command == ('issue-status', 'create'):
        response = {k: args[args.index('--' + k) + 1] for k in ('name', 'key', 'category', 'color')}
        state['statuses'].append(response)
        state['writes'].append(['create-status', response['key']])
    elif command[0] == 'squad':
        squads = state['squads']
        if command == ('squad', 'list'):
            response = list(squads.values())
        elif command == ('squad', 'get'):
            response = squads[args[2]]
        elif command in (('squad', 'create'), ('squad', 'update')):
            verb = command[1]
            pairs = args[2:] if verb == 'create' else args[3:]
            fields = {flag[2:].replace('-', '_'): value for flag, value in zip(pairs[::2], pairs[1::2], strict=True)}
            leader = fields.pop('leader', None)
            if verb == 'create':
                squad_id = f'00000000-0000-4000-8004-{len(squads)+1:012}'
                squads[squad_id] = {'id': squad_id, 'workspace_id': workspace, 'handoff_mode': 'leader'}
            else:
                squad_id = args[2]
            response = squads[squad_id]
            response.update(fields)
            if leader:
                assert leader in agents
                response['leader_id'] = leader
                state['squad_members'].setdefault(squad_id, {}).setdefault(
                    f'agent:{leader}', {'squad_id': squad_id, 'member_id': leader, 'member_type': 'agent', 'role': 'leader'})
            state['writes'].append([verb + '-squad', squad_id])
        elif command == ('squad', 'member'):
            action, squad_id = args[2:4]
            members = state['squad_members'][squad_id]
            if action == 'list':
                response = list(members.values())
            else:
                if state.get('fail_squad_member') == action:
                    sys.exit(3)
                member_id = args[args.index('--member-id') + 1]
                type_flag = '--member-type' if action == 'set-role' else '--type'
                member_type = args[args.index(type_flag) + 1]
                identity = f'{member_type}:{member_id}'
                if action == 'remove':
                    assert member_type != 'agent' or member_id != squads[squad_id]['leader_id']
                    del members[identity]
                else:
                    role = args[args.index('--role') + 1]
                    assert (identity in members) == (action == 'set-role')
                    response = {'squad_id': squad_id, 'member_id': member_id, 'member_type': member_type, 'role': role}
                    members[identity] = response
                state['writes'].append([action + '-squad-member', member_id])
        else:
            sys.exit(f'Fixture 不支持 Squad 命令：{args[:3]}')
    elif command == ('project', 'list'):
        assert not state.get('forbid_project_list'), '指定对象升级不应访问项目'
        response = state.get('visible_projects', {}).get(profile, state.get('new_projects', []))
        if state.pop('project_during_confirmation', False):
            state['new_projects'] = [{'id': 'new'}]
    elif command == ('workflow', 'get'):
        response = state['workflows'][args[2]]
    elif command == ('workflow', 'list'):
        if profile in state.get('failed_workflow_profiles', []):
            sys.exit(3)
        response = list(state['workflows'].values())
        if 'first_projects' in state:
            response = [dict(response[0], project_ids=state.pop('first_projects'))]
    elif command in (('workflow', 'create'), ('workflow', 'update')):
        if state.get('fail_workflow'):
            sys.exit(3)
        if command[1] == 'create':
            workflow_id = f'00000000-0000-4000-8001-{len(state["workflows"])+1:012}'
            response = {'id': workflow_id, 'workspace_id': workspace}
            state['workflows'][workflow_id] = response
        else:
            workflow_id = args[2]
            response = state['workflows'][workflow_id]
        if '--name' in args:
            response['name'] = args[args.index('--name')+1]
        response['description'] = args[args.index('--description') + 1]
        response['steps'] = json.loads(Path(args[args.index('--steps-file')+1]).read_text())
        state['writes'].append([command[1] + '-workflow', workflow_id])
    else:
        sys.exit(f'Fixture 不支持命令：{args[:3]}')
    if (command == ('workflow', 'get') and 'projects_after_update' in state
            and ['update-workflow', args[2]] in state['writes']):
        response = dict(response, project_ids=state['projects_after_update'])
    if state.get('hide_workflow_projects'):
        # 两个查询都按调用者可见性过滤，工作区内实际关联保持不变。
        if command == ('workflow', 'list'):
            response = [dict(flow, project_ids=[]) for flow in response]
        elif command == ('workflow', 'get'):
            response = dict(response, project_ids=[])
    return command, response


if __name__ == '__main__':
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
            sys.exit('Fixture 不支持该 GitHub API')
        print(json.dumps(response))
        sys.exit(0)

    command, response = multica(args, state)
    if command not in (('skill', 'get'), ('skill', 'list')):
        path.write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(response, ensure_ascii=False))
