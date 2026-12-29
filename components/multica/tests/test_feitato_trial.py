from copy import deepcopy
import json
import sys
import unittest

import test_commands as cli

COMPONENT = cli.ROOT / 'components/multica'
sys.path.insert(0, str(COMPONENT / 'runtime'))
from lib.config import agent_configs


class DirectTrial(unittest.TestCase):
    def setUp(self):
        self.cli = cli.MulticaCase()
        self.addCleanup(self.cli.doCleanups)
        self.cli.setUp()
        state = self.cli.state()
        state['runtime_rows'] = [dict(id=cli.RUNTIME, name='Codex', workspace_id=cli.WORKSPACE,
                                      provider='codex', status='online', runtime_mode='local',
                                      metadata={'capabilities': ['local-worktree-v1']})]
        state['workflows']['default'] = dict(name='Default', workspace_id=cli.WORKSPACE, is_default=True, steps=[
            dict(status_key=key, handler={'type': 'none'}) for key in ('todo', 'in_progress', 'done', 'blocked')])
        state['workflows']['engineering'] = {'name': 'Engineering', 'steps': [{'handler': {'type': 'agent'}}]}
        self.cli.save(state)
        self.initial = state

    def run_apply(self, answers='\ny\n', status=0):
        return self.cli.apply('apply', stdin='none\nnone\nnone\n8\n' + answers, status=status)

    def test_direct_install_uses_runtime_profile_receipts(self):
        self.cli.add_profile('team')
        self.initial.update(
            daemon_workspaces={'desktop': [dict(id=cli.WORKSPACE, runtimes=[])],
                               'team': [dict(id=cli.WORKSPACE, runtimes=[cli.RUNTIME])]},
            expected_profile='team', skill_import_profiles=['desktop', 'team'], runtime_list_profiles=['desktop', 'team'],
            workspace_read_profiles=['desktop', 'team'])
        self.cli.save(self.initial)
        self.cli.apply('apply', stdin='all\nnone\nnone\n8\n\ny\n')
        profiles = self.cli.directory / '.multica/profiles'
        receipt = f'kit-skill-releases-{cli.WORKSPACE}.json'
        self.assertTrue((profiles / 'team' / receipt).is_file())
        normal = profiles / 'desktop' / receipt
        state = json.loads(normal.read_text())
        name = 'feipi-video-read-url'
        self.assertNotIn(name, json.loads((profiles / 'team' / receipt).read_text())['skills'])
        package = state['skills'].pop(name)
        state['pending'][name] = dict(id=package['id'], target=package['manifest'])
        normal.write_text(json.dumps(state))
        before = self.cli.state()['writes']
        self.cli.env.update(MULTICA_FIXTURE_TTY='1', TERM='xterm-256color')
        self.cli.env.pop('NO_COLOR', None)
        self.cli.save(dict(self.cli.state(), failed_workflow_profiles=['desktop']))
        result = self.cli.apply('apply', stdin='all\nnone\nnone\nnone\ny\n')
        self.assertIn('\033[35m查回', result.stdout)
        self.assertIn('已补回执，未重发', result.stdout)
        self.assertFalse(json.loads(normal.read_text())['pending'])
        self.assertEqual(self.cli.state()['writes'], before)

        target = profiles / 'team' / receipt
        primary, other = [json.loads(file.read_text()) for file in (normal, target)]
        shared = sorted(primary['skills'].keys() & other['skills'].keys())[0]
        for file, journal in ((normal, primary), (target, other)):
            package = journal['skills'].pop(shared)
            journal['pending'][shared] = dict(id=package['id'], target=package['manifest'])
            file.write_text(json.dumps(journal))
        result = self.cli.apply('apply', stdin='all\nnone\nnone\nnone\ny\n')
        self.assertIn('已补回执，未重发', result.stdout)
        self.assertFalse(json.loads(normal.read_text())['pending'])
        self.assertEqual(json.loads(target.read_text()), other)
        normal.write_text(json.dumps(primary))
        self.cli.save(dict(self.cli.state(), failed_workflow_profiles=[]))
        result = self.cli.apply('apply', stdin='all\nnone\nnone\n8\n\ny\n')
        self.assertEqual(result.stdout.count('已补回执，未重发'), 2)
        for file in (normal, target):
            self.assertEqual(json.loads(file.read_text())['pending'], {})
        self.assertEqual(self.cli.state()['writes'], before)

    def test_shared_package_selected_once_with_direct_agent(self):
        output = self.cli.apply('apply', stdin='all\nnone\nnone\n8\n\ny\n').stdout
        self.assertEqual(output.count('确认发布'), 1)
        state = self.cli.state()
        imports = [name for action, name in state['writes'] if action == 'import']
        self.assertCountEqual(imports, state['skills'])
        self.assertEqual(len(state['agents']), 1)
        self.assertEqual(len(next(iter(state['agents'].values()))['skills']), 50)

    def test_only_install_missing_then_repair_and_reuse(self):
        self.run_apply('\nn\n')
        self.assertEqual(self.cli.state()['writes'], [])
        self.run_apply()
        state = self.cli.state()
        role = agent_configs('codex', directory='optional')['feitato']
        self.assertNotIn('feitato', agent_configs('codex'))
        self.assertEqual(len(role['workspace_skills']), 50)
        self.assertIn('feipi-writing-compose-text', role['workspace_skills'])
        self.assertNotIn('feipi-writing-refine-text', role['workspace_skills'])
        self.assertCountEqual(state['skills'], role['workspace_skills'])
        self.assertEqual(state['workflows'], self.initial['workflows'])
        self.assertEqual(state['squads'], {})
        agent, = state['agents'].values()
        self.assertEqual((agent['name'], agent['runtime_id'], agent['permission_mode']),
                         ('Feitato', cli.RUNTIME, 'private'))
        self.assertEqual((agent['model'], agent['thinking_level'], agent['service_tier'],
                          agent['max_concurrent_tasks']), ('gpt-6.2-sol', 'medium', 'default', 3))
        self.assertEqual(agent['custom_args'], ['-c', 'agents.enabled=true', '-c', 'features.multi_agent=true',
                                               '-c', 'features.multi_agent_v2.enabled=true',
                                               '-c', 'features.respect_system_proxy=true'])
        self.assertIn('$feitato-mode', agent['instructions'])
        self.assertCountEqual([s['name'] for s in agent['skills']], role['workspace_skills'])
        self.assertEqual([w[0] for w in state['writes']], ['import'] * 50 + ['create', 'add-skills'])
        removed = agent['skills'].pop()['name']
        del state['skills'][removed]
        agent['skills'].pop()
        state.update(writes=[], lost_skill_reply=True)
        self.cli.save(state)
        self.run_apply(status=1)
        self.assertEqual(self.cli.state()['writes'], [['import', removed], ['add-skills', agent['id']]])
        self.assertIn('无需写入', self.run_apply('\n').stdout)
        self.assertEqual(len(self.cli.state()['writes']), 2)

    def test_reuse_only_matching_legacy_files_and_leave_other_runtime_alone(self):
        self.run_apply()
        state = self.cli.state()
        agent, = state['agents'].values()
        agent['runtime_id'] = cli.SECOND_RUNTIME
        original = deepcopy(agent)
        state['writes'] = []
        package = state['skills']['feitato-review-instructions']
        package['files'] = [f for f in package['files'] if f['path'] not in
                            ('agents/openai.yaml', 'LICENSE-KIT.txt', 'THIRD-PARTY-NOTICES')]
        self.cli.save(state)
        self.assertIn('保留仅含执行文件', self.run_apply().stdout)
        after = self.cli.state()
        self.assertEqual(after['agents'][agent['id']], original)
        self.assertEqual([w[0] for w in after['writes']], ['create', 'add-skills'])
        self.assertEqual(after['skills'], state['skills'])
        self.assertIn('无需写入', self.run_apply('\n').stdout)
        duplicate = deepcopy(state)
        duplicate['skills']['duplicate'] = dict(package, id='duplicate')
        self.cli.save(duplicate)
        self.assertIn('精确匹配', self.run_apply(status=1).stderr)
        self.assertEqual(self.cli.state()['writes'], [])
        package['content'] += '\n外部改动'
        self.cli.save(state)
        self.assertIn('保留原包', self.run_apply(status=1).stderr)
        self.assertEqual(self.cli.state()['writes'], [])

    def test_conflicts_stop_before_writes(self):
        self.assertIn('常规角色保留', self.run_apply('  KIT Feitato analyst  \ny\n', status=1).stderr)
        self.assertEqual(self.cli.state()['writes'], [])
        for path, value, label in [
            (('runtime_rows', 0, 'status'), 'offline', '在线'),
            (('runtime_rows', 0, 'metadata', 'capabilities'), [], '隔离工作树'),
            (('workflows', 'default', 'steps', 0, 'handler', 'type'), 'agent', '自动接力')
        ]:
            with self.subTest(label=label):
                state = deepcopy(self.initial)
                obj = state
                for key in path[:-1]:
                    obj = obj[key]
                obj[path[-1]] = value
                self.cli.save(state)
                self.assertIn(label, self.run_apply(status=1).stderr)
                self.assertEqual(self.cli.state()['writes'], [])
        self.cli.save(self.initial)
        self.run_apply('Feitato Trial\ny\n')
        state = self.cli.state()
        state['writes'] = []
        for key, value in [('runtime_id', cli.SECOND_RUNTIME), ('permission_mode', 'public_to'),
                           ('has_custom_env', True), ('archived_at', '2026-01-01')]:
            bad = deepcopy(state)
            next(iter(bad['agents'].values()))[key] = value
            self.cli.save(bad)
            self.assertIn('同名 Agent', self.run_apply('Feitato Trial\ny\n', status=1).stderr)
            self.assertEqual(self.cli.state()['writes'], [])
        next(iter(state['agents'].values()))['skills'][0]['enabled'] = False
        self.cli.save(state)
        self.assertIn('停用', self.run_apply('Feitato Trial\ny\n', status=1).stderr)
        self.assertEqual(self.cli.state()['writes'], [])
