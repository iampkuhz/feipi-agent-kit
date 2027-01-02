from copy import deepcopy
import json
import sys
import unittest
from hashlib import sha256
from unittest.mock import patch

import test_commands as cli
from fixtures.native_cli import multica

COMPONENT = cli.ROOT / 'components/multica'
sys.path.insert(0, str(COMPONENT / 'runtime'))
from lib.config import CONFIG, agent_configs
from lib import feitato
from lib.skills import SkillPlan


class DirectTrial(unittest.TestCase):
    def setUp(self):
        self.required = agent_configs('codex', directory='optional')['feitato']['workspace_skills']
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

    def add_qoder(self):
        state = self.cli.state()
        state['runtime_rows'].append(dict(state['runtime_rows'][0], id=cli.SECOND_RUNTIME,
                                          name='Qoder', provider='qoder'))
        state['daemon_workspaces'] = {'desktop': [{'id': cli.WORKSPACE, 'runtimes': [cli.RUNTIME, cli.SECOND_RUNTIME]}]}
        state['expected_runtime_profiles'] = {cli.RUNTIME: 'desktop', cli.SECOND_RUNTIME: 'desktop'}
        self.cli.save(state)

    def test_pair_shares_instruction_and_one_import_with_separate_runtimes(self):
        self.add_qoder()
        selection = 'none\nnone\nnone\n8 10\n\n\n'
        self.cli.apply('apply', stdin=selection + 'y\n')
        state = self.cli.state()
        a, b = sorted(state['agents'].values(), key=lambda item: item['name'])
        self.assertEqual([a['runtime_id'], b['runtime_id']], [cli.RUNTIME, cli.SECOND_RUNTIME])
        self.assertEqual(b['name'], 'Feitato · Qoder')
        for field in ('instructions', 'description', 'max_concurrent_tasks', 'permission_mode', 'skills'):
            self.assertEqual(a[field], b[field])
        for field in ('custom_args', 'service_tier', 'thinking_level'):
            self.assertIn(field, a)
            self.assertNotIn(field, b)
        self.assertNotEqual(a['model'], b['model'])
        for operation in ('consult.py ask', 'consult.py pair', 'references/general.md', '不需要逐次授权',
                          '.qoder/skills/feipi-multica-consult-peer', '$CODEX_HOME/skills/feipi-multica-consult-peer',
                          '保持初始工作目录', '不要搜索用户主目录', '证据范围和模型权限',
                          '限定双方可使用的证据', '用户限定单模型', '禁止工具调用', '禁止外发'):
            self.assertIn(operation, a['instructions'])
        self.assertEqual(b['model'], 'bailian/deepseek-v4.1-flash-1017-tp')
        self.assertEqual(len(a['skills']), len(self.required))
        self.assertEqual(sum(w[0] == 'import' for w in state['writes']), len(self.required))
        self.assertEqual(state['workflows'], self.initial['workflows'])
        self.assertIn('无需写入', self.cli.apply('apply', stdin=selection).stdout)
        self.assertEqual(self.cli.state()['writes'], state['writes'])

    def test_pair_wizard_preview_install_and_repeat_in_chat_only_workspace(self):
        self.add_qoder()
        state = self.cli.state()
        state['paired_owner'] = 'owner'
        for rt in state['runtime_rows']:
            rt.update(daemon_id='machine', owner_id=state['paired_owner'])
        for key, flow in state['workflows'].items():
            flow.update(id=key, workspace_id=cli.WORKSPACE, description='')
        self.cli.save(state)
        model = agent_configs('qoder', directory='optional')['feitato']['model']
        for name, text in [('codex', 'ok'), ('qodercli', f'Example ({model})')]:
            script = self.cli.directory / name
            script.write_text(f"#!/bin/sh\necho '{text}'\n")
            script.chmod(0o700)
        self.cli.apply('plan', '--feitato', stdin='')
        self.cli.apply('apply', '--feitato', stdin='n\n')
        self.assertFalse(self.cli.state()['writes'])
        result = self.cli.apply('apply', '--feitato', stdin='y\n')
        self.assertIn('Chat 可独立使用', result.stdout)
        saved = self.cli.state()
        self.assertEqual(len(saved['agents']), 2)
        self.assertIn('无需写入', self.cli.apply('apply', '--feitato', stdin='').stdout)
        self.assertEqual(self.cli.state()['writes'], saved['writes'])

    def test_pair_prevents_wrong_runtime_and_conflicting_names(self):
        selection = 'none\nnone\nnone\n8 10\n'
        self.assertIn('Qoder', self.cli.apply('apply', stdin=selection, status=1).stderr)
        self.add_qoder()
        result = self.cli.apply('apply', stdin=selection + '\nFeitato\n', status=1)
        self.assertIn('已选用', result.stderr)
        self.assertEqual(self.cli.state()['writes'], [])

    def test_runtime_cannot_override_shared_policy_or_pass_codex_flags_to_qoder(self):
        path = CONFIG / 'optional/feitato/agent.json'
        for change in ({'permission_mode': 'public_to'}, {'instructions': '另一份规则'},
                       {'name': 'Feitato'}, {'model': 'AUTO'}, {'custom_args': ['-c', 'x=y']}):
            data = json.loads(path.read_text())
            data['runtimes']['qoder'].update(change)
            with self.subTest(change=change), patch('lib.config.load_json', return_value=data):
                with self.assertRaisesRegex(feitato.CommandError, '运行时名称和模型'):
                    agent_configs('qoder', directory='optional')

    def test_only_previous_shared_instructions_upgrade_both_providers(self):
        self.add_qoder()
        state = self.cli.state()
        old = '本机已核验的共用指令'
        prior = sha256(old.encode()).hexdigest()
        ids = {'one': 'one-id'}
        calls = []

        def client(*cmd, output=True):
            if cmd[:2] == ('agent', 'update'):
                calls.append(cmd)
            _, data = multica(['--profile', 'desktop', '--workspace-id', cli.WORKSPACE,
                               *cmd, '--output', 'json'], state)
            return deepcopy(data)

        client.workspace = cli.WORKSPACE
        with patch('builtins.input', return_value=''):
            for provider, runtime in [('codex', cli.RUNTIME), ('qoder', cli.SECOND_RUNTIME)]:
                role = agent_configs(provider, directory='optional')['feitato']
                self.assertLessEqual({'2', '3', '4', '5', '6'}, role['previous_instructions'].keys())
                role['previous_instructions']['3'] = prior
                role['workspace_skills'] = ['one']
                agent = dict(role, id=provider, runtime_id=runtime, workspace_id=cli.WORKSPACE,
                             instructions='用户自定义', skills=[dict(name='one', id='one-id', enabled=True)])
                state['agents'][provider] = agent

                def preview():
                    return feitato.direct_target(client, role, runtime, set(), ids, {})

                with self.assertRaisesRegex(ValueError, 'instructions'):
                    preview()
                agent['instructions'] = old
                agent['model'] = 'other'
                with self.assertRaisesRegex(ValueError, 'model'):
                    preview()
                agent['model'] = role['model']
                preview().apply(client, ids)
                self.assertEqual(calls[-1], ('agent', 'update', provider, '--instructions', role['instructions']))
                self.assertEqual(agent['instructions'], role['instructions'])
                self.assertFalse(preview().upgrade)
        self.assertEqual(state['writes'], [['update', 'codex'], ['update', 'qoder']])

    def test_upgrade_requires_valid_earlier_release(self):
        path = CONFIG / 'optional/feitato/agent.json'
        for versions in ({'2': '*'}, {'0': '1' * 64}, {'3': '2' * 64}, ['2']):
            data = json.loads(path.read_text())
            data.update(version=3, previous_instructions=versions)
            with patch('lib.config.load_json', return_value=data), self.assertRaisesRegex(
                    feitato.CommandError, '历史指令'):
                agent_configs('codex', directory='optional')

    def test_only_verified_notice_difference_is_reusable(self):
        receipt = {'id': 'known', 'manifest': 'previous'}
        change = feitato.Change('one', 'one', 1)
        change.action = '同版更新'
        change.package_plan = SkillPlan('server', 'workspace', receipt, 'new', 2)
        before = {'SKILL.md': 'body', 'THIRD-PARTY-NOTICES': 'old'}
        after = {**before, 'THIRD-PARTY-NOTICES': 'new'}
        with patch.object(feitato, 'read_package', return_value=(receipt, before)), \
                patch.object(feitato, 'local_package', return_value=after):
            self.assertTrue(feitato.only_notice_changed(None, change, None))
            before['SKILL.md'] = 'other'
            self.assertFalse(feitato.only_notice_changed(None, change, None))
            before['SKILL.md'] = 'body'
            change.action = '阻断'
            self.assertFalse(feitato.only_notice_changed(None, change, None))

    def test_upgrade_confirms_old_identity_and_changes_only_its_writing_binding(self):
        for legacy in feitato.OLD_WRITING:
            with self.subTest(legacy=legacy):
                self.check_upgrade(legacy)
        self.check_upgrade('feitato-remove-ai-patterns', unversioned=True)

    def check_upgrade(self, legacy, unversioned=False):
        role = agent_configs('codex', directory='optional')['feitato']
        old = '仅用来核对的旧指令'
        state = self.cli.state()
        new = 'feipi-writing-compose-text'
        role['workspace_skills'] = [new, 'unchanged']
        ids = {new: 'new-id', 'unchanged': 'keep-id'}
        state['skills'] = {uid: {'id': uid, 'name': name, 'updated_at': '1'} for name, uid in ids.items()}
        state['skills']['old-id'] = dict(id='old-id', name=legacy, workspace_id=cli.WORKSPACE, updated_at='1',
                                         content='旧包', files=[dict(path='agents/openai.yaml', content='version: 1')])
        receipts = {legacy: dict(id='old-id', updated_at='1', version=1)}
        if unversioned:
            state['skills']['old-id']['files'] = []
            receipts[legacy]['version'] = None
            self.assertFalse(feitato.receipt_matches(receipts[legacy], receipts[legacy]))
            receipts[legacy]['manifest'] = feitato.digest({'SKILL.md': '旧包'})
        agent = dict(role, id=cli.AGENT, runtime_id=cli.RUNTIME, workspace_id=cli.WORKSPACE,
                     description=feitato.OLD_DESCRIPTION, instructions=old,
                     skills=[dict(name=legacy, id='old-id', enabled=True),
                             dict(name='unchanged', id='keep-id', enabled=True)])
        state['agents'][cli.AGENT] = agent

        def client(*cmd, output=True):
            _, data = multica(['--profile', 'desktop', '--workspace-id', cli.WORKSPACE,
                               *cmd, '--output', 'json'], state)
            return deepcopy(data)

        client.workspace = cli.WORKSPACE
        with patch('builtins.input', return_value=''), patch.object(
                feitato, 'OLD_INSTRUCTIONS', sha256(old.encode()).hexdigest()):
            def preview():
                return feitato.direct_target(client, role, cli.RUNTIME, set(), ids, receipts)
            receipts[legacy]['id'] = 'other'
            with self.assertRaisesRegex(ValueError, '旧写作包'):
                preview()
            receipts[legacy]['id'] = 'old-id'
            agent['skills'][0]['id'] = 'other'
            with self.assertRaisesRegex(ValueError, '来源不同'):
                preview()
            agent['skills'][0]['id'] = 'old-id'
            target = preview()
            state['skills']['old-id']['content'] = '外部改动'
            with self.assertRaisesRegex(ValueError, '旧写作包'):
                target.apply(client, ids)
            state['skills']['old-id']['content'] = '旧包'
            agent['instructions'] = '有人在确认前改了指令'
            with self.assertRaisesRegex(ValueError, '同名 Agent'):
                target.apply(client, ids)
            self.assertEqual(state['writes'], [])
            agent['instructions'] = old
            if unversioned:
                check = feitato.published_skills_match
                with patch.object(feitato, 'published_skills_match',
                                  side_effect=lambda a, i: check(a, i) and 'old-id' in i):
                    with self.assertRaisesRegex(ValueError, '保留原指令'):
                        target.apply(client, ids)
                self.assertEqual(agent['instructions'], old)
                self.assertEqual(state['writes'], [['skills', cli.AGENT]])
                target = preview()
                self.assertIsNone(target.obsolete)
            target.apply(client, ids)
            self.assertEqual(state['writes'], [['skills', cli.AGENT], ['update', cli.AGENT]])
            self.assertEqual(agent['instructions'], role['instructions'])
            self.assertEqual({s['id'] for s in agent['skills']}, set(ids.values()))
            self.assertEqual(agent['custom_args'], role['custom_args'])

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
        self.assertEqual(len(next(iter(state['agents'].values()))['skills']), len(self.required))

    def test_only_install_missing_then_repair_and_reuse(self):
        self.run_apply('\nn\n')
        self.assertEqual(self.cli.state()['writes'], [])
        self.run_apply()
        state = self.cli.state()
        role = agent_configs('codex', directory='optional')['feitato']
        self.assertNotIn('feitato', agent_configs('codex'))
        self.assertIn('feipi-multica-consult-peer', role['workspace_skills'])
        self.assertIn('feipi-mermaid-generate-diagram', role['workspace_skills'])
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
        self.assertEqual([w[0] for w in state['writes']], ['import'] * len(self.required) + ['create', 'add-skills'])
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
