"""项目定位、读入边界与显式启用；不访问个人 Multica。"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import uuid
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/project.py'
spec = importlib.util.spec_from_file_location('project_context', SCRIPT)
project = importlib.util.module_from_spec(spec)
spec.loader.exec_module(project)
RECEIVER, COORDINATOR, RULE, SOURCE, UPSTREAM = (str(uuid.UUID(int=n)) for n in range(1, 6))


class Project(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.repo = self.base / 'repo'
        self.repo.mkdir()
        self.release = self.base / 'release'
        self.release.mkdir()
        self.config = {'schema': 1, 'profile': 'isolated', 'server_url': 'http://localhost:8080',
                       'app_url': 'http://localhost:3000', 'workspace_id': 'workspace',
                       'projects': {'demo': {'id': 'project', 'root': str(self.repo), 'release': str(self.release)}}}
        self.config_file = self.base / 'machine.json'
        self.config_file.write_text(json.dumps(self.config))
        clean = {k: v for k, v in os.environ.items() if not k.startswith('MULTICA_')}
        clean.update(MULTICA_MACHINE_CONFIG=str(self.config_file), MULTICA_ENTRY_BACKUPS=str(self.base / 'backups'))
        # 确定性测试拦截 subprocess，不要求宿主安装 Multica。
        clean['MULTICA_CLI_PATH'] = str(self.base / 'fixture-multica')
        patcher = patch.dict(os.environ, clean, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.calls = []

    def native(self, config, *args):
        self.calls.append(args)
        if args == ('workspace', 'get'):
            return {'id': 'workspace', 'slug': 'my-space'}
        if args == ('project', 'get', 'project'):
            return {'id': 'project', 'workspace_id': 'workspace', 'title': '演示项目'}
        raise AssertionError(args)

    def ctx(self, directory=None):
        with patch.object(project, 'cli', side_effect=self.native):
            return project.context(self.config, directory or self.repo)

    def handoff(self, *, active=(), history=(), rules=(), expect_pr=None, expect_issue=None,
                receiver=None, **changes):
        scope = {'workspace_id': 'workspace', 'project_id': 'project'}
        item = dict(scope, id='issue', identifier='DEMO-7', status='blocked',
                    blocked_count=1, assignee_type='agent', assignee_id=RECEIVER,
                    blocked_by=[{'id': 'upstream', 'via': 'manual', 'closed': False}])
        item.update(changes)

        def records(rows):
            return [dict({'id': RULE, 'issue_id': 'issue', 'workspace_id': 'workspace'}, **r) for r in rows]

        responses = {('issue', 'get', 'DEMO-7'): item,
                     ('issue', 'runs', 'issue', '--active'): records(active),
                     ('issue', 'wakeup', 'list', 'issue'): records(rules)}
        if not active:
            responses[('issue', 'runs', 'issue')] = records(history)

        def query(config, *args):
            self.calls.append(args)
            return responses[args]

        with patch.object(project, 'cli', side_effect=query):
            return project.handoff(self.config, scope, 'DEMO-7', expect_issue=expect_issue,
                                   expect_pr=expect_pr, receiver=receiver)

    def test_diagnostic_scope_and_evidence(self):
        from argparse import Namespace
        args = Namespace(issue='DEMO-7', thread=None, limit=1, full_description=False)
        ctx = dict(workspace_id='workspace', project_id='project')
        card = dict(ctx, id='issue', identifier=args.issue, status='blocked', status_category='blocked',
                    blocked_count=0, blocked_by=[])
        run = dict(workspace_id='workspace', issue_id='issue', id='run', status='failed')

        def query(config, *args):
            self.calls.append(args)
            return {('issue', 'runs', 'issue', '--active'): [],
                    ('issue', 'runs', 'issue'): [run],
                    ('issue', 'wakeup', 'list', 'issue'): [],
                    ('issue', 'comment', 'list', 'issue', '--roots-only', '--summary'): [dict(id='1'), dict(id='2')],
                    ('project', 'get', 'project'): dict(id='project', workspace_id='workspace',
                                                        title='demo', workflow_id='wf'),
                    ('workflow', 'get', 'wf'): dict(id='wf', workspace_id='workspace', name='General')}[args]

        with patch.object(project, 'cli', side_effect=query):
            result = project.diagnose(args, self.config, ctx, card)
            self.assertEqual(result['assessment'], '最近运行失败')
            self.assertEqual(result['last_terminal']['id'], 'run')
            self.assertEqual(result['comments_omitted'], 1)
            self.assertEqual(result['workflow']['name'], 'General')
            with self.assertRaises(project.ContextError):
                project.diagnose(args, self.config, ctx, dict(card, workspace_id='another'))

    def test_health_pages_and_incomplete_reads(self):
        card = dict(id='one', workspace_id='workspace', project_id='project', status_category='done')
        page = dict(issues=[card], total=2, has_more=True)
        last = dict(issues=[dict(card, id='two', status_category='blocked')], total=2, has_more=False)

        def query(*args):
            if args == ('project', 'list'):
                return [dict(id='project', workspace_id='workspace', title='Demo')]
            self.assertEqual(args[:2], ('issue', 'list'))
            return page if args[-1] == 0 else last

        with patch.object(project, 'native_workspace', return_value=({'id': 'workspace'}, query)), \
                patch.object(project, 'handoff', side_effect=project.ContextError('unavailable')) as get:
            report = project.health(None, None)
            self.assertEqual(report['scanned'], 2)
            self.assertFalse(report['complete'])
            self.assertEqual(get.call_count, 1)
            last['issues'] = [card]
            self.assertIn('error', project.health(None, None)['projects'][0])

    def test_health_background_profile_rejected(self):
        with patch.dict(os.environ, MULTICA_TASK_ID='task', MULTICA_WORKSPACE_ID='workspace'):
            with self.assertRaises(project.ContextError):
                project.health('personal', 'workspace')

    def test_assessment_does_not_treat_absence_as_failure(self):
        self.assertEqual(project.assessment(self.handoff()), '等待依赖')
        self.assertEqual(project.assessment(self.handoff(active=[{'status': 'running'}])), '运行中')
        self.assertEqual(project.assessment(self.handoff(blocked_count=2)), '依赖未知')
        self.assertEqual(project.assessment(self.handoff(status_category='done')), '已结束')

    def test_native_wait_and_missing_receiver(self):
        result = self.handoff()
        self.assertEqual(result['waiting_for'][0]['id'], 'upstream')
        self.assertIn('系统解阻', result['checks'][0])
        self.assertEqual(result['wakeups'], [])
        for kind in (None, 'member'):
            self.assertIn('缺少原生接手席', self.handoff(assignee_type=kind)['checks'][0])
        self.assertIn('系统解阻', self.handoff(assignee_type='squad')['checks'][0])

    def test_backlog_only_keeps_enabled_rules_and_never_starts(self):
        rule = {'enabled': True, 'agent_id': COORDINATOR, 'instruction': 'private',
                'condition': {'type': 'other_issue', 'issue_id': UPSTREAM, 'state': 'done'}}
        result = self.handoff(status='backlog', rules=[{'enabled': False}, rule])
        self.assertIn('仅登记', result['checks'][0])
        self.assertEqual(len(result['wakeups']), 1)
        self.assertEqual(result['wakeups'][0]['condition']['issue_id'], UPSTREAM)
        self.assertNotIn('private', json.dumps(result))

    def test_pr_condition_retains_only_event_and_scope(self):
        for event in ('checks', 'checks_finished', 'merged', 'conflicts'):
            with self.subTest(event=event):
                rule = dict(enabled=True, kind='event', agent_id=RECEIVER, mode='once', fire_count=0,
                            source_task_id=SOURCE, expires_at='2099-01-01T00:00:00Z',
                            on_timeout='wake', instruction='private', payload={'private': True},
                            condition=dict(type='pull_request', event=event, payload='private'))
                result = self.handoff(rules=[rule])
                entry, = result['wakeups']
                self.assertEqual(entry['condition'], dict(type='pull_request', event=event,
                                                          issue_id=None, state=None))
                self.assertEqual(entry['source_task_id'], SOURCE)
                self.assertEqual(entry['on_timeout'], 'wake')
                self.assertNotIn('private', json.dumps(result))
                self.assertEqual(entry['validity'], 'invalid')
                rule['condition'] = dict(type='pull_request', event=event)
                for wanted in ('checks', 'merged', 'conflicts'):
                    result = self.handoff(rules=[rule], status='delivery', expect_pr=wanted,
                                          blocked_by=[], blocked_count=0)
                    same = event == wanted or (event == 'checks_finished' and wanted == 'checks')
                    self.assertEqual(result['wait_route'], 'condition' if same else 'mismatch')
                result = self.handoff(rules=[rule], status='in_progress', expect_issue=(UPSTREAM, 'done'),
                                      blocked_by=[], blocked_count=0)
                self.assertEqual(result['wait_route'], 'mismatch')

    def test_incomplete_or_inactive_conditions_cannot_match(self):
        target = str(uuid.UUID(int=6))
        pr = dict(type='pull_request', event='merged')
        issue = dict(type='other_issue', issue_id=target, state='done')
        rule = dict(enabled=True, kind='event', agent_id=RECEIVER, mode='once', fire_count=0,
                    expires_at='2099-01-01T00:00:00+08:00', on_timeout='end', condition=pr)
        self.assertEqual(self.handoff(rules=[rule], expect_pr='merged')['wait_route'], 'condition')
        for change in (
                dict(condition=None), dict(condition=['private']), dict(condition={'type': 'private'}),
                dict(condition={'type': 'pull_request'}), dict(condition=dict(pr, event='private')),
                dict(condition=dict(pr, event={'private': True})), dict(condition=dict(pr, issue_id=target)),
                dict(condition=dict(issue, state=None)), dict(condition=dict(issue, state='private')),
                dict(condition=dict(issue, issue_id={'private': True})), dict(condition=dict(issue, issue_id=None)),
                dict(condition=dict(issue, event='merged')), dict(condition=dict(pr, pr_id='private')),
                dict(event_types=['task.completed', 'private', {'private': True}]),
                dict(filter_task_id=SOURCE), dict(mode=None), dict(agent_id='private'), dict(id='private'),
                dict(interval_seconds=30), dict(cron_expression='private'), dict(after_seconds=60),
                dict(at='2099-01-01T00:00:00Z'), dict(max_fires=1), dict(max_fires=2),
                dict(fire_count=None), dict(fire_count=False), dict(fire_count=-1), dict(fire_count='0'),
                dict(mode='continuous'), dict(mode='continuous', max_fires=True),
                dict(mode='continuous', max_fires=0), dict(mode='continuous', max_fires=1001),
                dict(enabled=False), dict(enabled='true'), dict(kind='at'), dict(agent_id=None),
                dict(last_error='private'), dict(paused_reason='private'), dict(timed_out_at='private'),
                dict(expires_at=None), dict(expires_at='2020-01-01T00:00:00Z'),
                dict(expires_at='2099-01-01T00:00:00'), dict(expires_at='2099-01-01T00:00:00+01:99'),
                dict(expires_at='private'), dict(fire_count=1), dict(mode='continuous', max_fires=2, fire_count=2)):
            with self.subTest(change=change):
                for expected in (dict(expect_pr='merged'), dict(expect_issue=(target, 'done'))):
                    result = self.handoff(rules=[dict(rule, **change)], blocked_by=[], blocked_count=0,
                                          **expected)
                    self.assertEqual(result['wait_route'], 'mismatch')
                    self.assertNotIn('private', json.dumps(result))
                    for entry in result['wakeups']:
                        self.assertNotEqual(entry['validity'], 'current')
        expired = self.handoff(rules=[dict(rule, expires_at='2020-01-01T00:00:00Z')])
        self.assertEqual(expired['wakeups'][0]['validity'], 'expired')

    def test_wakeup_issue_target_must_be_a_complete_uuid(self):
        rule = dict(enabled=True, kind='event', mode='once', agent_id=RECEIVER, fire_count=0,
                    on_timeout='end', expires_at='2099-01-01T00:00:00Z', next_fire_at='2098-01-01T00:00:00Z')
        for value in (UPSTREAM, 'private', str(uuid.UUID(int=0)), UPSTREAM.replace('-', ''),
                      '{' + UPSTREAM + '}', 1, ['private']):
            with self.subTest(target=value):
                condition = dict(type='other_issue', issue_id=value, state='done')
                result = self.handoff(rules=[dict(rule, condition=condition)], expect_issue=(UPSTREAM, 'done'))
                entry, = result['wakeups']
                self.assertEqual(entry['condition']['issue_id'], UPSTREAM if value == UPSTREAM else None)
                self.assertEqual(entry['validity'], 'current' if value == UPSTREAM else 'invalid')
                self.assertEqual(result['wait_route'], 'condition' if value == UPSTREAM else 'mismatch')
                self.assertNotIn('private', json.dumps(result))

    def test_wait_window_and_receiver_are_checked_separately(self):
        rule = dict(kind='event', enabled=True, agent_id=COORDINATOR, mode='continuous',
                    fire_count=1, max_fires=2, expires_at='2099-01-01T00:00:00Z', on_timeout='wake',
                    condition=dict(type='pull_request', event='conflicts'))

        def check(**options):
            return self.handoff(rules=[rule], expect_pr='conflicts', **options)['wait_route']

        self.assertEqual(check(), 'mismatch')
        self.assertEqual(check(receiver=COORDINATOR), 'condition')
        self.assertEqual(check(receiver=COORDINATOR, status_category='closed'), 'unknown')
        self.assertEqual(check(receiver=COORDINATOR, blocked_by=[dict(id='other', closed=False)]), 'unknown')

    def test_stage_closed_and_restricted_waits(self):
        closed = {'id': 'other', 'closed': True, 'status': 'cancelled'}
        stage = {'id': 'earlier', 'via': 'stage', 'closed': False}
        self.assertEqual(self.handoff(blocked_by=[closed, stage])['waiting_for'][0]['via'], 'stage')
        result = self.handoff(blocked_by=[closed], blocked_count=0)
        self.assertIn('外部等待', result['checks'][0])
        self.assertFalse(self.handoff(blocked_by=[closed])['relations_complete'])
        self.assertFalse(self.handoff(blocked_by=[{'id': 'unknown'}])['relations_complete'])

    def test_in_flight_includes_directory_wait_and_avoids_history(self):
        for state in ('queued', 'running', 'waiting_local_directory'):
            result = self.handoff(active=[{'status': state}])
            self.assertIsNone(result['last_run'])
            self.assertIn('不重复派发', result['checks'][0])
        self.assertNotIn(('issue', 'runs', 'issue'), self.calls)

    def test_failure_after_last_attempt_is_not_a_retry(self):
        failed = {'status': 'failed', 'attempt': 2, 'max_attempts': 2, 'result': 'private'}
        result = self.handoff(history=[failed])
        self.assertIn('重试耗尽', result['checks'][-1])
        self.assertNotIn('private', json.dumps(result))
        self.assertIn('核对平台重试', self.handoff(history=[dict(failed, attempt=1)])['checks'][-1])

    def test_reject_foreign_handoff(self):
        for change in ({'project_id': 'elsewhere'}, {'identifier': 'DEMO-8'},
                       {'history': [{'issue_id': 'other'}]}, {'rules': [{'workspace_id': 'other'}]}):
            with self.assertRaises(project.ContextError):
                self.handoff(**change)

    def test_subdirectory_and_release_resolve_without_enabling(self):
        child = self.repo / 'child'
        child.mkdir()
        ctx = self.ctx(child)
        self.assertEqual(ctx['project_url'], 'http://localhost:3000/my-space/projects/project')
        self.assertEqual(ctx['directory'], str(child))
        self.assertEqual(ctx['entry_file'], str(self.repo / 'AGENTS.md'))
        self.assertFalse(ctx['enabled'])
        release = self.ctx(self.release)
        self.assertEqual(release['directory_role'], 'release')
        self.assertEqual(release['entry_file'], str(self.release / 'AGENTS.md'))

    def test_unknown_directory_and_explicit_wrong_project_fail_before_network(self):
        for directory, key in [(self.base, None), (self.repo, 'unknown')]:
            with patch.object(project, 'cli') as cli, self.assertRaises(project.ContextError):
                project.context(self.config, directory, key)
            cli.assert_not_called()

    def test_same_path_ambiguity_requires_real_explicit_selection(self):
        self.config['projects']['other'] = dict(self.config['projects']['demo'])
        with self.assertRaises(project.ContextError):
            project.locate(self.config, self.repo)
        self.assertEqual(project.locate(self.config, self.repo, 'demo')['project_key'], 'demo')

    def test_project_key_conflict_and_duplicates_fail(self):
        for text in ['Multica 项目键：`other`\n', 'Multica 项目键：`demo`\nMultica 项目键：`demo`\n']:
            (self.repo / 'AGENTS.md').write_text(text)
            with self.assertRaises(project.ContextError):
                project.locate(self.config, self.repo)

    def test_symlink_directory_resolves_to_actual_root(self):
        link = self.base / 'linked'
        link.symlink_to(self.repo, target_is_directory=True)
        self.assertEqual(self.ctx(link)['directory'], str(self.repo))

    def test_worktree_is_same_project_but_not_original_directory(self):
        def git(*args):
            subprocess.run(['git', '-C', str(self.repo), *args], check=True, capture_output=True)
        git('init', '-q')
        git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-qm', 'fixture')
        worktree = self.base / 'worktree'
        git('worktree', 'add', '--detach', str(worktree))
        child = worktree / 'child'
        child.mkdir()
        ctx = self.ctx(child)
        self.assertEqual(ctx['directory_role'], 'root-worktree')
        self.assertEqual(ctx['directory'], str(child))
        self.assertEqual(ctx['entry_file'], str(worktree / 'AGENTS.md'))
        nested = self.repo / 'nested'
        nested.mkdir()
        subprocess.run(['git', '-C', str(nested), 'init', '-q'], check=True)
        with self.assertRaises(project.ContextError):
            project.locate(self.config, nested)

    def test_bound_subdirectory_does_not_modify_outer_repository_entry(self):
        subprocess.run(['git', '-C', str(self.base), 'init', '-q'], check=True)
        self.assertEqual(self.ctx()['entry_file'], str(self.repo / 'AGENTS.md'))

    def test_cli_default_workspace_must_match_without_silent_switch(self):
        with patch.object(project, 'cli', return_value={'id': 'wrong', 'slug': 'wrong'}) as cli:
            with self.assertRaisesRegex(project.ContextError, '当前工作区'):
                project.context(self.config, self.repo)
            self.assertEqual(cli.call_args.args[1:], ('workspace', 'get'))
            cli.assert_called_once()

    def test_project_identity_mismatch_is_not_accepted(self):
        with patch.object(project, 'cli', side_effect=[{'id': 'workspace', 'slug': 'x'},
                                                     {'id': 'project', 'workspace_id': 'other'}]):
            with self.assertRaises(project.ContextError):
                project.context(self.config, self.repo)

    def test_machine_mapping_cannot_override_cli_endpoint(self):
        with patch.dict(os.environ, {'MULTICA_TOKEN': 'opaque'}), patch.object(project, 'run_json') as call:
            project.cli(project.machine(), 'project', 'list')
            self.assertEqual(call.call_args.args[0], [os.environ['MULTICA_CLI_PATH'], '--profile', 'isolated'])
        env = dict(MULTICA_TASK_ID='run', MULTICA_AGENT_ID='agent',
                   MULTICA_WORKSPACE_ID='workspace', MULTICA_SERVER_URL='http://wrong')
        with patch.dict(os.environ, env), self.assertRaises(project.ContextError):
            project.machine()

    def test_connection_url_cannot_embed_credentials(self):
        self.config['app_url'] = 'https://name:private@example.invalid'
        self.config_file.write_text(json.dumps(self.config))
        with self.assertRaises(project.ContextError) as error:
            project.machine()
        self.assertNotIn('private', str(error.exception))

    def test_native_wrapper_preserves_task_identity_and_redacts_error(self):
        result = subprocess.CompletedProcess([], 1, '', 'secret-token-should-not-print')
        with patch.object(project.subprocess, 'run', return_value=result) as run:
            with self.assertRaises(project.ContextError) as error:
                project.cli(self.config, 'workspace', 'get')
            self.assertNotIn('secret-token', str(error.exception))
            self.assertIn('--profile', run.call_args.args[0])
            self.assertIn('isolated', run.call_args.args[0])
            self.assertNotIn('multica-task', run.call_args.args[0][0])
        env = dict(MULTICA_TASK_ID='run', MULTICA_AGENT_ID='agent',
                   MULTICA_WORKSPACE_ID='workspace', MULTICA_SERVER_URL='http://localhost:8080')
        with patch.dict(os.environ, env, MULTICA_CLI_PATH='fixture-multica'), patch.object(project.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '{}', '')) as run:
            project.cli(self.config, 'workspace', 'get')
            self.assertNotIn('--profile', run.call_args.args[0])
            self.assertIsNone(run.call_args.kwargs.get('env'))  # 完整继承任务环境。

    def test_native_catalog_pins_workspace_and_rejects_foreign_result(self):
        workspace_id = str(uuid.uuid4())
        selected = {'id': workspace_id, 'name': '目标工作区', 'settings': {'irrelevant': 'data'}}
        item = {'id': 'project', 'title': '目标项目', 'workspace_id': workspace_id,
                'description': '此字段不进入清单', 'status': 'in_progress'}
        with patch.dict(os.environ, {'MULTICA_CLI_PATH': 'fixture-multica'}), patch.object(
                project, 'run_json', side_effect=[selected, [item], [{**item, 'workspace_id': 'other'}]]) as call:
            workspace, query = project.native_workspace('isolated', None)
            result = project.catalog(workspace, query, 'in_progress')
            self.assertEqual(result['projects'][0]['title'], '目标项目')
            self.assertNotIn('description', result['projects'][0])
            self.assertNotIn('settings', result['workspace'])
            self.assertEqual(call.call_args.args, (
                ['fixture-multica', '--profile', 'isolated', '--workspace-id', workspace_id],
                ('project', 'list', '--status', 'in_progress')))
            with self.assertRaises(project.ContextError):
                project.catalog(workspace, query)

    def test_bound_config_cannot_send_task_credentials_to_another_server(self):
        env = dict(MULTICA_TASK_ID='run', MULTICA_AGENT_ID='agent',
                   MULTICA_WORKSPACE_ID='workspace', MULTICA_SERVER_URL='http://localhost:8080')
        with patch.dict(os.environ, env), patch.object(project.subprocess, 'run') as run:
            with self.assertRaisesRegex(project.ContextError, '不能切换'):
                project.cli({**self.config, 'server_url':'https://other.invalid'}, 'workspace', 'get')
            run.assert_not_called()

    def test_native_scope_never_falls_back_after_workspace_mismatch_or_in_task(self):
        with patch.dict(os.environ, {'MULTICA_CLI_PATH': 'fixture-multica'}), patch.object(
                project, 'run_json', return_value={'id': 'another-workspace'}) as run:
            with self.assertRaises(project.ContextError):
                project.native_workspace('isolated', 'target-workspace')
            run.assert_called_once()
        with patch.dict(os.environ, {'MULTICA_TASK_ID': 'run'}), patch.object(project, 'run_json') as run:
            with self.assertRaises(project.ContextError):
                project.native_workspace('personal', None)
            run.assert_not_called()

    def test_overview_distinguishes_project_totals_from_filtered_page(self):
        ctx = self.ctx()
        item = {'id': 'project', 'workspace_id': 'workspace', 'description': 'x' * 2000,
                'issue_count': 100, 'done_count': 30}
        issue = {'id': 'issue', 'identifier': 'DEMO-1', 'status': 'todo',
                 'project_id': 'project', 'workspace_id': 'workspace'}
        resource = {'id': 'resource', 'project_id': 'project', 'workspace_id': 'workspace'}

        def query(*args):
            if args[:2] == ('issue', 'list'):
                self.assertEqual(args[2:4], ('--project', 'project'))
                self.assertEqual(args[-2:], ('--status', 'todo'))
                return {'issues': [issue], 'has_more': True, 'total': 40}
            self.assertEqual(args, ('project', 'resource', 'list', 'project'))
            return [resource]

        out = project.overview(ctx, item, query, 1, 3, 'todo', True, False)
        self.assertEqual(out['project']['issue_count'], 100)
        self.assertEqual(out['project']['done_count'], 30)
        self.assertTrue(out['project']['description_truncated'])
        self.assertEqual(out['issue_page']['next_offset'], 4)
        self.assertEqual(out['issue_page']['total'], 40)
        self.assertEqual(out['issue_page']['issues'][0]['url'], 'http://localhost:3000/my-space/issues/issue')
        self.assertEqual(out['resources'][0]['id'], 'resource')

        for wrong in ({**item, 'id': 'other-project'}, {**item, 'workspace_id': 'other'}):
            with patch.object(project, 'issue_page') as read, self.assertRaises(project.ContextError):
                project.overview(ctx, wrong, query, 1, 3, 'todo', True, False)
            read.assert_not_called()
        resource['project_id'] = 'other-project'
        with self.assertRaises(project.ContextError):
            project.overview(ctx, item, query, 1, 3, 'todo', True, False)

    def test_enable_preview_backup_idempotency_and_release_separation(self):
        path = self.repo / 'AGENTS.md'
        original = b'# Existing rules\nKeep everything.\n'
        path.write_bytes(original)
        ctx = self.ctx()
        self.assertFalse(project.enable(ctx)['applied'])
        self.assertEqual(path.read_bytes(), original)
        applied = project.enable(ctx, True)
        self.assertEqual(Path(applied['backup']).read_bytes(), original)
        self.assertTrue(path.read_bytes().startswith(original))
        ctx = self.ctx()
        self.assertTrue(ctx['enabled'])
        self.assertFalse(project.enable(ctx, True)['changed'])
        self.assertEqual(path.read_text().count(project.BEGIN), 1)
        self.assertFalse(self.ctx(self.release)['enabled'])

    def test_upgrade_only_generated_entry(self):
        path = self.repo / 'AGENTS.md'
        new = project.enable(self.ctx())['append']
        self.assertIn('$feipi-multica-operations', new)
        old = new.replace('$feipi-multica-operations', 'feipi-multica-manage-tasks Skill')
        original = '前文\n' + old + '后文\n'
        path.write_text(original)
        self.assertEqual(project.enable(self.ctx())['replace'], new)
        self.assertEqual(path.read_text(), original)
        applied = project.enable(self.ctx(), True)
        self.assertEqual(Path(applied['backup']).read_text(), original)
        self.assertEqual(path.read_text(), '前文\n' + new + '后文\n')
        self.assertFalse(project.enable(self.ctx(), True)['changed'])
        custom = old.replace('本项目', '仅本仓库')
        path.write_text(custom)
        self.assertFalse(project.enable(self.ctx(), True)['changed'])
        self.assertEqual(path.read_text(), custom)

    def test_enable_does_not_overwrite_broken_or_symlink_rules(self):
        path = self.repo / 'AGENTS.md'
        path.write_text(project.BEGIN + '\nnot finished')
        with self.assertRaises(project.ContextError):
            project.enable(self.ctx(), True)
        path.unlink()
        target = self.base / 'rules.md'
        target.write_text('original')
        path.symlink_to(target)
        with self.assertRaises(project.ContextError):
            project.enable(self.ctx(), True)
        self.assertEqual(target.read_text(), 'original')

    def test_enable_refuses_background_task(self):
        ctx = self.ctx()
        with patch.dict(os.environ, {'MULTICA_TASK_ID': 'run'}), self.assertRaises(project.ContextError):
            project.enable(ctx, True)
        self.assertFalse((self.repo / 'AGENTS.md').exists())

    def issue(self, **values):
        return dict(id='issue', project_id='project', workspace_id='workspace', identifier='TASK-1',
                    title='修复进度查询', status='backlog', **values)

    def test_find_is_project_scoped_and_marks_incomplete_empty_matches(self):
        ctx = self.ctx()
        with patch.object(project, 'cli', return_value={'issues': [self.issue()], 'has_more': True}) as cli:
            result = project.find(self.config, ctx, 'unmatched', 1, 0)
        self.assertEqual(result['issues'], [])
        self.assertTrue(result['has_more'])
        self.assertEqual(result['next_offset'], 1)
        self.assertIn('--fields', cli.call_args.args)
        self.assertEqual(cli.call_args.args[cli.call_args.args.index('--project') + 1], 'project')

    def test_read_refuses_issue_from_other_project_before_reading_comments(self):
        ctx = self.ctx()
        issue = self.issue()
        issue['project_id'] = 'other'
        with patch.object(project, 'cli', return_value=issue) as cli:
            with self.assertRaises(project.ContextError):
                project.read(self.config, ctx, 'TASK-1')
            cli.assert_called_once()

    def test_read_bounds_body_comments_and_uses_only_active_runs(self):
        ctx = self.ctx()
        comments = [{'id': str(n), 'content': 'x' * 2000, 'reply_count': 3,
                     'created_at': '2026-11-%02d' % n} for n in range(1, 9)]
        with patch.object(project, 'cli', side_effect=[self.issue(description='d' * 3000),
                                                     [{'id': 'run', 'status': 'running', 'error_message': 'private'}], comments]) as cli:
            result = project.read(self.config, ctx, 'TASK-1', with_runs=True)
        self.assertEqual(len(result['description']), 1600)
        self.assertTrue(result['description_truncated'])
        self.assertEqual(len(result['comments']), 8)
        self.assertTrue(result['comments_may_be_incomplete'])
        self.assertEqual(result['comments'][0]['id'], '8')
        self.assertEqual(cli.call_args_list[1].args[1:], ('issue', 'runs', 'issue', '--active'))
        self.assertEqual(cli.call_args_list[2].args[-2:], ('--roots-only', '--summary'))
        self.assertNotIn('error_message', result['active_runs'][0])

    def test_source_keeps_thread_activity_separate_from_post(self):
        note = dict(id='note', issue_id='issue', parent_id=None, author_id='owner', author_type='member',
                    content='原文' * 1000, revision=3, created_at='now', source_task_id='latest')
        root = dict(note, content='原', content_truncated=True, last_activity_at='later', reply_count=1)

        def query(config, *args):
            if args[:2] == ('issue', 'get'):
                return self.issue()
            return [root] if '--roots-only' in args else [note]

        with patch.object(project, 'cli', side_effect=query):
            get = lambda: project.read(self.config, self.ctx(), 'TASK-1', source='note')
            data = get()
            self.assertEqual(data['source']['content'], note['content'])
            self.assertNotIn('last_activity_at', data['source'])
            self.assertEqual(data['comments'][0]['last_activity_at'], 'later')
            self.assertTrue(data['comments_may_be_incomplete'])
            self.assertEqual(data['missing_activity_fields'], [])
            with patch.dict(root, reply_count=0, last_activity_at=None):
                self.assertEqual(get()['missing_activity_fields'], ['last_activity_at'])
            for obj, changes in [(root, dict(revision=4)), (note, dict(issue_id='other')),
                                 (note, dict(content_truncated=True)), (note, dict(author_id='other')),
                                 (note, dict(workspace_id='other')), (root, dict(workspace_id='other')),
                                 (note, dict(source_task_id='past')), (root, dict(content_truncated=False)),
                                 (root, dict(id='wrong')), (note, dict(deleted_at='now'))]:
                with self.subTest(changes=changes), patch.dict(obj, changes), self.assertRaises(project.ContextError):
                    get()

    def test_read_expands_selected_thread_with_bounded_native_tail(self):
        ctx = self.ctx()
        with patch.object(project, 'cli', side_effect=[self.issue(description='d' * 3000), []]) as cli:
            result = project.read(self.config, ctx, 'TASK-1', 'thread', 3, True)
        self.assertEqual(len(result['description']), 3000)
        self.assertFalse(result['description_truncated'])
        self.assertEqual(cli.call_args.args[-4:], ('--thread', 'thread', '--tail', '3'))
        self.assertTrue(result['comments_may_be_incomplete'])

    def test_explicit_project_needs_only_native_cli_and_full_task_identity_is_accepted(self):
        with patch.object(project, 'native_workspace', return_value=(
                {'id': 'workspace'}, lambda *args: {'id': 'project', 'workspace_id': 'workspace'})):
            config, ctx = project.explicit_project('isolated', 'workspace', 'project')
        self.assertTrue(config['_explicit'])
        self.assertEqual(ctx['source'], 'explicit-platform-project')
        env = dict(MULTICA_TASK_ID='run', MULTICA_AGENT_ID='agent',
                   MULTICA_WORKSPACE_ID='workspace', MULTICA_SERVER_URL='http://localhost:8080')
        with patch.dict(os.environ, env, MULTICA_CLI_PATH='fixture-multica'), patch.object(
                project, 'run_json', return_value={'id': 'workspace'}) as call:
            workspace, query = project.native_workspace(None, 'workspace')
            query('project', 'get', 'project')
            call.assert_called_once()
            self.assertNotIn('--profile', call.call_args.args[0])
            self.assertEqual(workspace['id'], 'workspace')


if __name__ == '__main__':
    unittest.main()
