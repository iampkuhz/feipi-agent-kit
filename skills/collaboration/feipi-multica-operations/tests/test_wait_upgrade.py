"""用 f6ccab4 的 wait.py block 原样生成四份合成记录，回放 0.15.0 的原生轨迹。"""
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import wait

OWNER, UID, FIRST, WS, PID, ROOT, FLOW, ANSWER, MEMBER, SECOND, RULE, THIRD = [
    f'00000000-0000-4000-8000-{i:012d}' for i in range(1, 13)]
BASE = datetime(2026, 12, 10, 13, tzinfo=timezone.utc)


def stamp(seconds):
    return (BASE + timedelta(seconds=seconds)).isoformat()


def activity(name, seconds, **details):
    return dict(type='activity', id=f'event-{seconds}', action=name, actor_id=OWNER,
                actor_type='agent', created_at=stamp(seconds), details=details)


def as_comment(row):
    row = row.copy()
    return dict(row, type='comment', actor_id=row.pop('author_id'), actor_type=row.pop('author_type'))


class Crash(BaseException):
    pass


class Upgrade(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.task = Path(directory) / 'task.json'
        self.enterContext(patch.dict(os.environ, dict(MULTICA_WORKSPACE_ID=WS, MULTICA_AGENT_ID=OWNER,
                               MULTICA_SERVER_URL='https://example.invalid',
                               MULTICA_TASK_ENV_FILE=str(self.task), MULTICA_CLI_PATH='synthetic'), clear=True))
        self.enterContext(patch.object(wait, 'client', side_effect=self.call))
        self.clock = self.enterContext(patch.object(wait, 'datetime', wraps=datetime))
        self.start()

    def start(self, timer=False):
        self.clock.now.return_value = BASE + timedelta(seconds=5000)
        self.old = json.loads(Path(__file__).with_name('wait_v14.json').read_text())[int(timer)]
        self.data = {wait.KEY: json.dumps(self.old, ensure_ascii=False)}
        self.card = dict(id=UID, workspace_id=WS, project_id=PID, assignee_type='agent', assignee_id=OWNER,
                         status='blocked', revision=6 if timer else 7, blocked_count=0, title='合成任务',
                         description='合成授权', description_revision=0, metadata=self.data)
        self.steps = [dict(status_key=s, handler=dict(type='project_lead' if s == 'todo' else 'none'))
                      for s in ('todo', 'in_progress', 'in_review', 'blocked')]
        self.first = dict(id=FIRST, issue_id=UID, workspace_id=WS, agent_id=OWNER, status='completed',
                          created_at=stamp(2), started_at=stamp(3), completed_at=stamp(14))
        self.run = dict(id=SECOND, issue_id=UID, workspace_id=WS, agent_id=OWNER, status='running', attempt=1,
                        kind='comment', created_at=stamp(21), trigger_comment_id=ANSWER,
                        attribution=dict(precise=True, source='direct_human', initiator=dict(id=MEMBER),
                                         originator=dict(id=MEMBER), evidence=dict(kind='comment', ref_id=ANSWER)))
        self.runs = [self.run, self.first]
        self.root = dict(id=ROOT, issue_id=UID, author_type='agent', author_id=OWNER, source_task_id=FIRST,
                         revision=1, content='等待合成回执', created_at=stamp(8))
        self.reply = dict(id=ANSWER, issue_id=UID, author_type='member', author_id=MEMBER, parent_id=ROOT,
                          revision=1, content='合成回执已就绪', created_at=stamp(20))
        self.block = activity('status_changed', 11, **{'from': 'in_review', 'to': 'blocked'})
        self.events = [activity('created', 0), activity('status_changed', 1, **{'from': 'todo', 'to': 'in_progress'}),
                       activity('status_changed', 7, **{'from': 'in_progress', 'to': 'in_review'}),
                       as_comment(self.root), self.block, activity('task_completed', 14)]
        self.rules = []
        self.argv = ['wait.py', 'resume', UID, '--verified', '--evidence', self.old['source']]
        if timer:
            self.run.pop('trigger_comment_id')
            self.run.update(kind='direct', wakeup_id=RULE, created_at=stamp(3612))
            self.run['attribution'].update(source='trigger_owner', delegated_from_task_id=FIRST,
                                           evidence=dict(kind='issue_wakeup', ref_id=RULE))
            info = dict(id=RULE, agent_id=OWNER, kind='at', mode='once', next_fire_at=stamp(3610),
                        created_by=MEMBER, created_by_agent_id=OWNER)
            self.events.insert(5, activity('wakeup_created', 12, wakeup=info))
            self.events.append(dict(activity('wakeup_triggered', 3612, wakeup=info, task_id=SECOND,
                                             events=['time.due'], count=1), actor_type='system'))
            self.rules.append(dict(id=RULE, source_task_id=FIRST, last_task_id=SECOND, workspace_id=WS,
                                   issue_id=UID, agent_id=OWNER, kind='at', mode='once', revision=1, fire_count=1,
                                   enabled=False, created_by=MEMBER, created_at=stamp(12), updated_at=stamp(3612),
                                   created_by_agent=True, source_agent_id=OWNER, instruction='Kit wait ' + FIRST +
                                   '。按平台操作包 references/engineering-waits.md 重读原等待记录和实物。只恢复原阶段。'))
        else:
            self.argv.extend(['--reply', ANSWER])
            self.events.append(as_comment(self.reply))
        self.writes = []
        self.fault = None

    def call(self, *args, **kw):
        return deepcopy(self.request(*args))

    def request(self, domain, command, *args):
        if domain == 'project':
            self.assertEqual(args[-1], self.card['project_id'])
            if command == 'workflow':
                return dict(workflow=dict(workspace_id=WS, id=FLOW, is_default=False, steps=self.steps))
            return dict(lead_type='agent', lead_id=OWNER)
        self.assertEqual(domain, 'issue')
        self.assertIn(UID, args)
        if command == 'runs':
            return [r for r in self.runs if r['status'] == 'running'] if '--active' in args else self.runs
        if command == 'timeline':
            rows = self.events
            if '--action' in args:
                kinds = args[args.index('--action') + 1].split(',')
                rows = [row for row in rows if row.get('action') in kinds]
            return rows[-int(args[-1]):] if '--tail' in args else rows
        if command == 'get':
            return self.card
        if command == 'comment' and args[0] == 'list':
            return [self.root, self.reply]
        if command == 'wakeup' and args[0] == 'list':
            return self.rules
        if command == 'metadata' and args[0] == 'list':
            return self.data
        if command == 'metadata' and args[0] == 'set':
            key = args[args.index('--key') + 1]
            self.assertNotIn(key, self.data)
            value = json.loads(args[-1])
            self.writes.append(next(k for k in ('consumed', 'dispatch', 'sealed') if k in value))
            self.data[key] = args[-1]
        elif command == 'status':
            self.assertEqual(args, (UID, self.old['stage'], '--no-start'))
            self.writes.append('status')
            seconds = 6800 if self.run['id'] == THIRD else 6000
            self.clock.now.return_value = BASE + timedelta(seconds=seconds)
            self.events.append(activity('status_changed', seconds, **{'from': 'blocked', 'to': args[1]}))
            self.card['status'] = args[1]
        else:
            raise AssertionError(command)
        self.card['revision'] += 1
        if self.fault == self.writes[-1]:
            self.fault = None
            raise Crash()
        if self.fault == 'timeout':
            raise TimeoutError()

    def resume(self):
        if self.run['id'] == THIRD:
            self.clock.now.return_value = BASE + timedelta(seconds=7200 if self.card['status'] != 'blocked' else 6500)
        self.task.write_text(json.dumps(dict(active=True, env=dict(MULTICA_TASK_ID=self.run['id'],
                                                                   MULTICA_TOKEN='mat_synthetic'))))
        self.task.chmod(0o600)
        with patch.object(sys, 'argv', self.argv), redirect_stdout(StringIO()) as output:
            wait.main()
        return json.loads(output.getvalue())

    def reject(self):
        before = self.writes.copy()
        with self.assertRaises(wait.CommandError):
            self.resume()
        self.assertEqual(self.writes, before)

    def history(self, revision):
        self.start()
        self.old = json.loads(Path(__file__).with_name('wait_v14.json').read_text())[2 if revision == 7 else 3]
        self.data[wait.KEY] = json.dumps(self.old, ensure_ascii=False)
        self.block['details']['from'] = 'in_progress'
        def move(at, src, dst):
            return activity('status_changed', at, **{'from': src, 'to': dst})
        rows = [activity('created', -100)]
        properties = {}
        descriptions = 1 if revision == 7 else 17
        rows.extend(activity('description_updated', i - 96) for i in range(descriptions))
        if revision == 82:
            for i in range(2):
                key = f'property-{i}'
                properties[key] = str(i)
                rows.append(dict(activity('property_changed', -77, property_id=key, property_type='text',
                                          op='set', value=str(i)), id=key))
            rows.extend(dict(as_comment(self.root), created_at=stamp(i-70), id=f'comment-{i}',
                             actor_type='member', actor_id=MEMBER, source_task_id=None) for i in range(57))
        rows.extend([move(1, 'backlog', 'todo'), move(4, 'todo', 'in_progress'),
                     activity('pr_auto_complete_changed', 5, disabled=True), move(6, 'in_progress', 'in_review'),
                     move(7, 'in_review', 'in_progress'), as_comment(self.root), self.block,
                     activity('task_completed', 14), dict(as_comment(self.reply), id='other', created_at=stamp(16),
                                                           parent_id=None), as_comment(self.reply)])
        self.card.update(revision=revision+4, description_revision=descriptions, properties=properties)
        self.events = rows

    def test_description_and_property_history(self):
        for revision in (7, 82):
            self.history(revision)
            self.assertEqual(self.resume()['status'], 'in_progress')
            self.assertTrue(self.resume()['read_only'])
            self.assertEqual(self.writes, ['consumed', 'dispatch', 'sealed', 'status'])
            self.history(revision)
            self.data[wait.KEY] = json.dumps(dict(self.old, revision=revision+1, reason='改写'), ensure_ascii=False)
            self.card['revision'] += 1
            self.reject()

    def test_property_values_must_match_the_original(self):
        for value in ('changed', False, 0, None, ['0']):
            self.history(82)
            self.card['properties']['property-0'] = value
            self.reject()
        for kind in ('select', 'multi_text', None):
            self.history(82)
            self.events[18]['details']['property_type'] = kind
            self.reject()
        self.history(82)
        self.events[18]['details'].update(property_type='checkbox', value='false')
        self.card['properties']['property-0'] = False
        self.events[19]['details']['op'] = 'cleared'
        del self.events[19]['details']['value']
        self.reject()
        del self.card['properties']['property-1']
        self.assertEqual(self.resume()['status'], 'in_progress')

    def test_unprovable_revision_budget(self):
        self.history(7)
        self.card['description_revision'] = 2
        self.reject()
        self.history(7)
        self.events[1]['details'] = {'live': 'true'}
        self.reject()
        self.history(7)
        # 同一次普通更新可同时产出换列和描述活动。多算一次会掩盖共享键改写。
        self.events[1:3] = [self.events[2], dict(self.events[1], created_at=stamp(1))]
        self.reject()
        self.history(82)
        self.events[19]['details']['property_id'] = 'unknown'
        self.reject()
        self.history(7)
        self.events[1]['action'] = 'pr_auto_complete_changed'
        self.reject()

    def take_over(self):
        self.run = dict(self.first, id=THIRD, status='running', created_at=stamp(6200), started_at=stamp(6201),
                        kind='direct', attempt=1, completed_at=None,
                        attribution=dict(precise=True, source='direct_human', initiator=dict(id=MEMBER),
                                         originator=dict(id=MEMBER), evidence=dict(kind='issue_assignment', ref_id=UID)))
        self.runs.insert(0, self.run)

    def test_original_sender_window_and_recovery_run(self):
        for timer in (False, True):
            for step in ('sealed', 'consumed'):
                self.start(timer)
                self.fault = step
                with self.assertRaises(Crash):
                    self.resume()
                self.run.update(status='failed', completed_at=stamp(6100))
                self.take_over()
                if step == 'sealed':
                    self.card.update(status='in_review', revision=self.card['revision'] + 1)
                    for at in (4000, 7000, 9000):
                        self.events.append(activity('status_changed', at, **{'from': 'blocked', 'to': 'in_review'}))
                        self.reject()
                        self.events.pop()
                else:
                    with patch.dict(self.run, attribution={}):
                        self.reject()
                    with patch.dict(self.run, trigger_thread_id=ROOT):
                        self.reject()
                    request = self.request
                    def mismatch(*args):
                        rows = request(*args)
                        if args[:2] == ('issue', 'runs') and '--active' not in args:
                            return [dict(rows[0], agent_id=MEMBER)] + rows[1:]
                        return rows
                    with patch.object(self, 'request', side_effect=mismatch):
                        self.reject()

    def test_registration_is_not_the_block_boundary(self):
        self.start(True)
        self.events[3]['created_at'] = stamp(11)
        self.block['created_at'] = stamp(12)
        self.reject()
        self.history(82)
        comment = self.events.pop(20)
        self.events.insert(self.events.index(self.block), dict(comment, created_at=stamp(12)))
        self.block['created_at'] = stamp(13)
        self.reject()

    def test_same_second_or_future_revision_evidence(self):
        self.history(82)
        note = self.events.pop(20)
        self.events.insert(self.events.index(self.block), dict(note, created_at=stamp(10)))
        self.reject()
        self.history(7)
        self.events[-2]['created_at'] = stamp(5500)
        self.events[-2:] = self.events[-2:][::-1]
        self.reject()
        self.history(7)
        self.events[-2]['updated_at'] = stamp(5500)
        self.reject()
        self.history(7)
        self.events[7]['created_at'] = self.root['created_at'] = stamp(10)
        self.reject()

    def test_entire_status_path_must_be_continuous(self):
        self.history(7)
        for src in ('todo', 'in_review', None, ''):
            with patch.dict(self.events[5]['details'], {'from': src}):
                self.reject()
        with patch.dict(self.events[4], action='created'):
            self.reject()
        for change in (dict(issue_id='other'), dict(workspace_id='other'), dict(deleted_at=stamp(9))):
            with patch.dict(self.events[7], change):
                self.reject()

    def test_comment_timestamps_must_match_both_views(self):
        for target in ('root', 'reply'):
            for seconds in (22, 7800):
                self.history(7)
                getattr(self, target)['updated_at'] = stamp(seconds)
                self.reject()
        self.history(7)
        self.root['updated_at'] = self.events[7]['updated_at'] = stamp(8)
        self.reply['updated_at'] = self.events[-1]['updated_at'] = stamp(20)
        self.assertEqual(self.resume()['status'], 'in_progress')

    def test_reentry_at_send_boundary(self):
        for during_request in (False, True):
            self.history(7)
            request = self.request
            confirm = wait.confirm_card

            def reenter():
                self.events.extend([activity('status_changed', 4998, **{'from': 'blocked', 'to': 'in_progress'}),
                                    activity('status_changed', 4999, **{'from': 'in_progress', 'to': 'blocked'})])
                self.card['revision'] += 2

            def before_send(*args):
                confirm(*args)
                if not during_request and self.writes[-1:] == ['sealed']:
                    reenter()

            def on_send(*args):
                if during_request and args[:2] == ('issue', 'status'):
                    reenter()
                return request(*args)

            with patch.object(wait, 'confirm_card', side_effect=before_send), \
                    patch.object(self, 'request', side_effect=on_send):
                with self.assertRaises(wait.CommandError):
                    self.resume()
            # 已提交至无条件写接口的请求无法撤回。必须拒绝报告成功、拒绝重发。
            self.assertEqual(self.writes.count('status'), int(during_request))
            self.reject()

    def test_missing_or_ambiguous_actor(self):
        self.history(7)
        self.events[1:3] = [self.events[2], dict(self.events[1], created_at=stamp(1))]
        for change in (dict(actor_id=None), dict(actor_id=''), dict(actor_type=None)):
            with patch.dict(self.events[1], change):
                self.reject()

    def test_rule_creation_window_preserves_precision(self):
        for scheduled, created in ((10, 10.01), (14, 14.9), (11, 12)):
            self.start(True)
            self.block['created_at'] = stamp(10)
            self.events[5]['created_at'] = stamp(scheduled)
            self.rules[0]['created_at'] = stamp(created)
            self.reject()
        self.start(True)
        self.rules[0]['created_at'] = stamp(12.000001)
        self.assertEqual(self.resume()['status'], 'in_review')

    def test_rule_clock(self):
        self.start(True)
        for change in (dict(created_at=stamp(5010)), dict(last_fired_at=stamp(5010)),
                       dict(updated_at=stamp(5010)), dict(created_at=stamp(15)),
                       dict(last_fired_at=stamp(12)), dict(created_by_agent=False)):
            with patch.dict(self.rules[0], change):
                self.reject()

    def test_disagreeing_timeline_views(self):
        for timer in (False, True):
            self.start(timer)
            self.fault = 'sealed'
            with self.assertRaises(Crash):
                self.resume()
            self.run.update(status='failed', completed_at=stamp(6100))
            self.take_over()
            self.card.update(status='in_review', revision=self.card['revision']+1)
            self.events.append(activity('status_changed', 7000, **{'from': 'blocked', 'to': 'in_review'}))
            request = self.request

            def different_view(*args):
                rows = request(*args)
                if args[:2] == ('issue', 'timeline') and '--action' in args:
                    return rows[:-1] + [dict(rows[-1], created_at=stamp(6000))]
                return rows

            with patch.object(self, 'request', side_effect=different_view):
                self.reject()

    def test_both_sources(self):
        for timer in (False, True):
            self.start(timer)
            self.fault = 'timeout'
            self.assertFalse(self.resume()['read_only'])
            self.assertTrue(self.resume()['read_only'])
            self.assertEqual(self.writes, ['consumed', 'dispatch', 'sealed', 'status'])
            self.assertEqual(json.loads(self.data[wait.KEY]), self.old)

    def test_long_history(self):
        for i in range(150):
            self.events.insert(-1, dict(as_comment(self.root), created_at=stamp(15), id=f'note-{i}'))
            self.card['revision'] += 1
        self.assertEqual(self.resume()['status'], 'in_review')

    def test_missing_or_rewritten(self):
        for extra in (dict(consumed=SECOND), dict(anchor='invented'), dict(reason='另一事项'),
                      dict(revision=5), dict(stage='in_progress'), dict(registered=stamp(16))):
            self.start()
            self.data[wait.KEY] = json.dumps(dict(self.old, **extra))
            self.card['revision'] += 1
            self.reject()
        self.start()
        self.events = []
        self.reject()
        self.start()
        self.runs.remove(self.first)
        self.reject()
        self.start()
        self.events = self.events[1:]
        self.reject()

    def test_history_and_authority(self):
        for target, change in [('card', dict(project_id='wrong')), ('card', dict(assignee_id='wrong')),
                               ('card', dict(blocked_count=1)), ('card', dict(description='另一个版本')),
                               ('first', dict(status='failed')), ('first', dict(agent_id='other')),
                               ('first', dict(completed_at=stamp(9))), ('block', dict(actor_id='other')),
                               ('root', dict(source_task_id='other')), ('root', dict(revision=2)),
                               ('reply', dict(parent_id='other')), ('reply', dict(revision=2)),
                               ('reply', dict(author_id='other')), ('run', dict(trigger_comment_id='other')),
                               ('run', dict(attempt=2)), ('run', dict(coalesced_comment_ids=['other']))]:
            with self.subTest(target=target, change=change), patch.dict(getattr(self, target), change):
                self.reject()
        for changes in (dict(precise=False), dict(retry_of_task_id='old'), dict(rerun_of_task_id='old'),
                        dict(evidence=dict(kind='comment', ref_id=ROOT))):
            with patch.dict(self.run['attribution'], changes):
                self.reject()
        self.runs.append(dict(self.run, id=THIRD))
        self.reject()

    def test_same_run_and_late_changes(self):
        request = self.request

        def overlap(*args):
            if args[:3] == ('issue', 'metadata', 'set'):
                with self.assertRaisesRegex(wait.CommandError, '禁止并发'):
                    self.resume()
            return request(*args)

        with patch.object(self, 'request', side_effect=overlap):
            self.resume()
        self.assertEqual(self.writes.count('status'), 1)
        self.start()
        self.fault = 'consumed'
        with self.assertRaises(Crash):
            self.resume()
        self.reply.update(revision=2, content='失效')
        self.reject()
        self.start()
        self.events.pop()
        self.card['revision'] -= 1
        self.reject()

    def test_lookup_after_interruption_binds_the_original_run(self):
        self.fault = 'consumed'
        with self.assertRaises(Crash):
            self.resume()
        self.run['attribution']['initiator']['id'] = 'other'
        self.reject()
        self.start()
        self.fault = 'status'
        with self.assertRaises(Crash):
            self.resume()
        self.events.extend([activity('status_changed', 6010, **{'from': 'in_review', 'to': 'blocked'}),
                            activity('status_changed', 6020, **{'from': 'blocked', 'to': 'in_review'})])
        self.card['revision'] += 2
        self.reject()

    def test_reentry(self):
        for action in ('assignee_changed', 'title_changed', 'description_updated', 'project_changed', 'status_changed'):
            self.start()
            self.events[-1:-1] = [activity(action, 16, **{'from': 'blocked', 'to': 'in_review'}),
                                  dict(self.block, id='reentry', created_at=stamp(17))]
            self.card['revision'] += 2
            self.reject()

    def test_not_a_scheduled_event(self):
        self.start(True)
        for change in (dict(expires_at=stamp(3613)), dict(revision=2), dict(last_task_id=THIRD),
                       dict(enabled=True), dict(source_task_id=THIRD), dict(timed_out_at=stamp(3612))):
            with patch.dict(self.rules[0], change):
                self.reject()
        with patch.dict(self.events[-1]['details'], events=['wakeup.manual']):
            self.reject()
        with patch.dict(self.run, created_at=stamp(100)):
            self.reject()
        self.events.pop()
        self.reject()

    def test_conflicting_clock_or_rule(self):
        for timer in (False, True):
            self.start(timer)
            self.run['created_at'] = stamp(7801)
            if timer:
                self.events[-1]['created_at'] = stamp(7801)
            else:
                self.reply['created_at'] = stamp(7800)
                self.events[-1] = as_comment(self.reply)
            self.reject()
        self.start(True)
        with patch.dict(self.events[-1], created_at=stamp(3650)):
            self.reject()
        with patch.dict(self.events[-1]['details'], wakeup=dict(self.events[-1]['details']['wakeup'],
                                                               agent_id=THIRD, kind='event')):
            self.reject()
        with patch.dict(self.events[-1], created_at=stamp(3610)), patch.dict(self.run, created_at=stamp(3610.01)):
            self.reject()

    def test_event_must_follow_registration_run(self):
        self.start(True)
        self.first.update(completed_at=stamp(3613))
        self.run.update(created_at=stamp(3614))
        self.events[-2]['created_at'] = stamp(3613)
        self.events[-2:] = self.events[-2:][::-1]
        self.reject()
        self.start(True)
        for change in (dict(trigger='comment'), dict(trigger_thread_id=ROOT),
                       dict(trigger_author_type='member'), dict(trigger_comment_revision=1)):
            with patch.dict(self.run, change):
                self.reject()
        for change in (dict(next_fire_at=stamp(5000)), dict(last_error='invalid'),
                       dict(fire_count=2), dict(instruction=self.rules[0]['instruction'] + '改写')):
            with patch.dict(self.rules[0], change):
                self.reject()

    def test_run_must_cover_its_writes(self):
        for timer in (False, True):
            self.start(timer)
            self.block['created_at'] = stamp(10)
            if timer:
                self.events[5]['created_at'] = stamp(10)
            self.first['completed_at'] = stamp(10.05)
            self.reject()
            self.start(timer)
            self.fault = 'consumed'
            with self.assertRaises(Crash):
                self.resume()
            self.run.update(status='failed', completed_at=stamp(15))
            self.take_over()
            self.reject()

    def test_interrupted_original_reply_does_not_ignore_late_delivery(self):
        self.fault = 'consumed'
        with self.assertRaises(Crash):
            self.resume()
        consumer = self.run
        consumer.update(status='failed', completed_at=stamp(6100))
        self.take_over()
        for changed in (dict(supplement_comment_ids=['other']), dict(delivered_comment_ids=[ANSWER, 'other'])):
            with self.subTest(changed=changed), patch.dict(consumer, changed):
                self.reject()
        self.assertEqual(self.writes, ['consumed'])

    def test_interruption(self):
        for timer in (False, True):
            for step in ('consumed', 'dispatch', 'sealed', 'status'):
                self.start(timer)
                self.fault = step
                with self.assertRaises(Crash):
                    self.resume()
                self.run.update(status='failed', completed_at=stamp(6100))
                self.take_over()
                if step in ('dispatch', 'sealed'):
                    self.reject()
                    self.assertNotIn('status', self.writes)
                else:
                    self.assertEqual(self.resume()['read_only'], step == 'status')
                    self.assertEqual(self.writes.count('status'), 1)
