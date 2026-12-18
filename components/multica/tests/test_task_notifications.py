import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('task_notifications', ROOT / 'notifications/task-notifications.py')
notify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(notify)

CREATED = '2026-11-22T14:00:00Z'
OLD = '2026-11-22T14:23:00.123456789Z'
NEW = '2026-11-22T14:30:00Z'
REVIEW = """### 验收摘要
功能｜查看当前视频词汇
重点｜核对关闭增强后的记录。
#### 已完成
1. 关闭增强后保留词汇。｜合成数据自测通过。
#### 需要你支持
1. 用真实视频验收。｜确认旧提示仍在。
"""
DECISION = """### 待你决策
功能｜查看当前视频词汇
重点｜确认历史记录范围。
#### 当前情况
1. 历史记录范围待确认。｜这个决定会影响列表的留存范围。
#### 需要你支持
1. 选择仅保留当前视频，或保留已看过的视频。
"""
LEGACY_REVIEW = """### 验收摘要
功能｜查看当前视频词汇
变化｜关闭增强后保留词汇。切换视频时清空旧词条。
验证｜合成数据自测通过。
请你｜用真实视频验收。
"""


def markdown(message):
    return message['rich_message']['markdown']


def snapshot(status='in_progress', activity=OLD):
    return {'issues': {'i1': {'identifier': 'TASK-1', 'title': 'Synthetic issue',
                             'status': status, 'last_activity_at': activity, 'created_at': CREATED,
                             'project_id': 'p1'}}}


def comment(content, id='c1', author='agent', created_at=NEW):
    return {'id': id, 'created_at': created_at, 'author_type': author, 'content': content}


