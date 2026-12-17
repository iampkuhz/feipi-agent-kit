"""用 f6ccab4 的 wait.py block 原样生成两份合成记录，回放 0.15.0 的原生轨迹。"""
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
                               MULTICA_TASK_ENV_FILE=str(self.task), MULTICA_CLI_PATH='synthetic'), clear=True))
        self.enterContext(patch.object(wait, 'client', side_effect=self.call))
        clock = self.enterContext(patch.object(wait, 'datetime', wraps=datetime))
        clock.now.return_value = BASE + timedelta(hours=2)
        self.start()

    def start(self, timer=False):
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
            info = dict(id=RULE, agent_id=OWNER, kind='at', mode='once', next_fire_at=stamp(3610))
            self.events.insert(5, activity('wakeup_created', 12, wakeup=info))
            self.events.append(dict(activity('wakeup_triggered', 3612, wakeup=info, task_id=SECOND,
                                             events=['time.due'], count=1), actor_type='system'))
            self.rules.append(dict(id=RULE, source_task_id=FIRST, last_task_id=SECOND, workspace_id=WS,
                                   issue_id=UID, agent_id=OWNER, kind='at', mode='once', revision=1, fire_count=1,
                                   enabled=False, created_by=MEMBER, instruction='Kit wait ' + FIRST +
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
            self.assertEqual(args, (UID, 'in_review', '--no-start'))
            self.writes.append('status')
            self.events.append(activity('status_changed', 6000, **{'from': 'blocked', 'to': args[1]}))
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
            self.run = dict(self.first, id=THIRD, status='running', created_at=stamp(6200), started_at=stamp(6201),
                            kind='direct', attempt=1, completed_at=None)
            self.runs.insert(0, self.run)
            self.reject()

    def test_interruption(self):
        for timer in (False, True):
            for step in ('consumed', 'dispatch', 'sealed', 'status'):
                self.start(timer)
                self.fault = step
                with self.assertRaises(Crash):
                    self.resume()
                self.run.update(status='failed', completed_at=stamp(6100))
                self.run = dict(self.first, status='running', id=THIRD, created_at=stamp(6200),
                                kind='direct', attempt=1, started_at=stamp(6201), completed_at=None)
                self.runs.insert(0, self.run)
                if step in ('dispatch', 'sealed'):
                    self.reject()
                    self.assertNotIn('status', self.writes)
                else:
                    self.assertEqual(self.resume()['read_only'], step == 'status')
                    self.assertEqual(self.writes.count('status'), 1)
