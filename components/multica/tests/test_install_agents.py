"""从独立命令入口验证同步行为，使用临时 HOME 和模拟的 Multica CLI。"""
import json
import os
from pathlib import Path
import pty
import shutil
import subprocess
import tempfile
import unittest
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
if args[0] == '--profile':
    assert args[1] == state.get('profile', 'poolab')
    args = args[2:]
server = state.get('server_url', 'https://api.multica.ai')
if args == ['config', 'show']:
    print(f'server_url: {server}')
    sys.exit(0)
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
        result = subprocess.run([str(self.entry), *([action] if action else []),
                                 *scope, '--profile', profile, *args], env=self.env, cwd=self.root,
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
        self.command(None, '--setup', automatic=True)
        self.command(None, '--setup', automatic=True)
        self.assertEqual(self.state()['writes'], [])
        command = self.root / '.local/bin/multica-agents'
        self.assertEqual(command.resolve(), (self.component / 'install-agents').resolve())
        outside = self.root / 'outside'
        outside.mkdir()
        env = {**self.env, 'PATH': str(command.parent) + os.pathsep + self.env['PATH']}
        for reference in ('我的工作区', 'test-space'):
            result = subprocess.run(['multica-agents', '--workspace', reference, '--runtime', 'Poolab'],
                                    cwd=outside, env=env, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('我的工作区', result.stdout)
        self.assertEqual(self.state()['writes'], ['create'])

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
        alternate = self.root / 'alternate-cli'
        shutil.copy2(self.root / 'multica', alternate)
        initial = self.state()
        self.command('install')
        public_agent = next(iter(self.state()['agents']))
        receipts = self.root / '.local/state/multica/agent-install'
        public_receipt = receipts / self.workspace / (self.runtime + '.json')
        self.assertEqual(json.loads(public_receipt.read_text()), {'codex-builder': public_agent})

        alternate_server = 'https://ant.example.test'
        alternate_state = self.root / 'alternate.json'
        initial.update(server_url=alternate_server, profile='ant', cli_name=alternate.name)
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
        self.env = public_env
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
