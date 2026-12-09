"""从独立命令入口验证同步行为，使用临时 HOME 和模拟的 Multica CLI。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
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
*args, output, output_format = sys.argv[1:]
assert (output, output_format) == ('--output', 'json')
if args[0] == '--profile':
    assert args[1] == 'poolab'
    args = args[2:]
workspace = state['workspace']
if args[0] == '--workspace-id':
    assert args[1] == workspace
    args = args[2:]
else:
    assert args == ['workspace', 'get']
command = tuple(args[:2])
agents = state['agents']
if command == ('workspace', 'get') and args[2:] in ([], [workspace]):
    result = {'id': workspace}
elif command == ('daemon', 'status'):
    result = state['daemon']
elif command == ('runtime', 'list'):
    result = state['runtimes']
elif command == ('agent', 'list') and args[2] == '--include-archived':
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
        self.workspace, self.runtime, self.skill, daemon_id = (str(uuid4()) for _ in range(4))
        self.state_file = self.root / 'platform.json'
        self.save_state({'workspace': self.workspace,
            'daemon': {'status': 'running', 'profile': 'poolab', 'daemon_id': daemon_id,
                       'workspaces': [{'id': self.workspace, 'runtimes': [self.runtime]}]},
            'runtimes': [{'id': self.runtime, 'provider': 'codex', 'status': 'online',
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

    def command(self, action, *args, expected=0, automatic=False):
        scope = [] if automatic else ['--workspace-id', self.workspace, '--runtime-id', self.runtime]
        result = subprocess.run([sys.executable, str(self.component / 'install-agents'), action,
                                 *scope, '--profile', 'poolab', *args], env=self.env, cwd=self.root,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    def change_declaration(self, **values):
        path = self.component / 'config/agents.json'
        data = json.loads(path.read_text())
        data['agents'][0].update(values)
        path.write_text(json.dumps(data))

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
        self.assertIn(self.runtime, self.command('plan', automatic=True).stdout)
        self.assertEqual(self.state()['writes'], [])
        self.command('install', automatic=True)
        self.assertEqual(next(iter(self.state()['agents'].values()))['runtime_id'], self.runtime)

    def test_automatic_target_rejects_ambiguity_until_explicit(self):
        state = self.state()
        other = {**state['runtimes'][0], 'id': str(uuid4())}
        state['runtimes'].append(other)
        state['daemon']['workspaces'][0]['runtimes'].append(other['id'])
        self.save_state(state)
        self.assertIn('2 个匹配', self.command('install', automatic=True, expected=1).stderr)
        self.assertEqual(self.state()['writes'], [])
        self.command('install')
        self.assertEqual(next(iter(self.state()['agents'].values()))['runtime_id'], self.runtime)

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
        self.command('install', *binding)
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
