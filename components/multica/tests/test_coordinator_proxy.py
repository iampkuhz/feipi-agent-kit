"""从 workbench 的Agent 清单核对独立 Coordinator，原生 CLI 只连合成工作区。"""
from copy import deepcopy
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import test_commands as cli

sys.path.insert(0, str(cli.ROOT / 'components/multica/runtime'))
from lib import coordinator
from lib.cli import CommandError
from lib.config import config_snapshot


class CoordinatorProxy(unittest.TestCase):
    def setUp(self):
        self.cli = cli.MulticaCase()
        self.addCleanup(self.cli.doCleanups)
        self.cli.setUp()
        state = self.cli.state()
        target = dict(id=cli.AGENT, name='Coordinator', workspace_id=cli.WORKSPACE, status='idle', updated_at='初始',
                      runtime_mode='local', runtime_id=cli.RUNTIME, visibility='private', permission_mode='private',
                      custom_args=[], instructions='保留的平台指令', model='原模型', skills=[dict(id='s', enabled=True)])
        state.update(forbid_project_list=True, daemon_id='device', runtime_rows=[dict(id=cli.RUNTIME, workspace_id=cli.WORKSPACE,
                     provider='codex', runtime_mode='local', status='online', daemon_id='device')])
        state['agents'] = {cli.AGENT: target, 'other': dict(target, id='other', name='Kit Feitato Coordinator')}
        self.initial = state
        self.cli.save(state)

    def apply(self, answer='y', status=0):
        return self.cli.apply('apply', stdin=f'none\nnone\nnone\n9\n{cli.AGENT}\n{answer}\n', status=status)

    def test_one_change_and_repeat(self):
        output = self.apply().stdout
        self.assertNotIn('选择发布范围', output)
        self.assertEqual(output.count('确认发布'), 1)
        self.assertIn('已回读', output)
        expected = deepcopy(self.initial)
        expected['agents'][cli.AGENT]['custom_args'] = ['-c', 'features.respect_system_proxy=true']
        expected['writes'] = [['update', cli.AGENT]]
        self.assertEqual(self.cli.state(), expected)
        self.assertIn('无需写入', self.apply().stdout)
        self.assertEqual(self.cli.state(), expected)

    def test_all_and_none_leave_optional_agents_unselected(self):
        for selection in ('none', 'all'):
            result = self.cli.apply('apply', stdin=f'none\nnone\nnone\n{selection}\nn\n')
            self.assertNotIn('输入通用 Coordinator', result.stdout)
            self.assertNotIn('直派 Agent 名称', result.stdout)
            self.assertEqual(self.cli.state(), self.initial)

    def test_write_through_runtime_profile(self):
        self.cli.add_profile('team')
        self.initial.update(
            daemon_workspaces={'desktop': [dict(id=cli.WORKSPACE, runtimes=[cli.SECOND_RUNTIME])],
                               'team': [dict(id=cli.WORKSPACE, runtimes=[cli.RUNTIME])]},
            expected_runtime_profiles={cli.RUNTIME: 'team'},
            hidden_agent_profiles=['desktop'],
            runtime_list_profiles=['desktop', 'team'], workspace_read_profiles=['desktop', 'team'])
        self.cli.save(self.initial)
        output = self.apply().stdout
        self.assertIn('CLI profile team', output)
        self.assertIn('已回读', output)
        self.assertEqual(self.cli.state()['writes'], [['update', cli.AGENT]])

    def test_equivalent_profile_when_first_lookup_fails(self):
        self.cli.add_profile('team')
        connected = [dict(id=cli.WORKSPACE, runtimes=[cli.RUNTIME])]
        self.initial.update(daemon_workspaces={'desktop': connected, 'team': connected},
                            expected_runtime_profiles={cli.RUNTIME: 'team'}, failed_runtime_profiles=['desktop'],
                            failed_workflow_profiles=['desktop'])
        self.initial['agents'][cli.AGENT]['status'] = 'working'
        self.cli.save(self.initial)
        self.assertIn('CLI profile team', self.apply().stdout)
        self.assertEqual(self.cli.state()['writes'], [['update', cli.AGENT]])

    def test_runtime_moves_to_another_profile_after_preview(self):
        client = Mock(workspace=cli.WORKSPACE, config_path=self.cli.path, server='https://multica.invalid')
        desktop = Mock(profile='desktop', daemon_id='device', runtime_ids={cli.SECOND_RUNTIME})
        team = Mock(profile='team', daemon_id='device', runtime_ids={cli.RUNTIME})
        client.connections = [desktop, team]
        agent = self.initial['agents'][cli.AGENT]
        runtimes = self.initial['runtime_rows']
        daemon = dict(status='running', server_url=client.server, daemon_id='device')
        online = dict(daemon, workspaces=[dict(id=cli.WORKSPACE, runtimes=[cli.RUNTIME])])
        removed = dict(daemon, workspaces=[dict(id=cli.WORKSPACE, runtimes=[])])
        client.side_effect = [[], [agent], agent, runtimes, online, runtimes, removed]
        with patch('builtins.input', side_effect=[cli.AGENT]), self.assertRaisesRegex(CommandError, '执行机异常'):
            coordinator.prepare_proxy(client, config_snapshot()).update()

    def test_interrupt_at_workbench_entry(self):
        self.cli.save(dict(self.initial, interrupt_agent_update=True))
        result = subprocess.run([str(cli.ROOT / 'workbench'), 'multica', 'apply'],
                                cwd=self.cli.directory, env=self.cli.env, input=f'none\nnone\nnone\n9\n{cli.AGENT}\ny\n',
                                start_new_session=True, capture_output=True, text=True, timeout=40)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('不重发', result.stdout)
        self.assertIn('已回读', result.stdout)
        self.assertEqual(self.cli.state()['writes'], [['update', cli.AGENT]])

    def test_cancel_and_wrong_target(self):
        self.assertIn('已取消', self.apply('').stdout)
        self.assertEqual(self.cli.state(), self.initial)
        for change in (dict(name='Kit Feitato Coordinator'), dict(workspace_id=cli.SECOND_WORKSPACE),
                       dict(description='[workbench agent key: feitato-coordinator version: 9]'),
                       dict(visibility='workspace'), dict(permission_mode='public_to'), dict(status='disabled'),
                       dict(archived_at='曾归档'), dict(runtime_bound=False),
                       dict(custom_args=['-c', 'features.respect_system_proxy=false'])):
            with self.subTest(change=change):
                state = deepcopy(self.initial)
                state['agents'][cli.AGENT].update(change)
                self.cli.save(state)
                self.apply(status=1)
                self.assertEqual(self.cli.state(), state)

    def test_mixed_publication_rechecks_target_before_any_import(self):
        self.cli.save(dict(self.initial, change_proxy_on_recheck=True))
        result = self.cli.apply('apply', stdin=f'1\nnone\nnone\n9\n{cli.AGENT}\ny\n', status=1)
        self.assertIn('确认期间 Coordinator 已变化', result.stderr)
        self.assertEqual(self.cli.state()['writes'], [])

    def test_wrong_runtime(self):
        for change in (dict(daemon_id='other'), dict(status='offline'), dict(provider='other')):
            with self.subTest(change=change):
                state = deepcopy(self.initial)
                state['runtime_rows'][0].update(change)
                self.cli.save(state)
                self.apply(status=1)
                self.assertEqual(self.cli.state(), state)

    def test_changed_during_confirmation_or_after_write(self):
        before = self.initial['agents'][cli.AGENT]
        saved = dict(before, custom_args=['-c', 'features.respect_system_proxy=true'], updated_at='更新')
        changed = dict(before, instructions='并发变更')
        for responses, error, calls in (
            ([before, changed], '确认期间', 0),
            ([before, before, None, dict(saved, model='意外变化')], '回读', 1),
            ([before, before, CommandError('丢失回执'), saved], '', 1),
            ([before, before, None, dict(saved, status='working')], '', 1),
            ([before, before, KeyboardInterrupt(), saved], '', 1),
            ([before, before, KeyboardInterrupt(), before], '回读', 1),
        ):
            with self.subTest(error=error):
                client = Mock(workspace=cli.WORKSPACE, config_path=self.cli.path, side_effect=responses)
                client.connections = [Mock(profile='desktop')]
                with patch.object(coordinator, 'check_runtime'), patch('builtins.input', side_effect=[cli.AGENT]):
                    if error:
                        with self.assertRaisesRegex(CommandError, error):
                            coordinator.prepare_proxy(client, config_snapshot()).update()
                    else:
                        coordinator.prepare_proxy(client, config_snapshot()).update()
                writes = [call for call in client.call_args_list if call.args[:2] == ('agent', 'update')]
                self.assertEqual(len(writes), calls)
                if writes:
                    self.assertEqual(writes[0].args, ('agent', 'update', cli.AGENT, '--custom-args',
                                                      '["-c", "features.respect_system_proxy=true"]'))
