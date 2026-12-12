"""验证 Multica Agent 同步和 Git 检出准备。"""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import pty
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4


SOURCE = Path(__file__).resolve().parents[1]
FAKE_CLI = '''
import json, os, sys
from pathlib import Path
from uuid import uuid4

path = Path(os.environ['TEST_MULTICA_STATE'])
state = json.loads(path.read_text())
assert Path(__file__).name == state.get('cli_name', 'multica')
args = sys.argv[1:]
profile = None
if args[0] == '--profile':
    profile = args[1]
    assert profile == state.get('profile', 'poolab')
    args = args[2:]
if 'expected_profile' in state:
    assert profile == state['expected_profile']
server = state.get('server_url', 'https://api.multica.ai')
if args == ['config', 'show']:
    print(f'server_url: {server}')
    print('token: synthetic-private-config')
    sys.exit(0)
if state.get('expired'):
    sys.exit('CLI 模拟敏感错误正文')
assert args[:2] == ['--server-url', server]
*args, output, output_format = args[2:]
assert (output, output_format) == ('--output', 'json')
workspace = state['workspace']
if args[0] == '--workspace-id':
    assert args[1] == workspace
    args = args[2:]
else:
    assert args in (['workspace', 'get'], ['workspace', 'list'])
command = tuple(args[:2])
agents = state['agents']
if command == ('workspace', 'get') and args[2:] in ([], [workspace]):
    if not args[2:] and state.get('no_current_workspace'):
        sys.exit(1)
    result = state['workspaces'][0]
elif command == ('workspace', 'list'):
    result = state['workspaces']
elif command == ('daemon', 'status'):
    result = state['daemon']
elif command == ('runtime', 'list'):
    result = state['runtimes']
elif command == ('agent', 'list'):
    result = list(agents.values())
elif command == ('agent', 'get'):
    result = agents[args[2]]
elif command in {('agent', 'create'), ('agent', 'update')}:
    creating = command[1] == 'create'
    agent_id = str(uuid4()) if creating else args[2]
    fields = iter(args[2:] if creating else args[3:])
    patch = {flag[2:].replace('-', '_'): value for flag, value in zip(fields, fields)}
    if 'max_concurrent_tasks' in patch:
        patch['max_concurrent_tasks'] = int(patch['max_concurrent_tasks'])
    result = agents.setdefault(agent_id, {'id': agent_id, 'workspace_id': workspace})
    result.update(patch)
    state['writes'].append(command[1])
elif command == ('workflow', 'list'):
    result = list(state.get('workflows', {}).values())
elif command in {('workflow', 'create'), ('workflow', 'update')}:
    if state.get('fail_workflow'):
        sys.exit(3)
    creating = command[1] == 'create'
    workflow_id = str(uuid4()) if creating else args[2]
    workflows = state.setdefault('workflows', {})
    result = workflows.setdefault(workflow_id, {'id': workflow_id})
    if creating:
        result['name'] = args[args.index('--name') + 1]
    result['steps'] = json.loads(Path(args[args.index('--steps-file') + 1]).read_text())
    state['writes'].append(command[1] + '-workflow')
    path.write_text(json.dumps(state))
elif args[:3] == ['project', 'workflow', 'set']:
    project, workflow_id = args[3:]
    state.setdefault('projects', {})[project] = workflow_id
    state['workflows'][workflow_id]['project_ids'] = [project]
    state['writes'].append('bind-workflow')
    result = None
    path.write_text(json.dumps(state))
elif command == ('skill', 'list'):
    result = state['skills']
elif command == ('agent', 'skills') and args[2] == 'list':
    result = [{'id': sid} for sid in agents[args[3]].get('skills', [])]
elif command == ('agent', 'skills') and args[2] == 'set':
    if state.get('fail_skill_set'):
        sys.exit(1)
    assert args[4] == '--skill-ids'
    agents[args[3]]['skills'] = args[5].split(',') if args[5] else []
    state['writes'].append('skills')
    result = None
else:
    sys.exit('unknown Multica command: ' + ' '.join(args[:2]))
if command in {('agent', 'create'), ('agent', 'update')} or args[:3] == ['agent', 'skills', 'set']:
    path.write_text(json.dumps(state))
print(json.dumps(result))
'''


class InstallAgentsTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix='multica-install-test-')
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.component = self.root / 'component'
        shutil.copytree(SOURCE, self.component, ignore=shutil.ignore_patterns('tests', '__pycache__'))
        legacy = json.loads((SOURCE / 'config/agents.json').read_text())['agents'][0]
        legacy['provider'] = legacy.pop('runtime')
        self.catalog = self.component / 'config/runtime-agents.json'
        self.catalog.write_text(json.dumps({'schema': 1, 'agents': [legacy]}))
        self.entry = self.root / 'multica-agents'
        self.entry.symlink_to('component/install-agents')
        self.link = self.root / '.local/bin/multica-agents'
        self.selection = self.root / '.local/state/multica/agent-install/cli-selection.json'
        self.workspace, self.runtime, self.skill, daemon_id = (str(uuid4()) for _ in range(4))
        self.state_file = self.root / 'platform.json'
        self.save_state({'workspace': self.workspace,
            'workspaces': [{'id': self.workspace, 'name': '我的工作区', 'slug': 'test-space'}],
            'daemon': {'status': 'running', 'profile': 'poolab', 'daemon_id': daemon_id,
                       'server_url': 'https://api.multica.ai',
                       'workspaces': [{'id': self.workspace, 'runtimes': [self.runtime]}]},
            'runtimes': [{'id': self.runtime, 'name': 'Codex (dev-host)', 'custom_name': 'Poolab',
                          'provider': 'codex', 'status': 'online',
                          'workspace_id': self.workspace, 'daemon_id': daemon_id}],
            'agents': {}, 'skills': [{'id': self.skill, 'name': 'test-skill'}], 'writes': []})
        cli = self.root / 'multica'
        cli.write_text('#!/usr/bin/env python3\n' + FAKE_CLI)
        cli.chmod(0o700)
        self.env = {key: value for key, value in os.environ.items() if not key.startswith('MULTICA_')}
        self.env.update(HOME=scratch.name, PATH=scratch.name + os.pathsep + os.environ['PATH'],
                        TEST_MULTICA_STATE=str(self.state_file))

    def save_state(self, state):
        self.state_file.write_text(json.dumps(state))

    def state(self):
        return json.loads(self.state_file.read_text())

    def command(self, action, *args, expected=0, automatic=False, profile='poolab'):
        scope = [] if automatic else ['--workspace-id', self.workspace, '--runtime-id', self.runtime]
        login = ['--profile', profile] if profile else []
        return self.invoke(str(self.entry), *([action] if action else []), *scope, *login, *args, expected=expected)

    def invoke(self, command, *args, expected=0, cwd=None, env=None):
        result = subprocess.run([command, *args], env=env if env is not None else self.env, cwd=cwd or self.root,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    def change_declaration(self, **values):
        data = json.loads(self.catalog.read_text())
        data['agents'][0].update(values)
        self.catalog.write_text(json.dumps(data))

    def test_native_workflow_install_uses_role_ids_and_binds_only_after_success(self):
        shutil.copyfile(SOURCE / 'config/runtime-agents.json', self.catalog)
        project = str(uuid4())
        args = ('--workflow', '工程交付', '--project', project)
        self.command(None, '--preview', *args)
        self.assertEqual(self.state()['writes'], [])
        self.command(None, *args)
        state = self.state()
        workflow_id = state['projects'][project]
        steps = state['workflows'][workflow_id]['steps']
        self.assertEqual([step['status_key'] for step in steps if 'status_key' in step],
                         ['backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled'])
        self.assertEqual(steps[4]['new_status']['name'], '待合入')
        self.assertEqual({step['handler']['id'] for step in steps if 'handler' in step}, set(state['agents']))
        self.assertEqual(state['writes'][-2:], ['create-workflow', 'bind-workflow'])

        self.command(None, *args)
        state = self.state()
        self.assertEqual(list(state['workflows']), [workflow_id])
        self.assertEqual(state['writes'][-2:], ['update-workflow', 'bind-workflow'])

        state['fail_workflow'] = True
        self.save_state(state)
        failure = self.command(None, *args, expected=1)
        self.assertIn('workflow update 失败（退出码 3）', failure.stderr)
        self.assertEqual(self.state()['writes'], state['writes'])

    def test_common_roles_install_once_and_migrate_builder_in_place(self):
        self.change_declaration(model='existing-model', thinking_level='xhigh')
        self.command(None)
        builder = next(iter(self.state()['agents']))
        shutil.copyfile(SOURCE / 'config/runtime-agents.json', self.catalog)

        preview = self.command(None, '--preview')
        self.assertIn('Feitato Implementer: 更新', preview.stdout)
        self.assertEqual(self.state()['writes'], ['create'])
        self.command(None)
        self.command(None)

        installed = self.state()['agents']
        self.assertEqual(set(row['name'] for row in installed.values()), {
            'Feitato Coordinator', 'Feitato Analyst', 'Feitato Implementer', 'Feitato Verifier',
        })
        self.assertEqual(installed[builder]['name'], 'Feitato Implementer')
        self.assertEqual((installed[builder]['model'], installed[builder]['thinking_level']), ('existing-model', 'xhigh'))
        self.assertTrue(all('model' not in row and 'thinking_level' not in row
                            for aid, row in installed.items() if aid != builder))
        self.assertEqual({row['runtime_id'] for row in installed.values()}, {self.runtime})
        self.assertEqual(len({row['instructions'] for row in installed.values()}), 4)
        self.assertCountEqual(self.state()['writes'], ['create', 'create', 'create', 'update', 'create'])

    def test_two_runtimes_install_independent_role_sets(self):
        shutil.copyfile(SOURCE / 'config/runtime-agents.json', self.catalog)
        self.command(None)
        state = self.state()
        for agent in state['agents'].values():
            agent.update(model='daily-model', thinking_level='xhigh')
        isolated = str(uuid4())
        state['runtimes'].append({**state['runtimes'][0], 'id': isolated, 'custom_name': 'LexiFlow',
                                  'daemon_id': str(uuid4())})
        self.save_state(state)
        daily = state['agents']

        scope = ('--workspace', 'test-space', '--runtime', 'LexiFlow')
        prefix = ('--name-prefix', 'LexiFlow')
        directory = self.selection.parent / self.workspace
        daily_receipt = directory / (self.runtime + '.json')
        isolated_receipt = directory / (isolated + '.json')
        daily_receipt_before = daily_receipt.read_bytes()
        unprefixed = self.command(None, *scope, '--preview', automatic=True, expected=1)
        self.assertIn('其他 runtime', unprefixed.stderr)
        preview = self.command(None, *scope, *prefix, '--preview', automatic=True)
        for agent in daily.values():
            self.assertIn(f"LexiFlow {agent['name']}: 创建", preview.stdout)
        self.assertEqual(self.state(), state)
        self.assertFalse(isolated_receipt.exists())

        self.assertIn('Agent 同步成功', self.command(None, *scope, *prefix, automatic=True).stdout)
        installed = self.state()
        self.assertEqual(len(installed['agents']), 2 * len(daily))
        self.assertEqual(installed['writes'], ['create'] * (2 * len(daily)))
        daily_bindings = json.loads(daily_receipt_before)
        receipt = json.loads(isolated_receipt.read_bytes())
        self.assertEqual(receipt['name_prefix'], 'LexiFlow')
        self.assertEqual(set(receipt['bindings']), set(daily_bindings))
        self.assertEqual(len(set(receipt['bindings'].values())), len(daily_bindings))
        for key, daily_id in daily_bindings.items():
            isolated_id = receipt['bindings'][key]
            self.assertNotIn(isolated_id, daily)
            self.assertEqual(installed['agents'][daily_id], daily[daily_id])
            agent = installed['agents'][isolated_id]
            self.assertEqual(agent['name'], f"LexiFlow {daily[daily_id]['name']}")
            self.assertEqual(agent['runtime_id'], isolated)
            self.assertEqual(agent['instructions'], daily[daily_id]['instructions'])
            self.assertNotIn('model', agent)
            self.assertNotIn('thinking_level', agent)

        isolated_receipt_before = isolated_receipt.read_bytes()
        self.assertEqual(self.command(None, *scope, *prefix, automatic=True).stdout.count('已同步'), len(daily))
        self.assertEqual(self.command(None).stdout.count('已同步'), len(daily))
        for args in ((), ('--name-prefix', 'Other')):
            failed = self.command(None, *scope, *args, automatic=True, expected=1)
            self.assertIn('要求 --name-prefix LexiFlow', failed.stderr)
        failed = self.command(None, *prefix, expected=1)
        self.assertIn('已有无前缀的安装回执', failed.stderr)
        self.assertEqual(self.state(), installed)
        self.assertEqual(daily_receipt.read_bytes(), daily_receipt_before)
        self.assertEqual(isolated_receipt.read_bytes(), isolated_receipt_before)

    def test_prefixed_collision_and_binding_validate_name_and_runtime(self):
        agent_id = str(uuid4())
        prefix = ('--name-prefix', 'LexiFlow')
        name = 'LexiFlow Codex Builder'
        state = self.state()
        agent = {'id': agent_id, 'name': name, 'workspace_id': self.workspace, 'runtime_id': str(uuid4())}
        state['agents'][agent_id] = agent
        self.save_state(state)
        self.assertIn('其他 runtime', self.command(None, *prefix, expected=1).stderr)
        binding = ('--bind', f'codex-builder={agent_id}')
        self.assertIn('不属于目标', self.command(None, *prefix, *binding, expected=1).stderr)

        agent.update(runtime_id=self.runtime, name='Codex Builder')
        self.save_state(state)
        self.assertIn(f'名称应为 {name}', self.command(None, *prefix, *binding, expected=1).stderr)

        agent['name'] = name.lower()
        self.save_state(state)
        self.assertIn('冲突', self.command(None, *prefix, expected=1).stderr)

        agent['name'] = name
        self.save_state(state)
        failed = self.command(None, *prefix, expected=1)
        self.assertIn(f"--bind 'codex-builder={name}'", failed.stderr)
        self.assertEqual(self.state(), state)
        receipt = self.selection.parent / self.workspace / (self.runtime + '.json')
        self.assertFalse(receipt.exists())

        self.command(None, *prefix, '--bind', name)
        self.assertIn('已同步', self.command(None, *prefix).stdout)
        self.assertEqual(self.state()['writes'], ['update'])
        self.assertEqual(list(self.state()['agents']), [agent_id])
        self.assertEqual(json.loads(receipt.read_bytes())['bindings'], {'codex-builder': agent_id})

    def test_conflict_hint_binds_existing_agent_with_equals_in_prefix(self):
        shutil.copyfile(SOURCE / 'config/runtime-agents.json', self.catalog)
        self.command(None)
        state = self.state()
        daily = state['agents'].copy()
        runtime_id, agent_id = str(uuid4()), str(uuid4())
        state['runtimes'].append({**state['runtimes'][0], 'id': runtime_id, 'custom_name': 'QA',
                                  'daemon_id': str(uuid4())})
        name = 'Env=QA Feitato Coordinator'
        state['agents'][agent_id] = {'id': agent_id, 'name': name, 'workspace_id': self.workspace,
                                     'runtime_id': runtime_id, 'model': 'qa-model'}
        self.save_state(state)
        scope = ('--workspace', 'test-space', '--runtime', 'QA', '--name-prefix', 'Env=QA')
        receipt = self.selection.parent / self.workspace / (runtime_id + '.json')

        failed = self.command(None, *scope, '--preview', automatic=True, expected=1)
        self.assertIn('可用 --bind ', failed.stderr)
        suggested = failed.stderr.partition('可用 ')[2].partition(' 纳入同步。')[0]
        self.assertEqual(self.state(), state)
        self.assertFalse(receipt.exists())

        installed = self.command(None, *scope, *shlex.split(suggested), automatic=True)
        self.assertIn('Agent 同步成功', installed.stdout)
        after = self.state()
        for daily_id, agent in daily.items():
            self.assertEqual(after['agents'][daily_id], agent)
        self.assertEqual(after['agents'][agent_id]['name'], name)
        self.assertEqual(after['agents'][agent_id]['runtime_id'], runtime_id)
        self.assertEqual(after['agents'][agent_id]['model'], 'qa-model')
        bindings = json.loads(receipt.read_bytes())['bindings']
        self.assertEqual(bindings['feitato-coordinator'], agent_id)
        self.assertEqual(len(bindings), len(daily))
        self.assertEqual(self.command(None, *scope, automatic=True).stdout.count('已同步'), len(daily))
        self.assertEqual(self.state(), after)

    def test_automatic_target_requires_a_local_registered_runtime(self):
        state = self.state()
        built_in = state['runtimes'][0]
        other_host = {**built_in, 'id': str(uuid4()), 'daemon_id': str(uuid4())}
        other_workspace = {**built_in, 'id': str(uuid4()), 'workspace_id': str(uuid4())}
        unregistered = {**built_in, 'id': str(uuid4())}
        state['runtimes'].extend([other_host, other_workspace, unregistered])
        registered = state['daemon']['workspaces'][0]['runtimes']
        registered.extend([other_host['id'], other_workspace['id']])
        self.save_state(state)
        self.assertIn('Poolab / Codex', self.command('plan', automatic=True).stdout)
        self.assertEqual(self.state()['writes'], [])
        self.command('install', automatic=True)
        self.assertEqual(next(iter(self.state()['agents'].values()))['runtime_id'], self.runtime)

    def test_automatic_target_rejects_ambiguity_until_explicit(self):
        state = self.state()
        other = {**state['runtimes'][0], 'id': str(uuid4()), 'custom_name': '第二套 Codex'}
        state['runtimes'].append(other)
        state['daemon']['workspaces'][0]['runtimes'].append(other['id'])
        self.save_state(state)
        failed = self.command(None, automatic=True, expected=1)
        self.assertIn('Poolab', failed.stderr)
        self.assertIn('第二套 Codex', failed.stderr)
        self.assertEqual(self.state()['writes'], [])
        self.command('install')
        self.assertEqual(next(iter(self.state()['agents'].values()))['runtime_id'], self.runtime)

    def test_global_command_setup_and_names_without_default_workspace(self):
        state = self.state()
        self.save_state({**state, 'no_current_workspace': True, 'daemon': {'status': 'stopped'}})
        self.assertIn('Poolab', self.command(None, automatic=True, expected=1).stderr)
        self.invoke('./multica-agents', '--setup')
        self.invoke('./multica-agents', '--setup')
        self.assertEqual(self.state()['writes'], [])
        self.assertFalse(self.selection.parent.exists())
        self.assertEqual(self.link.resolve(), (self.component / 'install-agents').resolve())
        outside = self.root / 'outside'
        outside.mkdir()
        env = {**self.env, 'PATH': str(self.link.parent) + os.pathsep + self.env['PATH']}
        for reference in ('我的工作区', 'test-space'):
            result = self.invoke('multica-agents', '--workspace', reference, '--runtime', 'Poolab', cwd=outside, env=env)
            self.assertIn('我的工作区', result.stdout)
        self.assertEqual(self.state()['writes'], ['create'])

    def test_setup_remembers_cli_and_profile_from_two_other_directories(self):
        desktop = self.root / 'Desktop CLI' / 'multica'
        desktop.parent.mkdir()
        cli = self.root / 'multica'
        shutil.copy2(cli, desktop)
        cli.write_text('#!/bin/sh\nprintf "server_url: \\n"\n')
        state = {**self.state(), 'expected_profile': 'poolab'}
        self.save_state(state)
        first, second = self.root / 'outside first', self.root / 'outside second'
        first.mkdir()
        second.mkdir()
        env = {**self.env, 'PATH': str(self.link.parent) + os.pathsep + self.env['PATH']}
        selected = {**env, 'MULTICA_CLI_BIN': str(desktop.relative_to(self.root))}
        self.invoke('./multica-agents', '--setup', env=env)
        failed = self.invoke('multica-agents', '--preview', cwd=first, env=env, expected=1)
        self.assertIn('无法从 CLI 配置读取服务地址', failed.stderr)
        self.assertFalse(self.selection.exists())

        self.invoke('./multica-agents', '--setup', '--profile', 'poolab', env=selected)
        saved = self.selection.read_bytes()
        self.assertNotIn(b'synthetic-private-config', saved)
        value = json.loads(saved)
        self.assertEqual(set(value), {'cli', 'profile', 'server_digest'})
        self.assertEqual((value['cli'], value['profile']), (str(desktop.resolve()), 'poolab'))
        self.assertRegex(value['server_digest'], r'^[0-9a-f]{64}$')
        self.assertEqual(self.selection.stat().st_mode & 0o777, 0o600)
        self.assertIn('创建', self.invoke('multica-agents', '--preview', cwd=first, env=env).stdout)
        self.assertEqual(list(self.selection.parent.iterdir()), [self.selection])
        self.assertEqual(self.state(), state)
        self.invoke('multica-agents', cwd=first, env=env)
        self.assertIn('已同步', self.invoke('multica-agents', cwd=second, env=env).stdout)
        self.assertEqual(self.state()['writes'], ['create'])
        self.invoke('multica-agents', '--setup', cwd=second, env=env)
        self.assertEqual(self.selection.read_bytes(), saved)

        installed = self.state()
        self.save_state({**installed, 'expired': True})
        failure = self.invoke('multica-agents', '--preview', cwd=second, env=env, expected=1)
        self.assertIn('--setup --profile', failure.stderr)
        self.assertNotIn('CLI 模拟敏感错误正文', failure.stderr)
        self.save_state({**installed, 'server_url': 'https://other.example.test'})
        failure = self.invoke('multica-agents', '--preview', cwd=second, env=env, expected=1)
        self.assertIn('服务地址发生变化', failure.stderr)
        removed = desktop.resolve()
        desktop.unlink()
        failure = self.invoke('multica-agents', '--preview', cwd=second, env=env, expected=1)
        self.assertIn(str(removed), failure.stderr)
        self.assertIn('MULTICA_CLI_BIN', failure.stderr)
        self.assertEqual(self.selection.read_bytes(), saved)

    def test_setup_keeps_working_selection_when_reselected_profile_is_expired(self):
        healthy = self.state()
        self.save_state({**healthy, 'no_current_workspace': True, 'workspaces': []})
        self.invoke('./multica-agents', '--setup', '--profile', 'poolab')
        saved = self.selection.read_bytes()
        self.save_state(healthy)

        alternate = self.root / 'other-cli'
        shutil.copy2(self.root / 'multica', alternate)
        expired_state = self.root / 'expired.json'
        expired_state.write_text(json.dumps({
            **healthy, 'cli_name': alternate.name, 'profile': 'stale', 'expected_profile': 'stale', 'expired': True,
        }))
        failed = self.invoke('./multica-agents', '--setup', '--profile', 'stale', expected=1,
                             env={**self.env, 'MULTICA_CLI_BIN': str(alternate),
                                  'TEST_MULTICA_STATE': str(expired_state)})
        self.assertIn('workspace list 失败', failed.stderr)
        self.assertNotIn('CLI 模拟敏感错误正文', failed.stderr)
        self.assertEqual(self.selection.read_bytes(), saved)

        outside = self.root / 'outside after selection'
        outside.mkdir()
        env = {**self.env, 'PATH': str(self.link.parent) + os.pathsep + self.env['PATH']}
        result = self.invoke('multica-agents', '--preview', cwd=outside, env=env)
        self.assertIn('创建', result.stdout)
        self.assertEqual(self.state(), healthy)

    def test_setup_writes_nothing_in_preview_or_task_context(self):
        self.invoke('./multica-agents', '--setup', '--profile', 'poolab', '--preview', expected=1)
        for scope in ({'MULTICA_AGENT_ID': str(uuid4())}, {'MULTICA_TASK_ENV_FILE': str(self.root / 'task.env')},
                      {'MULTICA_TOKEN': 'mat_synthetic'}):
            result = self.invoke('./multica-agents', '--setup', '--profile', 'poolab',
                                 env={**self.env, **scope}, expected=1)
            self.assertIn('登录终端', result.stderr)
        self.assertFalse(self.link.exists())
        self.assertFalse(self.selection.parent.exists())

    def test_interactive_choice_of_runtime(self):
        state = self.state()
        other = {**state['runtimes'][0], 'id': str(uuid4()), 'name': 'Codex Pro (dev-host)'}
        state['runtimes'].append(other)
        state['daemon']['workspaces'][0]['runtimes'].append(other['id'])
        self.save_state(state)
        self.assertIn('Poolab / Codex Pro', self.command(None, '--preview', '--runtime', 'Poolab / Codex Pro',
                                                        automatic=True).stdout)
        master, slave = pty.openpty()
        try:
            os.write(master, b'2\n')
            result = subprocess.run([str(self.entry), '--profile', 'poolab'], stdin=slave,
                                    env=self.env, cwd=self.root, capture_output=True, text=True, timeout=20)
        finally:
            os.close(master)
            os.close(slave)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('1. Poolab / Codex\n', result.stderr)
        self.assertIn('2. Poolab / Codex Pro', result.stderr)
        self.assertEqual(next(iter(self.state()['agents'].values()))['runtime_id'], other['id'])

    def test_create_preview_repeat_and_update_existing_id(self):
        self.assertIn('创建', self.command('plan').stdout)
        self.assertEqual(self.state()['writes'], [])
        self.assertFalse((self.root / '.local').exists())
        self.command('install')
        original = next(iter(self.state()['agents']))
        self.assertIn('已同步', self.command('install').stdout)
        self.change_declaration(name='Updated Builder', model='new-model', max_concurrent_tasks=2)
        (self.component / 'config/instructions/codex-builder.md').write_text('更新后的角色指令。\n')
        self.command('install')
        state = self.state()
        self.assertEqual(state['writes'], ['create', 'update'])
        self.assertEqual(list(state['agents']), [original])
        agent = state['agents'][original]
        self.assertEqual((agent['name'], agent['model'], agent['max_concurrent_tasks']),
                         ('Updated Builder', 'new-model', 2))
        self.assertIn('更新后的角色指令。', agent['instructions'])

    def test_compatible_cli_and_named_profile_isolate_install_receipts(self):
        public = self.root / 'cloud-cli'
        alternate = self.root / 'alternate-cli'
        shutil.copy2(self.root / 'multica', public)
        shutil.copy2(self.root / 'multica', alternate)
        initial = self.state()
        self.save_state({**initial, 'cli_name': public.name, 'expected_profile': 'poolab'})
        self.invoke('./multica-agents', '--setup', '--profile', 'poolab',
                    env={**self.env, 'MULTICA_CLI_BIN': str(public)})
        saved = self.selection.read_bytes()
        self.command('install', profile=None)
        public_agent = next(iter(self.state()['agents']))
        receipts = self.root / '.local/state/multica/agent-install'
        public_receipt = receipts / self.workspace / (self.runtime + '.json')
        self.assertEqual(json.loads(public_receipt.read_text()), {'codex-builder': public_agent})

        alternate_server = 'https://ant.example.test'
        alternate_state = self.root / 'alternate.json'
        initial.update(server_url=alternate_server, profile='ant', cli_name=alternate.name, expected_profile='ant')
        initial['daemon'].update(server_url=alternate_server, profile='ant')
        alternate_state.write_text(json.dumps(initial))
        public_env = self.env
        self.env = {**public_env, 'MULTICA_CLI_BIN': str(alternate), 'TEST_MULTICA_STATE': str(alternate_state)}
        self.assertIn(alternate_server, self.command(None, automatic=True, profile='ant').stdout)
        alternate_install = json.loads(alternate_state.read_text())
        alternate_agent = next(iter(alternate_install['agents']))
        alternate_receipt, = (receipts / 'servers').glob(f'*/{self.workspace}/{self.runtime}.json')
        self.assertEqual(json.loads(alternate_receipt.read_text()), {'codex-builder': alternate_agent})
        self.assertEqual(alternate_install['writes'], ['create'])
        self.assertNotEqual(alternate_agent, public_agent)

        self.env['MULTICA_SERVER_URL'] = 'wss://ant.example.test/ws'
        self.assertIn('已同步', self.command(None, automatic=True, profile='ant').stdout)
        self.assertEqual(json.loads(alternate_state.read_text())['writes'], ['create'])
        self.assertEqual(self.selection.read_bytes(), saved)

        installed = json.loads(alternate_state.read_text())
        alternate_state.write_text(json.dumps({**installed, 'expected_profile': None}))
        self.env.pop('MULTICA_SERVER_URL')
        self.assertIn('已同步', self.command('plan', profile=None).stdout)
        alternate_state.write_text(json.dumps({**installed, 'cli_name': 'multica'}))
        del self.env['MULTICA_CLI_BIN']
        self.assertIn('已同步', self.command('plan', profile='ant').stdout)
        alternate_state.write_text(json.dumps({**installed, 'cli_name': 'multica', 'expected_profile': None}))
        self.env['MULTICA_SERVER_URL'] = alternate_server
        self.assertIn('已同步', self.command('plan', profile=None).stdout)
        self.assertEqual(self.selection.read_bytes(), saved)
        self.assertEqual(json.loads(alternate_state.read_text())['writes'], ['create'])

        alternate_state.write_text(json.dumps(installed))
        self.env.update(MULTICA_CLI_BIN=str(alternate), MULTICA_SERVER_URL='https://api.multica.ai')
        self.invoke('./multica-agents', '--setup', '--profile', 'ant', expected=1)
        self.assertEqual(self.selection.read_bytes(), saved)
        self.env.pop('MULTICA_SERVER_URL')
        self.invoke('./multica-agents', '--setup', '--profile', 'ant')
        self.assertEqual(json.loads(self.selection.read_text())['profile'], 'ant')
        self.assertEqual(json.loads(self.selection.read_text())['cli'], str(alternate))
        del self.env['MULTICA_CLI_BIN']
        self.assertIn('已同步', self.command('plan', automatic=True, profile=None).stdout)
        self.assertEqual(json.loads(alternate_state.read_text())['writes'], ['create'])
        self.assertEqual(json.loads(public_receipt.read_text()), {'codex-builder': public_agent})
        self.env = {**public_env, 'MULTICA_CLI_BIN': str(public)}
        self.assertIn('已同步', self.command(None).stdout)
        self.assertEqual(self.state()['writes'], ['create'])

    def test_automatic_target_does_not_use_daemon_on_another_server(self):
        state = self.state()
        state['daemon']['server_url'] = 'https://other.example.test'
        self.save_state(state)
        self.assertIn('请选择runtime', self.command(None, automatic=True, expected=1).stderr)
        self.assertEqual(self.state()['writes'], [])

    def test_public_server_default_port_reuses_legacy_receipt(self):
        self.command('install')
        self.env['MULTICA_SERVER_URL'] = 'https://api.multica.ai:443'
        self.assertIn('已同步', self.command(None, '--preview', automatic=True).stdout)
        self.assertEqual(self.state()['writes'], ['create'])

    def test_ipv6_server_preserves_brackets_and_non_default_port(self):
        for server, override in (
                ('http://[2001:db8::1]', 'http://[2001:db8::1]:80'),
                ('https://[2001:db8::1]:8443', 'https://[2001:db8::1]:8443')):
            with self.subTest(server=server):
                state = self.state()
                state['server_url'] = state['daemon']['server_url'] = server
                self.save_state(state)
                self.env['MULTICA_SERVER_URL'] = override
                self.assertIn(server, self.command(None, '--preview', automatic=True).stdout)

    def test_invalid_server_port_reports_error_without_installing(self):
        for port in ('', 'abc', '65536'):
            with self.subTest(port=port):
                self.env['MULTICA_SERVER_URL'] = 'https://api.multica.ai:' + port
                self.assertIn('CLI 服务地址端口无效', self.command(None, expected=1).stderr)
        self.assertEqual(self.state()['writes'], [])

    def test_collision_and_explicit_binding_check_runtime(self):
        existing = str(uuid4())
        state = self.state()
        agent = {'id': existing, 'name': 'Codex Builder', 'workspace_id': self.workspace,
                 'runtime_id': str(uuid4())}
        state['agents'][existing] = agent
        self.save_state(state)
        self.assertIn('已存在', self.command('install', expected=1).stderr)
        binding = ('--bind', f'codex-builder={existing}')
        self.assertIn('不属于目标', self.command('install', *binding, expected=1).stderr)
        self.assertEqual(self.state()['writes'], [])
        agent['runtime_id'] = self.runtime
        self.save_state(state)
        self.command(None, '--bind', 'Codex Builder')
        self.command('install')
        self.assertEqual(self.state()['writes'], ['update'])
        self.assertEqual(list(self.state()['agents']), [existing])

    def test_workspace_skills_are_preflighted_and_retried(self):
        self.change_declaration(workspace_skills=['missing'])
        self.assertIn('缺失', self.command('install', expected=1).stderr)
        self.assertEqual(self.state()['writes'], [])
        self.change_declaration(workspace_skills=['test-skill'])
        self.save_state({**self.state(), 'fail_skill_set': True})
        self.command('install', expected=1)
        self.assertEqual(self.state()['writes'], ['create'])
        original = next(iter(self.state()['agents']))
        self.save_state({**self.state(), 'fail_skill_set': False})
        self.command('install')
        self.assertEqual(self.state()['agents'][original]['skills'], [self.skill])
        self.change_declaration(workspace_skills=[])
        self.command('install')
        self.assertEqual(self.state()['agents'][original]['skills'], [])
        self.assertEqual(self.state()['writes'], ['create', 'skills', 'skills'])


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/prepare-feitato.py'
SPEC = importlib.util.spec_from_file_location('prepare_feitato', SCRIPT)
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)


class PrepareFeitatoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.kit = self.root / 'kit'
        self.config = self.root / 'run/.multica/project/resources.json'
        self.config.parent.mkdir(parents=True)
        self.checkout = self.root / 'run/project'
        self.launch = self.checkout.parent
        self.target = self.checkout / '.agents/skills/feitato-mode'

        self.init(self.kit, bootstrap.KIT_URL)
        mode = self.kit / bootstrap.MODE
        for name in ('SKILL.md', 'playbooks/bug-fix.md', 'maintenance/README.md'):
            path = mode / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name + '\n')
        self.commit(self.kit)
        self.pin = {'kit_commit': self.git(self.kit, 'rev-parse', 'HEAD'),
                    'mode_tree': self.git(self.kit, 'rev-parse', 'HEAD:' + bootstrap.MODE)}
        patcher = patch.object(bootstrap, 'KIT', self.kit)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.url = 'https://github.com/example/project.git'
        self.init(self.checkout, self.url)
        (self.checkout / '.gitignore').write_text('/.agents/skills/\n')
        (self.checkout / '.codex').mkdir()
        self.codex = self.checkout / '.codex/config.toml'
        self.codex.write_text('model = "existing"\n')
        self.commit(self.checkout)
        self.head = self.git(self.checkout, 'rev-parse', 'HEAD')
        self.bind()

    def git(self, path, *args):
        return subprocess.run(['git', '-C', path, *args], check=True, text=True,
                              capture_output=True).stdout.strip()

    def init(self, path, url):
        path.mkdir()
        self.git(path, 'init', '--quiet')
        self.git(path, 'remote', 'add', 'origin', url)

    def commit(self, path):
        self.git(path, 'add', '--all')
        self.git(path, '-c', 'user.name=Test', '-c', 'user.email=test@example.com',
                 '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'fixture')

    def bind(self, *, pin=None, head=None, enabled=True):
        description = ('项目说明\n' + bootstrap.BINDING + ' ' + json.dumps(self.pin if pin is None else pin)
                       if enabled else '项目说明')
        self.config.write_text(json.dumps({
            'project_id': 'native-project', 'project_description': description,
            'resources': [{'id': 'native-resource', 'resource_type': 'github_repo',
                           'resource_ref': {'url': self.url, 'ref': self.head if head is None else head}}],
        }))

    def prepare(self, checkout=None):
        return bootstrap.prepare(self.launch, checkout or self.checkout)

    def test_two_clean_checkouts_and_concurrent_reentry_preserve_git_and_codex(self):
        first_status = self.git(self.checkout, 'status', '--porcelain=v1')
        before = self.codex.read_bytes()
        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = [job['status'] for job in executor.map(self.prepare, (None, None))]
        self.assertCountEqual(outcomes, ['installed', 'unchanged'])
        skill = self.target / 'SKILL.md'
        timestamp = skill.stat().st_mtime_ns
        second = self.prepare()
        self.assertEqual(second['status'], 'unchanged')
        self.assertEqual(second['files'], 3)
        self.assertEqual(skill.stat().st_mtime_ns, timestamp)
        self.assertEqual((self.target / 'maintenance/README.md').read_text(), 'maintenance/README.md\n')
        self.assertEqual(self.git(self.checkout, 'rev-parse', 'HEAD'), self.head)
        self.assertEqual(self.git(self.checkout, 'status', '--porcelain=v1'), first_status)
        self.assertEqual(self.codex.read_bytes(), before)

        new_checkout = self.launch / 'second'
        self.git(self.launch, 'clone', '--quiet', str(self.checkout), str(new_checkout))
        self.git(new_checkout, 'remote', 'set-url', 'origin', self.url)
        result = self.prepare(new_checkout)
        self.assertEqual(result['status'], 'installed')
        self.assertEqual(result['mode_tree'], second['mode_tree'])

    def test_unconfigured_project_skips_installation(self):
        self.bind(enabled=False)
        self.assertEqual(self.prepare(), {'status': 'disabled'})
        self.assertFalse(self.target.parent.exists())

    def test_bad_version_and_source_stop_before_any_project_writes(self):
        for key, message in [('kit_commit', 'Kit commit'), ('mode_tree', 'Git tree')]:
            with self.subTest(key=key):
                self.bind(pin={**self.pin, key: '0' * 40})
                with self.assertRaisesRegex(ValueError, message):
                    self.prepare()
        self.bind(head='0' * 40)
        with self.assertRaisesRegex(ValueError, 'Git HEAD 失配'):
            self.prepare()
        self.bind()
        self.git(self.kit, 'remote', 'set-url', 'origin', 'https://github.com/other/kit.git')
        with self.assertRaisesRegex(ValueError, '未授权'):
            self.prepare()
        self.assertFalse(self.target.parent.exists())

    def test_existing_same_name_and_changed_installation_are_preserved(self):
        self.target.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, '同名入口归属'):
            self.prepare()
        self.target.rmdir()
        self.prepare()
        path = self.target / 'playbooks/bug-fix.md'
        path.write_text('local change\n')
        with self.assertRaisesRegex(ValueError, '已安装内容'):
            self.prepare()
        self.assertEqual(path.read_text(), 'local change\n')

    def test_tracked_package_and_missing_ignore_stop_before_installation(self):
        (self.checkout / '.gitignore').write_text('')
        with self.assertRaisesRegex(ValueError, '须已被 Git 忽略'):
            self.prepare()
        self.assertFalse(self.target.parent.exists())
        self.target.mkdir(parents=True)
        path = self.target / 'SKILL.md'
        path.write_text('tracked\n')
        self.git(self.checkout, 'add', str(path))
        with self.assertRaisesRegex(ValueError, 'Git 跟踪文件冲突'):
            self.prepare()
        self.assertEqual(path.read_text(), 'tracked\n')


    def configure_in_place(self):
        self.config = self.checkout / '.multica/project/resources.json'
        self.config.parent.mkdir(parents=True)
        ids = {name: str(uuid4()) for name in ('project', 'resource', 'daemon', 'workspace',
                                              'runtime', 'issue', 'agent', 'run')}
        self.ids = ids
        self.resource = {'id': ids['resource'], 'resource_type': 'local_directory',
                         'resource_ref': {'execution_mode': 'in_place', 'local_path': str(self.checkout),
                                          'daemon_id': ids['daemon']}}
        self.local_pin = {'resource_id': ids['resource'], 'origin': self.url, 'head': self.head}
        self.context = {'project_id': ids['project'], 'resources': [self.resource]}
        self.native = {
            'daemon status': {'status': 'running', 'daemon_id': ids['daemon'],
                              'workspaces': [{'id': ids['workspace'], 'runtimes': [ids['runtime']]}]},
            f"agent tasks {ids['agent']}": [
                {'id': ids['run'], 'issue_id': ids['issue'], 'agent_id': ids['agent'],
                 'workspace_id': ids['workspace'], 'status': 'running', 'work_dir': str(self.checkout),
                 'runtime_id': ids['runtime']},
            ],
            f"issue get {ids['issue']}": {'id': ids['issue'], 'workspace_id': ids['workspace'],
                                         'project_id': ids['project']},
            f"project get {ids['project']}": {'id': ids['project'], 'workspace_id': ids['workspace']},
            f"project resource list {ids['project']}": [
                json.loads(json.dumps({**self.resource, 'project_id': ids['project']})),
            ],
        }
        self.native_file = self.root / 'native.json'
        cli = self.root / 'native-multica'
        cli.write_text('#!/usr/bin/env python3\n' + """
import json
import os
from pathlib import Path
import sys

assert sys.argv[-2:] == ['--output', 'json']
state = json.loads(Path(os.environ['TEST_IN_PLACE_NATIVE']).read_text())
print(json.dumps(state[' '.join(sys.argv[1:-2])]))
""")
        cli.chmod(0o700)
        self.native_env = {
            'MULTICA_CLI_PATH': str(cli), 'MULTICA_DAEMON_PORT': '12345',
            'MULTICA_AGENT_ID': ids['agent'], 'MULTICA_WORKSPACE_ID': ids['workspace'],
            'MULTICA_TASK_ENV_FILE': str(self.root / 'cli-owned-task-env'),
            'TEST_IN_PLACE_NATIVE': str(self.native_file),
        }
        for directory in ('scripts/workbench', 'scripts/harness'):
            shutil.copytree(SCRIPT.parents[3] / directory, self.kit / directory,
                            ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copyfile(SCRIPT.parents[3] / 'scripts/package_skill.py', self.kit / 'scripts/package_skill.py')
        self.launcher = self.kit / SCRIPT.relative_to(SCRIPT.parents[3])
        self.launcher.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPT, self.launcher)
        self.commit(self.kit)
        self.pin['kit_commit'] = self.git(self.kit, 'rev-parse', 'HEAD')
        self.bind_in_place()

    def bind_in_place(self, *, pin=None, enabled=True, live=True):
        description = '项目说明'
        if enabled:
            description += '\n' + bootstrap.BINDING + ' ' + json.dumps(
                {**self.pin, 'in_place': self.local_pin} if pin is None else pin)
        self.context['project_description'] = description
        if live:
            self.native[f"project get {self.ids['project']}"]['description'] = description
        self.config.write_text(json.dumps(self.context))

    def launch_in_place(self, *, cwd=None, launch=None, checkout=None, launcher=None):
        self.native_file.write_text(json.dumps(self.native))
        env = {**os.environ, **self.native_env}
        env.pop('MULTICA_TASK_ID', None)
        return subprocess.run([sys.executable, str(launcher or self.launcher),
                               str(launch or self.checkout), str(checkout or self.checkout)],
                              cwd=cwd or self.checkout, env=env, text=True, capture_output=True)

    def assert_in_place_blocked(self, message, **paths):
        result = self.launch_in_place(**paths)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(message, result.stderr)

    def test_in_place_installs_and_reenters_preserving_git_and_codex(self):
        self.configure_in_place()
        self.native_env['GIT_NO_REPLACE_OBJECTS'] = '1'
        staged = self.checkout / 'staged.txt'
        staged.write_text('staged\n')
        self.git(self.checkout, 'add', staged.name)
        self.codex.write_text('model = "local"\n')
        status = self.git(self.checkout, 'status', '--porcelain=v1')
        index = self.checkout / '.git/index'
        index_before = index.read_bytes()
        tracked = [self.checkout / name for name in self.git(self.checkout, 'ls-files').splitlines()]
        content_before = [path.read_bytes() for path in tracked]
        native_before = self.config.read_bytes()

        for expected in ('installed', 'unchanged'):
            with self.subTest(expected=expected):
                result = self.launch_in_place()
                self.assertEqual(result.returncode, 0, result.stderr)
                receipt = json.loads(result.stdout)
                self.assertEqual(receipt['status'], expected)
                self.assertEqual(receipt['head'], self.head)
                self.assertEqual(receipt['files'], 3)
                self.assertEqual(receipt['resource_id'], self.ids['resource'])
                self.assertEqual(receipt['daemon_id'], self.ids['daemon'])
                self.assertEqual(Path(receipt['skill']), self.target / 'SKILL.md')
        self.assertEqual(self.git(self.checkout, 'rev-parse', 'HEAD'), self.head)
        self.assertEqual(index.read_bytes(), index_before)
        self.assertEqual(self.git(self.checkout, 'status', '--porcelain=v1'), status)
        self.assertEqual([path.read_bytes() for path in tracked], content_before)
        self.assertEqual(self.config.read_bytes(), native_before)

    def test_in_place_requires_opt_in_and_live_project_binding(self):
        self.configure_in_place()
        self.bind_in_place(enabled=False)
        result = self.launch_in_place()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {'status': 'disabled'})
        self.bind_in_place(pin=self.pin)
        self.assert_in_place_blocked('同根启动需要明确')
        self.bind_in_place(pin={**self.pin, 'in_place': {**self.local_pin, 'head': 'main'}})
        self.assert_in_place_blocked('完整 Git HEAD')
        self.bind_in_place(enabled=False)
        self.bind_in_place(live=False)
        self.assert_in_place_blocked('当前项目配置失配')
        self.bind_in_place()
        self.context['project_id'] = str(uuid4())
        self.bind_in_place(live=False)
        self.assert_in_place_blocked('项目身份失配')
        self.assertFalse(self.target.parent.exists())

    def test_in_place_requires_native_daemon_and_unique_running_issue(self):
        self.configure_in_place()
        daemon = self.native['daemon status']
        daemon['daemon_id'] = str(uuid4())
        self.assert_in_place_blocked('daemon 失配')
        daemon['daemon_id'] = self.ids['daemon']
        runs = self.native[f"agent tasks {self.ids['agent']}"]
        run = runs[0]
        runs[:] = [run, {**run, 'id': str(uuid4())}]
        self.assert_in_place_blocked('唯一 Multica 工单 Run')
        for field, wrong in [('work_dir', str(self.root)), ('runtime_id', str(uuid4())),
                             ('status', 'completed'), ('agent_id', str(uuid4()))]:
            with self.subTest(field=field):
                runs[:] = [{**run, field: wrong}]
                self.assert_in_place_blocked('唯一 Multica 工单 Run')
        runs[:] = [run]
        cli = self.native_env['MULTICA_CLI_PATH']
        self.native_env['MULTICA_CLI_PATH'] = str(self.root / 'missing-multica')
        self.assert_in_place_blocked('无法通过本轮 Multica CLI')
        self.native_env['MULTICA_CLI_PATH'] = cli
        self.native_env['MULTICA_DAEMON_PORT'] = ''
        self.assert_in_place_blocked('任务身份和 daemon 端口')
        self.assertFalse(self.target.parent.exists())

    def test_in_place_requires_the_same_single_registered_resource(self):
        self.configure_in_place()
        registered = self.native[f"project resource list {self.ids['project']}"]
        original = registered[0]
        for rows, message in [
            ([], '有且仅有'),
            ([original, original], '有且仅有'),
            ([{**original, 'id': str(uuid4())}], '有且仅有'),
            ([{**original, 'resource_type': 'unknown'}], '有且仅有'),
            ([{**original, 'project_id': str(uuid4())}], '当前登记失配'),
            ([{**original, 'resource_ref': {**original['resource_ref'], 'daemon_id': str(uuid4())}}],
             '当前登记失配'),
        ]:
            with self.subTest(rows=rows):
                registered[:] = rows
                self.assert_in_place_blocked(message)
        registered[:] = [original]
        self.context['resources'] = [self.resource, {'resource_type': 'unknown'}]
        self.bind_in_place()
        self.assert_in_place_blocked('有且仅有')
        self.context['resources'] = [self.resource]
        ref = self.resource['resource_ref']
        for mode in ('worktree', 'unknown', ''):
            with self.subTest(mode=mode):
                ref['execution_mode'] = mode
                self.bind_in_place()
                self.assert_in_place_blocked('明确为 in_place')
        self.assertFalse(self.target.parent.exists())

    def test_in_place_rejects_outside_linked_and_non_root_paths(self):
        self.configure_in_place()
        link = self.root / 'link'
        link.symlink_to(self.checkout, target_is_directory=True)
        self.assert_in_place_blocked('无符号链接', launch=link, checkout=link)
        self.assert_in_place_blocked('无符号链接', checkout=self.launch)
        self.assert_in_place_blocked('无符号链接', cwd=self.launch)
        ref = self.resource['resource_ref']
        for target in (link, self.root):
            ref['local_path'] = str(target)
            self.bind_in_place()
            self.assert_in_place_blocked('实际 Git 根路径')
        ref['local_path'] = str(self.checkout)
        self.bind_in_place()
        sidecar = self.config.parent
        moved = self.root / 'project-sidecar'
        sidecar.rename(moved)
        sidecar.symlink_to(moved, target_is_directory=True)
        self.assert_in_place_blocked('注入目录须为实际目录')
        sidecar.unlink()
        moved.rename(sidecar)
        git_dir = self.checkout / '.git'
        git_dir.rename(self.root / 'project-git')
        git_dir.symlink_to(self.root / 'project-git', target_is_directory=True)
        self.assert_in_place_blocked('无符号链接')
        git_dir.unlink()
        (self.root / 'project-git').rename(git_dir)
        # 让平台绑定和当前目录都指向 Git 子目录，仍须由 Git 自身确认根。
        nested = self.checkout / '.codex'
        self.config = nested / '.multica/project/resources.json'
        self.config.parent.mkdir(parents=True)
        ref['local_path'] = str(nested)
        self.native[f"agent tasks {self.ids['agent']}"][0]['work_dir'] = str(nested)
        self.native[f"project resource list {self.ids['project']}"][0]['resource_ref']['local_path'] = str(nested)
        self.bind_in_place()
        self.assert_in_place_blocked('须为实际 Git checkout 根', cwd=nested, launch=nested, checkout=nested)
        self.assertFalse((nested / '.agents').exists())
        self.assertFalse(self.target.parent.exists())

    def test_in_place_requires_pinned_git_and_preserves_same_name_installation(self):
        self.configure_in_place()
        for key, message in [('kit_commit', 'Kit commit'), ('mode_tree', 'Git tree')]:
            with self.subTest(key=key):
                self.bind_in_place(pin={**self.pin, key: '0' * 40, 'in_place': self.local_pin})
                self.assert_in_place_blocked(message)
        self.bind_in_place()
        self.git(self.kit, 'remote', 'set-url', 'origin', 'https://github.com/other/kit.git')
        self.assert_in_place_blocked('未授权')
        self.git(self.kit, 'remote', 'set-url', 'origin', bootstrap.KIT_URL)
        self.native_env['GIT_NO_REPLACE_OBJECTS'] = '1'
        self.native_env['GIT_INDEX_FILE'] = str(self.root / 'alternate-index')
        self.assert_in_place_blocked('Git 仓库或索引重定向')
        self.native_env.pop('GIT_INDEX_FILE')
        self.git(self.checkout, 'remote', 'set-url', 'origin', 'https://github.com/other/project.git')
        self.assert_in_place_blocked('Git origin')
        self.git(self.checkout, 'remote', 'set-url', 'origin', self.url)
        self.local_pin['head'] = '0' * 40
        self.bind_in_place()
        self.assert_in_place_blocked('Git HEAD 失配')
        self.assertFalse(self.target.parent.exists())
        self.local_pin['head'] = self.head
        self.bind_in_place()
        self.target.mkdir(parents=True)
        personal_skill = self.target / 'SKILL.md'
        personal_skill.write_text('用户安装\n')
        self.assert_in_place_blocked('同名入口归属')
        self.assertEqual(personal_skill.read_text(), '用户安装\n')
