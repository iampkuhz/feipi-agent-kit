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
            return (self.comments, '')
        if args[:2] == ('project', 'list'):
            return ([{'id': 'p1', 'title': '词汇管理'}], '')
        if args[:2] == ('issue', 'get'):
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
        self.assertFalse(json.loads(self.state.read_text())['reviews'])

    def test_review_contains_verified_fields_and_ignores_older_attempt(self):
        self.tick(snapshot())
        self.comments = [comment(REVIEW.replace('保留词汇', '旧交付'), 'old', created_at=CREATED),
                         comment(REVIEW + '\n内部日志与细节', created_at='2026-11-22T14:28:00Z')]
        current = snapshot('in_review', NEW)
        self.assertEqual(self.tick(current), {'delivered': 1})
        text = markdown(self.send.call_args.args[1])
        self.assertIn(r'## [词汇管理｜查看当前视频词汇｜Synthetic issue（TASK\-1）]'
                      '(https://multica.ai/synthetic/issues/i1)', text)
        self.assertIn('**待验收** · 核对关闭增强后的记录。', text)
        self.assertIn('### 已完成\n\n1. **关闭增强后保留词汇。** 合成数据自测通过。', text)
        self.assertIn('### 需要你支持\n\n1. **用真实视频验收。** 确认旧提示仍在。', text)
        self.assertNotIn('### 验证情况', text)
        self.assertNotIn('内部日志', text)
        self.assertNotIn('旧交付', text)
        self.tick(current)
        self.send.assert_called_once()

    def test_late_review_comment_can_be_delivered_on_next_check(self):
        self.tick(snapshot())
        current = snapshot('in_review', NEW)
        with patch.object(notify.time, 'time', return_value=100):
            self.tick(current)
        self.send.assert_not_called()
        self.assertIn('i1', json.loads(self.state.read_text())['reviews'])
        self.comments = [comment(REVIEW)]
        with patch.object(notify.time, 'time', return_value=160):
            self.tick(current)
        self.send.assert_called_once()
        self.assertIn('1. **用真实视频验收。**', markdown(self.send.call_args.args[1]))

    def test_missing_review_summary_falls_back_once(self):
        self.tick(snapshot())
        current = snapshot('in_review', NEW)
        with patch.object(notify.time, 'time', return_value=100):
            self.tick(current)
        with patch.object(notify.time, 'time', return_value=220):
            self.tick(current)
        text = markdown(self.send.call_args.args[1])
        self.assertIn('本轮交付摘要缺失', text)
        self.assertNotIn('需要你支持', text)
        self.assertNotIn('请先查看', text)
        self.tick(current)
        self.send.assert_called_once()

    def test_review_left_before_delivery_is_discarded(self):
        self.tick(snapshot())
        self.tick(snapshot('in_review', NEW))
        self.comments = [comment(REVIEW)]
        self.tick(snapshot('in_progress', NEW))
        self.send.assert_not_called()
        self.assertEqual(json.loads(self.state.read_text())['reviews'], {})

    def test_decision_notifies_without_status_transition_and_is_deduplicated(self):
        self.tick(snapshot())
        self.comments = [comment(DECISION, 'human', 'member'),
                         comment('常规处理记录'), comment('/note\n\n' + DECISION, 'approved')]
        self.tick(snapshot(activity=NEW))
        self.tick(snapshot(activity='2026-11-22T14:30:00.5Z'))
        self.send.assert_called_once()
        text = markdown(self.send.call_args.args[1])
        self.assertIn('待你决策', text)
        self.assertIn('### 当前情况', text)
        self.assertIn('选择仅保留当前视频', text)
        self.assertNotIn('常规处理', text)

    def test_project_override_applies_only_to_that_project(self):
        self.config['notification_policy'] = {'projects': {'p1': {'events': ['review'],
                                                                  'review_statuses': ['ready_qa']}}}
        before = snapshot()
        before['issues']['i2'] = dict(before['issues']['i1'], project_id='p2')
        self.tick(before)
        current = snapshot('ready_qa', NEW)
        current['issues']['i2'] = dict(current['issues']['i1'], status='in_review',
                                       identifier='TASK-2', project_id='p2')
        self.comments = [comment(REVIEW), comment(DECISION, 'decision')]
        self.tick(current)
        text = markdown(self.send.call_args.args[1])
        self.assertEqual(text.count('待验收'), 2)
        self.assertEqual(text.count('待你决策'), 1)
        self.assertEqual(text.count(r'（TASK\-1）]'), 1)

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

    def test_failed_delivery_retries_original_payload_and_commits_decision_cursor(self):
        self.tick(snapshot())
        current = snapshot(activity=NEW)
        self.comments = [comment(DECISION)]
        self.send.side_effect = notify.Unavailable('offline')
        with patch.object(notify.time, 'time', return_value=100):
            with self.assertRaises(notify.Unavailable):
                self.tick(current)
        saved = json.loads(self.state.read_text())
        self.assertEqual(saved['snapshot'], snapshot())
        self.assertEqual(saved['pending']['decisions'], {'i1': ['c1']})
        self.assertEqual(saved['pending']['next'], 0)
        self.send.side_effect = None
        collect = Mock(side_effect=AssertionError('retry before query'))
        self.assertEqual(notify.tick(self.config, self.state, collect, self.send), {'delivered': 1})
        collect.assert_not_called()
        self.assertEqual(self.send.call_args_list[0], self.send.call_args_list[1])
        self.assertEqual(json.loads(self.state.read_text())['decisions'], {'i1': ['c1']})

    def test_successful_chunks_are_not_replayed_after_partial_failure(self):
        state = {'snapshot': snapshot(), 'pending': {'messages': ['first', 'second'],
                 'next': 0, 'snapshot': snapshot('in_review'), 'batch_id': 'synthetic'}}
        self.state.write_text(json.dumps(state))
        with patch.object(notify.time, 'time', return_value=100), patch.object(notify.time, 'sleep'):
            with self.assertRaises(notify.Unavailable):
                notify.tick(self.config, self.state, deliver=Mock(side_effect=[1, notify.Unavailable('offline')]))
        self.assertEqual(json.loads(self.state.read_text())['pending']['next'], 1)
        with patch.object(notify.time, 'time', return_value=120):
            self.assertTrue(notify.tick(self.config, self.state, deliver=self.send)['backoff'])
        self.send.assert_not_called()
        notify.tick(self.config, self.state, deliver=self.send)
        self.send.assert_called_once_with(self.config, 'second')

    def test_query_failure_preserves_cursor(self):
        self.tick(snapshot())
        before = self.state.read_bytes()
        self.cli_mock.side_effect = notify.Unavailable('offline')
        with self.assertRaises(notify.Unavailable):
            self.tick(snapshot(activity=NEW))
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