class Notifications(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name) / 'state.json'
        self.config = {'web_url': 'https://multica.ai', 'workspace_slug': 'synthetic',
                       'workspace_id': 'w1', 'telegram_chat_id': '123', 'telegram_bot_username': 'testbot'}
        self.queries = patch.object(notify, 'cli', side_effect=self.cli)
        self.cli_mock = self.queries.start()
        self.addCleanup(self.queries.stop)
        self.comments = []
        self.send = Mock(return_value=123)

    def cli(self, config, *args):
        if args[:2] == ('issue', 'timeline'):
            return ([{'created_at': '2026-11-22T14:20:00Z'}, {'created_at': NEW}], '')
        if args[:3] == ('issue', 'comment', 'list'):
            if '--thread' in args and args[args.index('--thread') + 1] == 'member-choice-17':
                return [self.origin], ''
            return (self.comments, '')
        if args[:2] == ('project', 'list'):
            return ([{'id': 'p1', 'title': '词汇管理'}], '')
        if args[:2] == ('issue', 'get'):
            if args[2] == 'dep':
                return self.previous, ''
            if hasattr(self, 'live'):
                return self.live, ''
            return (dict(snapshot('in_review')['issues']['i1'], id='i1', workspace_id='w1'), '')
        raise AssertionError(args)

    def tick(self, current):
        return notify.tick(self.config, self.state, lambda *_: current, self.send)

    def test_initial_baseline_does_not_replay_history(self):
        self.assertEqual(self.tick(snapshot('in_review')), {'initialized': True, 'delivered': 0})
        self.send.assert_not_called()
        self.cli_mock.assert_not_called()
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)

    def test_unchanged_state_does_not_query_comments_or_rewrite(self):
        self.tick(snapshot())
        old = self.state.read_bytes()
        self.tick(snapshot())
        self.send.assert_not_called()
        self.cli_mock.assert_not_called()
        self.assertEqual(self.state.read_bytes(), old)

    def test_ordinary_creation_processing_and_failure_advance_silently(self):
        self.tick({'issues': {}})
        self.comments = [comment('普通进度', created_at=OLD)]
        self.tick(snapshot('backlog'))
        self.tick(snapshot('in_progress', NEW))
        self.tick(snapshot('blocked', NEW))
        self.send.assert_not_called()
        self.assertEqual(json.loads(self.state.read_text())['snapshot'], snapshot('blocked', NEW))

    def test_synthetic_cloud_probe_does_not_send_user_notifications(self):
        self.tick(snapshot())
        current = snapshot('in_review', NEW)
        current['issues']['i1']['title'] = '[KIT-SYNTHETIC:123456789abc] 合成验收'
        self.tick(current)
        self.send.assert_not_called()
        self.assertFalse(json.loads(self.state.read_text()).get('reviews'))

    def test_review_summary_is_preview_only_and_ignores_older_attempt(self):
        self.tick(snapshot())
        self.comments = [comment(REVIEW.replace('保留词汇', '旧交付'), 'old', created_at=CREATED),
                         comment(REVIEW + '\n内部日志与细节', created_at='2026-11-22T14:28:00Z')]
        self.assertEqual(self.tick(snapshot('in_review', NEW)), {'delivered': 0})
        self.send.assert_not_called()
        with patch('builtins.print') as output:
            notify.preview(self.config, 'TASK-1', None, False)
        text = output.call_args.args[0]
        self.assertIn(r'## [词汇管理｜查看当前视频词汇｜Synthetic issue（TASK\-1）]'
                      '(https://multica.ai/synthetic/issues/i1)', text)
        self.assertIn('**验收摘要** · 核对关闭增强后的记录。', text)
        self.assertIn('### 已完成\n\n1. **关闭增强后保留词汇。** 合成数据自测通过。', text)
        self.assertNotIn('待验收', text)
        self.assertNotIn('内部日志', text)
        self.assertNotIn('旧交付', text)

    def test_machine_wait_and_late_template_never_escalate(self):
        self.tick(snapshot())
        current = snapshot('in_review', NEW)
        for when in (100, 220, 500):
            with patch.object(notify.time, 'time', return_value=when):
                self.assertEqual(self.tick(current), {'delivered': 0})
        self.comments = [comment(REVIEW), comment(DECISION)]
        self.tick(snapshot('in_review', '2026-11-22T14:31:00Z'))
        self.tick(snapshot('blocked', '2026-11-22T14:32:00Z'))
        self.cli_mock.assert_not_called()
        self.send.assert_not_called()

    def register(self, *, initial_source=True):
        self.clock = patch.object(notify.time, 'time', return_value=notify.instant(NEW).timestamp())
        self.now = self.clock.start()
        self.addCleanup(self.clock.stop)
        self.source = self.state.with_name('verified.json')
        self.config.update(decision_owner_id='owner', decision_source=str(self.source))
        self.live = dict(snapshot('blocked', NEW)['issues']['i1'], id='i1', workspace_id='w1',
                         revision=6, description_revision=3, blocked_count=0, blocked_by=[],
                         description='请决定候选 v1.2 的保留范围。')
        self.comments = [dict(comment('/note\n\n' + DECISION), author_id='coordinator', revision=2)]
        self.origin = dict(comment('保留范围由我决定', 'member-choice-17', 'member'),
                           author_id='owner', revision=1)
        self.record = dict(workspace_id='w1', project_id='p1', issue_id='i1',
                           source='binding_user_record', source_ref='member-choice-17', source_revision=1,
                           decider_id='owner', chat_id='123', action='owner_choice',
                           request_id='req-17', candidate='v1.2', current_candidate='v1.2',
                           entry='https://multica.ai/synthetic/issues/i1', can_act=True, state='pending',
                           checked_at=NEW, expires_at='2026-11-22T15:00:00Z', last_activity_at=NEW,
                           revision=6, description_revision=3, author_id='coordinator',
                           comment_id='c1', comment_revision=2)
        if initial_source:
            self.save_source()
        else:
            notify.private_write(self.source, {})
        self.tick(snapshot())
        return snapshot('blocked', NEW)

    def save_source(self, **updates):
        notify.private_write(self.source, {'i1': dict(self.record, **updates)})

    def test_source_arrives_late_and_reposted_request_survives_restart_without_duplicates(self):
        current = self.register(initial_source=False)
        self.tick(current)
        self.send.assert_not_called()
        self.save_source()
        self.assertEqual(self.tick(current), {'delivered': 1})
        self.tick(current)
        self.tick({'issues': {}})
        self.comments[0]['id'] = 'c2'
        self.save_source(comment_id='c2')
        self.tick(current)
        self.send.assert_called_once()
        text = markdown(self.send.call_args.args[1])
        self.assertIn('待你决策', text)
        self.assertIn('选择仅保留当前视频', text)
        self.assertIn('https://multica.ai/synthetic/issues/i1', text)
        self.assertNotIn('member-choice-17', text)
        self.live.update(description='新候选 v1.3', revision=7, description_revision=4)
        self.save_source(comment_id='c2', candidate='v1.3', current_candidate='v1.3',
                         revision=7, description_revision=4)
        self.assertEqual(self.tick(current), {'delivered': 1})

    def test_invalid_requests_cannot_promote_an_old_template(self):
        current = self.register()
        for change in (dict(workspace_id='other'), dict(project_id='other'), dict(issue_id='other'),
                       dict(source='agent'), dict(source_ref=''), dict(decider_id='other'),
                       dict(source_ref='c1'), dict(source_revision=2),
                       dict(chat_id='456'), dict(action='machine_check'), dict(can_act=1),
                       dict(state='approved'), dict(state='rejected'), dict(state='withdrawn'),
                       dict(state='expired'), dict(current_candidate='v2'), dict(candidate=''),
                       dict(request_id=''), dict(author_id='other'), dict(comment_id='wrong'),
                       dict(comment_revision=1), dict(revision=7), dict(description_revision=2),
                       dict(checked_at=OLD), dict(checked_at='2026-11-22T14:31:00Z'),
                       dict(expires_at=NEW), dict(expires_at='invalid'), dict(expires_at=None),
                       dict(expires_at='2026-11-22T15:00:00'), dict(entry=''),
                       dict(entry='https://multica.ai/synthetic/issues/i2'),
                       dict(entry='https://example.invalid/fake')):
            with self.subTest(change=change):
                self.save_source(**change)
                self.assertEqual(self.tick(current), {'delivered': 0})
        self.send.assert_not_called()

    def test_visible_history_needs_a_matching_successful_result(self):
        current = self.register()
        ref = dict(id='dep', identifier='TASK-0', status='done', via='manual', closed=True)
        self.live['blocked_by'] = [ref]
        reverse = dict(id='i1', identifier='TASK-1', via='manual', status='blocked', closed=False)
        self.previous = dict(id='dep', identifier='TASK-0', status='done', status_category='done',
                             workspace_id='w1', project_id='p1', revision=4, blocking=[reverse])
        for obj, change in (
                (self.live, dict(blocked_count=1, blocked_by=[])), (self.live, dict(blocked_count=False)),
                (self.live, dict(blocked_by=[ref, ref])), (self.live, dict(blocked_by=[{}])),
                (ref, dict(status='cancelled')), (ref, dict(closed=False)), (ref, dict(closed=None)),
                (self.previous, dict(id='unknown')), (self.previous, dict(status='cancelled')),
                (self.previous, dict(status_category='closed')), (self.previous, dict(workspace_id='other')),
                (self.previous, dict(project_id=None)), (self.previous, dict(blocking=[])),
                (reverse, dict(closed=True)), (reverse, dict(via='other'))):
            with self.subTest(change=change), patch.dict(obj, change):
                self.assertEqual(self.tick(current), {'delivered': 0})
        self.send.assert_not_called()
        self.assertEqual(self.tick(current), {'delivered': 1})
        self.assertEqual(self.tick(current), {'delivered': 0})
        self.send.assert_called_once()

    def test_live_issue_and_comment_must_still_match(self):
        current = self.register()
        for change in (dict(id='other'), dict(workspace_id='other'), dict(project_id='other'),
                       dict(status='done'), dict(status='in_review'), dict(blocked_count=1),
                       dict(last_activity_at=OLD), dict(revision=8), dict(description='新候选 v1.23'),
                       dict(title='[KIT-SYNTHETIC:abcdef012345] 合成验收')):
            with self.subTest(change=change), patch.dict(self.live, change):
                self.assertEqual(self.tick(current), {'delivered': 0})
        for change in (dict(author_type='member'), dict(content=REVIEW), dict(revision=3),
                       dict(content=DECISION.replace('确认历史记录范围。', '密码：模拟内容'))):
            with self.subTest(change=change), patch.dict(self.comments[0], change):
                self.tick(current)
        for change in (dict(author_type='agent'), dict(author_id='other'), dict(resolved_at=NEW)):
            with self.subTest(change=change), patch.dict(self.origin, change):
                self.tick(current)
        self.comments.append(comment('已处理', 'reply', 'member'))
        self.tick(current)
        self.send.assert_not_called()

    def test_interrupted_pagination_keeps_revision_without_advancing_cursor(self):
        stale = self.register()
        newer = dict(self.live, revision=8, status='in_progress')
        for failure in (notify.Unavailable('第二页超时'), (dict(issues=[], has_more=True), '')):
            initial = json.loads(self.state.read_text())['snapshot']
            with patch.object(notify, 'cli', side_effect=[(dict(issues=[newer], has_more=True), ''), failure]):
                with self.assertRaises(notify.Unavailable):
                    notify.tick(self.config, self.state, deliver=self.send)
            state = json.loads(self.state.read_text())
            self.assertEqual(state['snapshot'], initial)
            self.assertEqual(state['revisions']['i1'], 8)
            self.assertEqual(self.tick(stale)['delivered'], 0)

    def test_newer_pending_source_remains_known_when_summary_does_not_match(self):
        stale = self.register()
        self.save_source(revision=8, comment_revision=3)
        self.assertEqual(self.tick(stale)['delivered'], 0)
        self.save_source()
        self.assertEqual(self.tick(stale)['delivered'], 0)
        self.comments[0]['revision'] = 3
        self.live.update(revision=8)
        self.save_source(revision=8, comment_revision=3)
        self.assertEqual(self.tick(stale)['delivered'], 1)
        self.send.assert_called_once()

    def test_dependency_revision_seen_in_source_survives_stale_card_and_stale_source(self):
        stale = self.register()
        self.live.update(blocked_by=[dict(id='dep', identifier='TASK-0', via='manual', closed=True, status='done')])
        self.previous = dict(id='dep', identifier='TASK-0', revision=3, workspace_id='w1', project_id='p1',
                             status='done', status_category='done', blocking=[
                                 dict(id='i1', identifier='TASK-1', via='manual', closed=False, status='blocked')])
        self.save_source(dependency_revisions={'dep': 4})
        self.assertEqual(self.tick(stale)['delivered'], 0)
        self.assertEqual(json.loads(self.state.read_text())['revisions']['dep'], 4)
        self.save_source(dependency_revisions={'dep': 3})
        self.assertEqual(self.tick(stale)['delivered'], 0)
        self.save_source(dependency_revisions={'dep': 4})
        self.previous.update(revision=4)
        self.assertEqual(self.tick(stale)['delivered'], 1)
        self.assertEqual(self.tick(stale)['delivered'], 0)

    def test_source_removed_after_lagging_list_cannot_return(self):
        current = self.register(initial_source=False)
        delayed = snapshot()
        delayed['issues']['i1'].update(revision=6)
        current['issues']['i1'].update(revision=7)
        self.live.update(revision=7)
        self.save_source(revision=7)
        self.tick(delayed)
        notify.private_write(self.source, {})
        self.tick(current)
        self.save_source(revision=7)
        self.tick(current)
        self.tick(current)
        self.send.assert_not_called()
        self.save_source(request_id='new', revision=7)
        self.assertEqual(self.tick(current)['delivered'], 1)
        self.assertEqual(self.tick(current)['delivered'], 0)

    def test_source_seen_at_baseline_then_removed_is_not_late(self):
        current = self.register()
        notify.private_write(self.source, {})
        self.tick(current)
        self.save_source()
        self.tick(current)
        self.send.assert_not_called()

    def test_source_observation_is_independent_of_list_project(self):
        current = self.register(initial_source=False)
        current['issues']['i1'].update(revision=7)
        self.live.update(revision=7)
        for index, project in enumerate(('previous', None, '')):
            with self.subTest(project=project):
                delayed = snapshot('blocked')
                delayed['issues']['i1'].update(project_id=project, revision=6)
                request = 'req-' + str(index)
                self.save_source(request_id=request, revision=7)
                self.tick(delayed)
                notify.private_write(self.source, {})
                self.tick(current)
                self.save_source(request_id=request, revision=7)
                self.tick(current)
                self.send.assert_not_called()
        self.save_source(request_id='valid', revision=7)
        self.assertEqual(self.tick(current)['delivered'], 1)
        self.assertEqual(self.tick(current)['delivered'], 0)

    def test_same_version_withdrawal_and_queue_gap_do_not_revive_action(self):
        stale = self.register()
        self.save_source(state='withdrawn', can_act=False)
        self.tick(stale)
        self.save_source()
        self.assertEqual(self.tick(stale)['delivered'], 0)
        self.save_source(request_id='other', revision=8, state='withdrawn', can_act=False)
        self.tick({'issues': {}})
        self.save_source(request_id='another')
        self.assertEqual(self.tick(stale)['delivered'], 0)
        self.live.update(revision=9)
        self.save_source(request_id='new', revision=9)
        self.assertEqual(self.tick(stale)['delivered'], 1)
        self.assertEqual(self.tick(stale)['delivered'], 0)

    def test_removed_source_or_closed_member_record_fences_replay(self):
        stale = self.register()
        with patch.object(notify, 'decision_records', side_effect=[{'i1': self.record}, {}]):
            self.tick(stale)
        self.assertEqual(self.tick(stale)['delivered'], 0)
        self.save_source(request_id='other')
        with patch.dict(self.origin, resolved_at=NEW):
            self.tick(stale)
        self.assertEqual(self.tick(stale)['delivered'], 0)
        self.origin['revision'] = 2
        self.save_source(request_id='other', source_revision=2)
        self.assertEqual(self.tick(stale)['delivered'], 1)

    def test_removed_request_while_backing_off_cannot_be_replayed(self):
        current = self.register()
        self.send.side_effect = notify.Rejected('明确拒收')
        with self.assertRaises(notify.Rejected):
            self.tick(current)
        self.send.side_effect = None
        notify.private_write(self.source, {})
        self.tick({'issues': {}})
        self.now.return_value += 61
        self.save_source()
        self.assertEqual(self.tick(current)['delivered'], 0)
        self.send.assert_called_once()

    def test_newer_execution_blocks_old_reads_but_not_a_new_request(self):
        current = self.register()
        self.save_source(revision=7)
        self.live.update(status='in_progress', revision=8)
        self.assertEqual(self.tick(current)['delivered'], 0)
        self.assertEqual(json.loads(self.state.read_text())['revisions']['i1'], 8)
        self.live.update(status='blocked', revision=7)
        self.tick({'issues': {}})
        for _ in range(2):
            self.assertEqual(self.tick(current)['delivered'], 0)
        self.send.assert_not_called()
        self.live.update(revision=9)
        self.save_source(revision=9, request_id='req-19')
        self.assertEqual(self.tick(current)['delivered'], 1)
        self.assertEqual(self.tick(current)['delivered'], 0)
        self.send.assert_called_once()

    def test_revision_observed_during_global_backoff_survives_restart(self):
        current = self.register()
        state = json.loads(self.state.read_text())
        notify.private_write(self.state, dict(state, retry_at=self.now.return_value + 60))
        new = snapshot('in_progress', NEW)
        new['issues']['i1']['revision'] = 8
        self.assertTrue(self.tick(new)['backoff'])
        self.now.return_value += 61
        current['issues']['i1']['revision'] = 6
        self.assertEqual(self.tick(current)['delivered'], 0)
        self.send.assert_not_called()

    def test_newer_withdrawal_prevents_stale_source_replay(self):
        current = self.register()
        old = {'i1': self.record}
        withdrawn = {'i1': dict(self.record, revision=8, state='withdrawn', can_act=False)}
        with patch.object(notify, 'decision_records', side_effect=[old, withdrawn]):
            self.assertEqual(self.tick(current)['delivered'], 0)
        self.assertEqual(self.tick(current)['delivered'], 0)
        self.send.assert_not_called()

    def test_cross_project_history_requires_live_ownership_on_consumer(self):
        current = self.register()
        self.live['blocked_by'] = [dict(id='dep', identifier='TASK-0', via='manual', status='done', closed=True)]
        self.previous = dict(id='dep', identifier='TASK-0', status='done', status_category='done',
                             workspace_id='w1', project_id='p2', revision=5, blocking=[
                                 dict(id='i1', identifier='TASK-1', via='manual', status='blocked', closed=False)])
        projects = [dict(id=p, workspace_id='w1', workflow_id='flow', archived_at=None) for p in ('p1', 'p2')]

        def source(config, *args):
            if args == ('project', 'list'):
                return projects, ''
            return self.cli(config, *args)

        self.cli_mock.side_effect = source
        for change in (dict(id='unknown'), dict(workspace_id='w2'), dict(workflow_id='other'), dict(archived_at=OLD)):
            with self.subTest(change=change), patch.dict(projects[1], change):
                self.assertEqual(self.tick(current)['delivered'], 0)
        self.assertEqual(self.tick(current)['delivered'], 1)
        self.send.assert_called_once()

    def test_duplicate_pages_keep_the_latest_observation(self):
        newer = dict(snapshot()['issues']['i1'], id='i1', revision=8)
        stale = dict(newer, revision=7, status='blocked')
        self.cli_mock.side_effect = [({'issues': [newer], 'has_more': True}, ''),
                                     ({'issues': [stale], 'has_more': False}, '')]
        current = notify.snapshot(self.config, {})
        self.assertEqual(current['issues']['i1']['revision'], 8)
        self.assertIn('revision', self.cli_mock.call_args.args[-1].split(','))

    def test_approval_requires_named_reviewer_current_run_and_exact_entry(self):
        current = self.register()
        self.config.update(github_user_id=73)
        sha = 'a' * 40
        run = dict(repository='example/sample', id=77, run_attempt=2, status='waiting', head_sha=sha,
                   user_id=73, reviewer_user_ids=[73], current_user_can_approve=True, environment_id=1)
        link = 'https://github.com/example/sample/actions/runs/77/attempts/2'
        self.record.update(action='github_deployment', source='live_protection_rule', run=run,
                           source_ref='example/sample:77:2:1', candidate=sha, current_candidate=sha, entry=link)
        self.live.update(description='待决定 ' + sha)
        self.save_source()
        for extra in ('__' + 'b' * 40 + '__。', 'b' * 8 + '**' + 'b' * 32 + '**', sha, '`' + sha + '`'):
            with patch.dict(self.live, description=sha + ' 当前 ' + extra):
                self.assertEqual(self.tick(current)['delivered'], 0)
        for change in (dict(status='completed'), dict(head_sha='b' * 40), dict(run_attempt=3),
                       dict(current_user_can_approve=False), dict(reviewer_user_ids=[74]),
                       dict(user_id=74), dict(repository='example/other'), dict(environment_id=2),
                       dict(workflow_id=' '), dict(workflow_id=None), dict(workflow_id=False)):
            with self.subTest(change=change):
                self.save_source(run=dict(run, **change))
                self.tick(current)
        self.send.assert_not_called()
        self.save_source()
        self.tick(current)
        self.tick(current)
        self.send.assert_called_once()
        self.assertIn('[打开本次审批](' + link + ')', markdown(self.send.call_args.args[1]))

    def test_release_occurrences_keep_original_offsets_before_uniqueness_check(self):
        sha = 'ab' * 20
        text = f'v1.2.3\n历史提交 __{sha}__、`{sha}`'
        occurrences, tags = notify.release_refs(dict(description=text))
        self.assertEqual(tags, {'v1.2.3'})
        self.assertEqual([c.start for c in occurrences], [text.index(sha), text.rindex(sha)])
        self.assertEqual([text[c.start:c.end] for c in occurrences], [sha, sha])
        self.assertIsNone(notify.public_candidate(dict(description=text)))

    def test_consumer_rechecks_the_role_of_a_single_release_record(self):
        sha = 'ab' * 20
        record = dict(action='github_deployment', candidate=sha, run=dict(tag='v1.2.3', tag_commit=sha))
        for origin in ({}, dict(presentation='project_workflow')):
            snapshot = dict(record, **origin)
            self.assertTrue(notify.matches_candidate(dict(description=f'v1.2.3 候选提交 {sha}'), snapshot))
            for text in (f'历史版本 v1.2.3 {sha}', f'v1.2.3 历史版本 {sha}', f'{sha}\rv1.2.3\r历史',
                         f'候选提交 {sha}\n历史版本 v1.2.3', f'[甲](/a)对应 v1.2.3 {sha}'):
                with self.subTest(origin=origin, text=text):
                    self.assertFalse(notify.matches_candidate(dict(description=text), snapshot))

    def test_first_screen_must_not_truncate_a_longer_owner_candidate(self):
        current = self.register()
        self.live['description'] = 'v1.23'.rjust(2001)
        self.assertEqual(self.tick(current)['delivered'], 0)
        self.live['description'] = 'v1.2'.rjust(2000) + '。'
        self.assertEqual(self.tick(current)['delivered'], 1)

    def test_project_override_cannot_bypass_or_enable_decisions(self):
        current = self.register()
        self.config['notification_policy'] = {'projects': {'p1': {'events': ['review'],
                                                                  'review_statuses': ['blocked']}}}
        self.tick(current)
        self.send.assert_not_called()
        self.config['notification_policy']['projects'] = {'p2': {'events': []}}
        self.tick(current)
        self.send.assert_called_once()

    def test_source_must_be_private_and_checked_again_before_send(self):
        current = self.register()
        self.source.chmod(0o644)
        with self.assertRaises(notify.Unavailable):
            self.tick(current)
        self.source.chmod(0o600)
        with patch.object(notify, 'decision_records', side_effect=[{'i1': self.record}, {}]):
            self.tick(current)
        self.send.assert_not_called()

    def test_missing_and_empty_sources_go_to_operations_only_on_change(self):
        current = snapshot('blocked', NEW)
        first = self.tick(current)['operations']
        self.assertEqual((first['owner'], first['scope_count'], first['state']), ('运维', 1, 'unverified'))
        self.assertIn('decision_source', first['recovery'])
        self.assertNotIn('operations', self.tick(current))
        self.config['decision_source'] = str(self.state.with_name('source'))
        notify.private_write(self.config['decision_source'], {})
        self.assertIn('接收人', self.tick(current)['operations']['reason'])
        self.config.update(decision_owner_id='owner', github_user_id=73)
        self.assertIn('空快照', self.tick(current)['operations']['reason'])
        self.assertNotIn('operations', self.tick(current))
        self.assertNotIn('operations', self.tick(snapshot('in_review')))
        self.config['notification_policy'] = {'events': ['review']}
        self.assertNotIn('operations', self.tick(current))
        self.send.assert_not_called()
        self.cli_mock.assert_not_called()

    def test_missing_configuration_does_not_certify_withdrawal(self):
        current = self.register()
        source = self.config.pop('decision_source')
        self.assertIn('operations', self.tick(current))
        self.assertIn('i1', json.loads(self.state.read_text())['active_requests'])
        self.config['decision_source'] = source
        self.assertEqual(self.tick(current), {'delivered': 1})
        self.send.assert_called_once()

    def test_only_verified_public_runs_can_supply_their_own_summary(self):
        current = self.register(initial_source=False)
        sha = 'ab' * 20
        run = dict(repository='example/sample', repository_id=2, id=77, run_attempt=2, status='waiting',
                   event='workflow_dispatch', workflow_id=6, path='.github/workflows/release.yml',
                   display_title='正式发行晋升 · v1.0.0', environment='release-public', tag='v1.0.0',
                   conclusion=None, head_sha=sha, user_id=73, reviewer_user_ids=[73],
                   current_user_can_approve=True, environment_id=1)
        source = 'example/sample:77:2:1'
        for key in ('author_id', 'comment_id', 'comment_revision'):
            self.record.pop(key)
        self.record.update(presentation='project_workflow', source='live_protection_rule', request_id=source,
                           source_ref=source, run=run, action='github_deployment', dependency_revisions={},
                           candidate=sha, current_candidate=sha,
                           entry='https://github.com/example/sample/actions/runs/77/attempts/2')
        self.live.update(description='v1.0.0 ' + sha)
        self.save_source()
        self.assertIn('GitHub', self.tick(current)['operations']['reason'])
        self.config['github_user_id'] = 73
        for change in (dict(source='binding_user_record'), dict(comment_id='old'), dict(request_id='fake'),
                       dict(presentation='spoof'), dict(run=dict(run, event='push')),
                       dict(run=dict(run, environment='release-internal')), dict(run=dict(run, repository_id=True)),
                       dict(run=dict(run, pull_request=17)), dict(run=dict(run, workflow_id=0))):
            with self.subTest(change=change):
                self.assertIsNone(notify.eligible(self.config, 'i1', self.live, dict(self.record, **change),
                                                  self.now.return_value))
        for text in (sha, 'v1.0.1 ' + sha, 'https://example.invalid/v1.0.0/' + sha):
            with self.subTest(text=text), patch.dict(self.live, description=text):
                self.assertEqual(self.tick(current)['delivered'], 0)
        self.assertEqual(self.tick(current)['delivered'], 1)
        self.assertEqual(self.tick(current)['delivered'], 0)
        self.send.assert_called_once()

    def test_repeated_client_launches_use_one_durable_receipt(self):
        current = self.register()
        config = self.state.with_name('config.json')
        notify.private_write(config, dict(self.config, enabled=True))

        def source(settings, *args):
            if args[:2] == ('issue', 'list'):
                return {'issues': [dict(current['issues']['i1'], id='i1')]}, ''
            return self.cli(settings, *args)

        self.cli_mock.side_effect = source
        argv = ['notify', '--config', str(config), '--state', str(self.state)]
        with (patch.object(sys, 'argv', argv), patch('builtins.print'),
              patch.object(notify, 'telegram', return_value={'message_id': 7, 'chat': {'id': 123}}) as api):
            notify.main()
            notify.main()
        api.assert_called_once()
        self.assertEqual(api.call_args.args[1], 'sendRichMessage')
        self.assertIn('候选 v1\\.2', markdown(api.call_args.args[2]))
        saved = json.loads(self.state.read_text())
        self.assertEqual(list(saved['receipts'].values()), [{'state': 'sent', 'message_id': 7}])

    def test_invalid_or_private_summary_is_ignored(self):
        for data in ('正文\n' + REVIEW, REVIEW.replace('1. 用真实视频验收。', '2. 用真实视频验收。'),
                     REVIEW.replace('#### 需要你支持\n1. 用真实视频验收。｜确认旧提示仍在。\n', ''),
                     REVIEW.replace('合成数据自测通过。', '密码：合成测试数据'),
                     REVIEW.replace('合成数据自测通过。', 'https://example.invalid/private')):
            with self.subTest(data=data):
                self.assertIsNone(notify.summary(data, 'review'))

    def test_legacy_comment_uses_the_new_layout_with_validation_in_the_completion_item(self):
        data = notify.summary(LEGACY_REVIEW, 'review')
        message, = notify.messages(self.config, snapshot()['issues'], [('i1', 'review', data)], {})
        text = markdown(message)
        self.assertIn('1. **关闭增强后保留词汇。** 切换视频时清空旧词条。 验证 · 合成数据自测通过。', text)
        self.assertIn('1. **用真实视频验收。**', text)
        self.assertNotIn('### 验证情况', text)

    def test_blocker_and_action_are_visible_before_successes(self):
        source = REVIEW.replace('#### 需要你支持',
                                '#### 遇到的问题\n1. 真实设备读回异常。｜验收依赖复核。\n#### 需要你支持')
        source += '#### 验证情况\n1. 合成数据自测通过。｜真实设备仍待验证。\n'
        data = notify.summary(source, 'review')
        message, = notify.messages(self.config, snapshot()['issues'], [('i1', 'review', data)], {})
        text = markdown(message)
        self.assertLess(text.index('### 遇到的问题'), text.index('### 需要你支持'))
        self.assertLess(text.index('### 需要你支持'), text.index('### 已完成'))
        self.assertLess(text.index('### 已完成'), text.index('### 验证情况'))
        self.assertIn('> **合成数据自测通过。** 真实设备仍待验证。', text)

    def test_decision_leads_with_unpublished_change_and_keeps_input_order_intact(self):
        source = DECISION.replace('#### 需要你支持',
                                  '#### 遇到的问题\n1. 线上尚未发布。｜试点未启动。\n#### 需要你支持')
        data = notify.summary(source, 'decision')
        text = notify.notification_entry('模拟项目', 'https://example.org', 'decision', data)
        self.assertLess(text.index('线上尚未发布'), text.index('### 需要你支持'))
        self.assertLess(text.index('### 需要你支持'), text.index('### 当前情况'))
        self.assertEqual(list(data['sections']), ['当前情况', '遇到的问题', '需要你支持'])

    def test_groups_same_feature_within_project_and_escapes_rich_markdown(self):
        issues = {key: dict(snapshot()['issues']['i1'], identifier=key) for key in ('a', 'b', 'c')}
        summaries = [('a', 'review', notify.summary(REVIEW, 'review')),
                     ('c', 'review', notify.summary(REVIEW.replace('查看当前视频词汇', '<术语> & [功能]'), 'review')),
                     ('b', 'decision', notify.summary(DECISION, 'decision'))]
        message, = notify.messages(self.config, issues, summaries, {'p1': 'Project'})
        text = markdown(message)
        self.assertEqual(text.count('## [Project｜查看当前视频词汇｜'), 2)
        self.assertIn(r'Project｜&lt;术语&gt; &amp; \[功能\]｜', text)
        self.assertLess(text.index('（a）]'), text.index('（b）]'))
        self.assertLess(text.index('（b）]'), text.index('（c）]'))
        self.assertEqual(text.count('## [Project｜'), 3)

    def test_long_unicode_batch_splits_on_entries_with_project_and_feature(self):
        data = notify.summary(REVIEW, 'review')
        data['sections']['已完成'] = [('保留旧词条。', '😀<&' * 50)]
        issues = {str(n): dict(snapshot()['issues']['i1'], identifier=f'TASK-{n}') for n in range(50)}
        events = [(key, 'review', data) for key in issues]
        chunks = notify.messages(self.config, issues, events, {'p1': 'Project'})
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertTrue(markdown(chunk).startswith('## [Project｜查看当前视频词汇｜'))
            self.assertLessEqual(len(markdown(chunk).encode('utf-16-le')) // 2, 3400)
        self.assertEqual(sum(markdown(chunk).count('## [Project｜') for chunk in chunks), 50)

    def test_bad_or_oversized_link_fails_before_delivery(self):
        issue = snapshot('in_review')['issues']
        events = [('i1', 'review', None)]
        for url in ('javascript:alert(1)', 'https://secret@example.invalid',
                    'https://example.invalid?token=synthetic-secret', 'https://example.invalid/#secret',
                    'https://example.invalid/' + 'x' * 24000):
            with self.subTest(url=url):
                with self.assertRaises(notify.Unavailable) as exc:
                    notify.messages(dict(self.config, web_url=url), issue, events, {})
                self.assertNotIn('secret', str(exc.exception))
        config = dict(self.config, web_url='https://example.invalid/base', workspace_slug='synthetic/&')
        message, = notify.messages(config, {'id/&': issue['i1']}, [('id/&', 'review', None)], {})
        self.assertIn('https://example.invalid/base/synthetic%2F%26/issues/id%2F%26', markdown(message))

    def test_send_disables_link_preview_and_supports_legacy_batches(self):
        with patch.object(notify, 'telegram', return_value={'message_id': 4, 'chat': {'id': 123}}) as api:
            self.assertEqual(notify.send(self.config, 'old <b>plain</b>'), 4)
        self.assertEqual(api.call_args.args[1], 'sendMessage')
        self.assertEqual(api.call_args.args[2], {'text': 'old <b>plain</b>', 'chat_id': '123',
                                                 'link_preview_options': {'is_disabled': True}})

    def test_send_keeps_rich_and_queued_html_formats(self):
        variants = [('sendRichMessage', {'rich_message': {'markdown': '## 示例'}}),
                    ('sendMessage', {'text': '<b>旧批次</b>', 'parse_mode': 'HTML'})]
        with patch.object(notify, 'telegram', return_value={'message_id': 4, 'chat': {'id': 123}}) as api:
            for method, payload in variants:
                with self.subTest(method=method):
                    notify.send(self.config, payload)
                    _, actual, sent = api.call_args.args
                    self.assertEqual(actual, method)
                    self.assertEqual({k: sent[k] for k in payload}, payload)
                    self.assertEqual('link_preview_options' in sent, method == 'sendMessage')

    def test_send_rejects_unexpected_destination(self):
        with patch.object(notify, 'telegram', return_value={'message_id': 4, 'chat': {'id': 456}}):
            with self.assertRaises(notify.Unavailable):
                notify.send(self.config, 'synthetic')

    def test_preview_checks_bot_and_echoed_link_without_changing_state(self):
        body = self.state.with_suffix('.md')
        body.write_text(REVIEW)
        title = '词汇管理｜查看当前视频词汇｜Synthetic issue（TASK-1）'
        blocks = [
            {'type': 'heading', 'size': 2, 'text': {'type': 'url', 'text': title,
                                                    'url': notify.issue_base(self.config) + 'i1'}},
            {'type': 'heading', 'size': 3, 'text': '已完成'},
            {'type': 'list', 'items': [{'type': '1', 'blocks': [{'type': 'paragraph', 'text':
                {'type': 'bold', 'text': '关闭增强后保留词汇。'}}]}]},
            {'type': 'heading', 'size': 3, 'text': '需要你支持'},
            {'type': 'list', 'items': [{'type': '1', 'blocks': [{'type': 'paragraph', 'text':
                {'type': 'bold', 'text': '用真实视频验收。'}}]}]},
        ]
        with (patch.object(notify, 'telegram', return_value={'username': 'testbot'}),
              patch.object(notify, 'send_message', return_value={'message_id': 7,
                  'rich_message': {'blocks': blocks}}) as send,
              patch('builtins.print') as output):
            notify.preview(self.config, 'TASK-1', body, True)
        self.assertIn('通知预览', markdown(send.call_args.args[1]))
        self.assertTrue(json.loads(output.call_args.args[0])['issue_link_verified'])
        self.assertTrue(json.loads(output.call_args.args[0])['layout_verified'])
        self.assertFalse(self.state.exists())

    def test_preview_of_missing_summary_accepts_no_action_group(self):
        title = '词汇管理｜Synthetic issue（TASK-1）'
        blocks = [{'type': 'heading', 'size': 2, 'text': {'type': 'url', 'text': title,
                   'url': notify.issue_base(self.config) + 'i1'}}]
        with (patch.object(notify, 'telegram', return_value={'username': 'testbot'}),
              patch.object(notify, 'send_message', return_value={'message_id': 8,
                   'rich_message': {'blocks': blocks}}) as send,
              patch('builtins.print') as output):
            notify.preview(self.config, 'TASK-1', None, True)
        self.assertNotIn('请先查看', markdown(send.call_args.args[1]))
        self.assertTrue(json.loads(output.call_args.args[0])['layout_verified'])
        self.assertFalse(self.state.exists())

    def test_explicit_rejection_backs_off_and_revalidates(self):
        current = self.register()
        self.send.side_effect = notify.Rejected('拒收')
        with self.assertRaises(notify.Rejected):
            self.tick(current)
        self.send.side_effect = None
        self.assertTrue(self.tick(current)['backoff'])
        self.now.return_value += 61
        self.save_source(state='withdrawn')
        self.tick(current)
        self.send.assert_called_once()
        self.save_source(request_id='req-18')
        self.assertEqual(self.tick(current), {'delivered': 1})

    def test_unknown_outcome_requires_reconciliation(self):
        current = self.register()
        self.send.side_effect = notify.Unavailable('结果不明')
        with self.assertRaises(notify.Unavailable):
            self.tick(current)
        self.now.return_value += 61
        self.tick(current)
        self.send.assert_called_once()
        receipts = json.loads(self.state.read_text())['receipts']
        self.assertEqual(list(receipts.values()), [{'state': 'unknown'}])

    def two_requests(self):
        current = self.register()
        current['issues']['i2'] = dict(current['issues']['i1'], identifier='TASK-2')
        second = dict(self.record, issue_id='i2', entry='https://multica.ai/synthetic/issues/i2')
        notify.private_write(self.source, {'i1': self.record, 'i2': second})

        def source(settings, *args):
            if args[:3] == ('issue', 'get', 'i2'):
                return dict(self.live, id='i2', identifier='TASK-2'), ''
            return self.cli(settings, *args)

        self.cli_mock.side_effect = source
        return current

    def test_partial_failure_retries_only_the_still_eligible_request(self):
        current = self.two_requests()
        self.send.side_effect = [1, notify.Rejected('拒收'), 2]
        with patch.object(notify.time, 'sleep'), self.assertRaises(notify.Rejected):
            self.tick(current)
        self.now.return_value += 61
        self.assertEqual(self.tick(current), {'delivered': 1})
        self.assertEqual(self.send.call_count, 3)
        self.assertIn('/issues/i2)', markdown(self.send.call_args.args[1]))

    def test_first_rejection_does_not_starve_second_before_expiry(self):
        current = self.two_requests()
        records = notify.decision_records(self.config)
        attempts = []

        def transport(settings, message):
            if '/issues/i1)' in markdown(message):
                attempts.append('A')
                raise notify.Rejected('单条拒收', 60)
            attempts.append('B')
            return 123

        self.send.side_effect = transport
        start = self.now.return_value
        for seconds in (0, 30, 61, 122, 183):
            self.now.return_value = start + seconds
            refreshed = notify.datetime.fromtimestamp(start + seconds, notify.timezone.utc).isoformat()
            for record in records.values():
                record.update(checked_at=refreshed, expires_at='2026-11-22T14:33:00Z')
            notify.private_write(self.source, records)
            with patch.object(notify.time, 'sleep'):
                if seconds in (0, 61, 122):
                    with self.assertRaises(notify.Rejected):
                        self.tick(current)
                else:
                    self.assertEqual(self.tick(current)['delivered'], 0)
            if seconds == 0:
                self.assertEqual(attempts, ['A', 'B'])
                state = json.loads(self.state.read_text())
                self.assertNotIn('retry_at', state)
                self.assertEqual(list(state['retries'].values()), [start + 60])
        self.assertEqual(attempts, ['A', 'B', 'A', 'A'])
        self.assertFalse(json.loads(self.state.read_text())['retries'])

    def test_rate_limit_and_authentication_stop_the_whole_channel(self):
        current = self.two_requests()
        for code in (401, 403, 429):
            with self.subTest(code=code):
                self.send.reset_mock()
                error = notify.telegram_failure(code, {'parameters': {'retry_after': 93}} if code == 429 else {})
                self.send.side_effect = error
                with self.assertRaises(notify.ChannelRejected):
                    self.tick(current)
                self.now.return_value += 92 if code == 429 else 59
                self.assertTrue(self.tick(current)['backoff'])
                self.send.assert_called_once()
                self.now.return_value += 2
                rows = notify.decision_records(self.config)
                for row in rows.values():
                    row['checked_at'] = notify.datetime.fromtimestamp(self.now.return_value,
                                                                     notify.timezone.utc).isoformat()
                notify.private_write(self.source, rows)

    def test_ambiguous_http_response_never_becomes_retryable(self):
        for code in (408, 500, 503, None):
            with self.subTest(code=code):
                error = notify.telegram_failure(code, {'parameters': {'retry_after': 60}})
                self.assertIs(type(error), notify.Unavailable)
        self.assertIsInstance(notify.telegram_failure(400, {'error_code': 400}), notify.Rejected)
        self.assertIsInstance(notify.telegram_failure(400, {'error_code': 429}), notify.ChannelRejected)

    def test_legacy_pending_payloads_are_quarantined(self):
        pending = {'messages': ['first', 'second'], 'next': 1, 'snapshot': snapshot('in_review')}
        self.state.write_text(json.dumps({'snapshot': snapshot(), 'pending': pending,
                                          'reviews': {'i1': {'deadline': 0}}}))
        self.tick(snapshot('in_review', NEW))
        saved = json.loads(self.state.read_text())
        self.assertEqual(saved['legacy_pending'], pending)
        self.assertNotIn('pending', saved)
        self.assertFalse(saved['reviews'])
        self.send.assert_not_called()

    def test_legacy_receipt_blocks_repost_with_new_comment_id(self):
        current = self.register()
        saved = json.loads(self.state.read_text())
        saved['pending'] = {'messages': ['old'], 'decisions': {'i1': ['c1']}, 'next': 0}
        notify.private_write(self.state, saved)
        self.tick(current)
        self.comments[0]['id'] = 'c2'
        self.save_source(comment_id='c2')
        self.tick(current)
        self.send.assert_not_called()

    def test_query_failure_preserves_cursor(self):
        current = self.register()
        before = self.state.read_bytes()
        self.cli_mock.side_effect = notify.Unavailable('offline')
        with self.assertRaises(notify.Unavailable):
            self.tick(current)
        self.assertEqual(before, self.state.read_bytes())
        self.send.assert_not_called()

    def test_collect_paginates_and_discards_non_metadata(self):
        issue = dict(snapshot()['issues']['i1'], id='i1', description='entire private description')
        self.cli_mock.side_effect = [({'issues': [issue], 'has_more': True}, ''),
                                     ({'issues': [], 'has_more': False}, '')]
        self.assertEqual(notify.snapshot(self.config, {}), snapshot())
        self.assertIn('--offset', self.cli_mock.call_args.args)

    def test_cli_uses_explicit_profile_and_hides_errors(self):
        fake = Mock(returncode=1, stdout='private content', stderr='private secret')
        self.queries.stop()
        with patch.object(notify.subprocess, 'run', return_value=fake) as run:
            with self.assertRaisesRegex(notify.Unavailable, 'exit 1') as exc:
                notify.cli(dict(self.config, cli='/synthetic/multica', profile='test'), 'issue', 'list')
        self.assertNotIn('private', str(exc.exception))
        self.assertIn('--workspace-id', run.call_args.args[0])
        self.assertNotIn('MULTICA_TOKEN', run.call_args.kwargs['env'])


if __name__ == '__main__':
    unittest.main()
