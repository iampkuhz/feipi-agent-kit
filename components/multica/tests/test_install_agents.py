"""验证 Multica Agent 同步和托管检出准备。"""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import pty
import shutil
import subprocess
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
