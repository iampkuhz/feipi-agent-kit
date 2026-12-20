from copy import deepcopy
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import wait


class Crash(BaseException):
    """模拟进程在请求前后退出，不能被普通超时处理捕获。"""


class Wait(unittest.TestCase):
    def setUp(self):
        self.stage, self.run = 'in_review', 'first'
        self.revision, self.owner, self.blockers = 1, 'owner', 0
        self.value, self.rules, self.active = {}, [], []
        self.description, self.title = '授权范围', '任务'
        self.events = [dict(id='start', action='created')]
        self.writes, self.faults = [], {}
        self.general = False
        self.trigger = {}
        self.triggers = ["time.due"]
        self.reply = dict(id='reply', issue_id='issue', author_type='member', author_id='member',
                          parent_id='thread', content='证据可取回', revision=1)
        self.root = dict(id='thread', issue_id='issue', author_type='agent', author_id='owner',
                         content='等待证据', revision=1)
        self.args = SimpleNamespace(action='block', issue='issue', reason='缺权限', source='thread',
                                    verified=True, evidence='thread', at=None, reply='reply')
        self.enterContext(patch.object(wait, 'identity', side_effect=lambda: ('ws', 'owner', self.run)))
        self.enterContext(patch.object(wait, 'client', side_effect=self.call))

    def inject(self, step):
        if step in self.faults:
            raise self.faults.pop(step)

    def call(self, *args, **kwargs):
        if args[:2] == ('issue', 'get'):
            return dict(id='issue', workspace_id='ws', project_id='project', status=self.stage,
                        revision=self.revision, title=self.title, description=self.description,
                        assignee_type='agent', assignee_id=self.owner, blocked_count=self.blockers)
        if args[:2] == ('issue', 'runs'):
            run = dict(id=self.run, status='running', issue_id='issue', workspace_id='ws', agent_id='owner',
                       wakeup_id='wake' if self.rules and self.run == 'second' else None)
            run.update(self.trigger)
            return [run] + self.active
        if args[:2] == ('issue', 'timeline'):
            self.assertEqual(args[3:], ('--action', 'created,status_changed,assignee_changed', '--tail', '3'))
            return deepcopy(self.events[-3:])
        if args[:2] == ('project', 'get'):
            return dict(lead_type='agent', lead_id='owner')
        if args[:3] == ('project', 'workflow', 'get'):
            if self.general:
                return dict(workflow=dict(id='general', workspace_id='ws', is_default=False, steps=[
                    dict(status_key=s, handler=dict(type='project_lead' if s == 'todo' else 'none'))
                    for s in ('todo', 'in_progress', 'in_review', 'blocked')]))
            return dict(workflow=dict(id='flow', workspace_id='ws', is_default=False, steps=[
                dict(status_key='in_review', handler=dict(type='agent', id='owner')),
                dict(status_key='in_progress', handler=dict(type='agent', id='owner')),
                dict(status_key='blocked', handler=dict(type='none'))]))
        if args[:3] == ('issue', 'metadata', 'list'):
            return self.value.copy()
        if args[:3] == ('issue', 'metadata', 'set'):
            value = json.loads(args[-1])
            step = next((name for field, name in [('sealed', 'seal'), ('dispatch', 'dispatch'),
                                                    ('consumed', 'consume')] if field in value), 'register')
            self.inject('before_' + step)
            self.writes.append(step)
            key = args[args.index('--key') + 1]
            self.assertNotIn(key, self.value)
            self.value[key] = args[-1]
            self.revision += 1
            self.inject('after_' + step)
            return
        if args[:3] == ('issue', 'wakeup', 'list'):
            return deepcopy(self.rules)
        if args[:3] == ('issue', 'wakeup', 'runs'):
            self.assertEqual(args[3:], ('issue', 'wake'))
            return [dict(id='second', triggers=self.triggers, created_at=self.fired)]
        if args[:3] == ('issue', 'wakeup', 'create'):
            self.rules.append(dict(id='wake', instruction=args[-1], agent_id='owner', enabled=True,
                                   issue_id='issue', source_task_id=self.run, mode='once', kind='at',
                                   last_task_id='second', revision=1, source_agent_id='owner',
                                   workspace_id='ws', created_by_agent=True, fire_count=0,
                                   next_fire_at=args[args.index('--at') + 1]))
            raise TimeoutError()
        if args[:3] == ('issue', 'comment', 'list'):
            return deepcopy([self.root, self.reply])
        if args[:2] == ('issue', 'status'):
            self.assertEqual(args[-1], '--no-start')
            self.writes.append(args[3])
            self.inject('before_status')
            self.events.append(dict(id=str(len(self.events)), action='status_changed', actor_type='agent',
                                    actor_id='owner', details={'from': self.stage, 'to': args[3]}))
            self.stage = args[3]
            self.revision += 1
            self.inject('after_status')
            return
        raise AssertionError(args)

    def start(self, timer=False):
        if timer:
            self.args.reply = None
            self.args.at = datetime.now(timezone.utc) + timedelta(hours=1)
        result = wait.handle(self.args)
        self.assertEqual((result['status'], result['resume']), ('blocked', 'in_review'))
        self.args.action, self.run = 'resume', 'second'
        self.writes.clear()
        if timer:
            self.fired = self.args.at.isoformat()
            self.assertEqual(len(self.rules), 1)
            self.rules[0].update(enabled=False, fire_count=1, next_fire_at=None)
        else:
            self.reply['created_at'] = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
            self.revision += 1

    def prior_format(self):
        """v17 分键原件。登记字段、原摘要及索引与旧写端一致。"""
        key, = self.value
        row = json.loads(self.value[key])
        row.pop('action')
        self.value[key] = json.dumps(row, ensure_ascii=False)
        return row

    def reject(self):
        writes = self.writes.copy()
        with self.assertRaises(wait.CommandError):
            wait.handle(self.args)
        self.assertEqual(self.writes, writes)

    def interrupt(self, step):
        self.faults[step] = Crash()
        with self.assertRaises(Crash):
            wait.handle(self.args)
        self.run = 'third'

    def recovered(self):
        result = wait.handle(self.args)
        self.assertEqual((result['status'], result['transition'], result['revision']),
                         ('in_review', '2', self.revision))
        self.assertEqual(self.writes, ['consume', 'dispatch', 'seal', 'in_review'])
        self.run = 'fourth'
        self.assertTrue(wait.handle(self.args)['read_only'])
        self.assertEqual(self.writes, ['consume', 'dispatch', 'seal', 'in_review'])

    def test_resume_with_current_instructions_and_same_evidence(self):
        self.start()
        original = self.value.copy()
        self.description += ' 补充背景'
        self.revision += 4
        def updated(*args, **kwargs):
            result = self.call(*args, **kwargs)
            if args[:2] == ('project', 'workflow'):
                result['workflow']['steps'][0]['instructions'] = '更新后的操作说明'
            return result
        with patch.object(wait, 'client', side_effect=updated):
            with patch.object(self.args, 'verified', False):
                self.reject()
            with patch.dict(self.root, content='改了请求'):
                self.reject()
            self.recovered()
            self.assertTrue(wait.handle(self.args)['read_only'])
        self.assertEqual(self.writes.count('in_review'), 1)
        self.assertTrue(original.items() <= self.value.items())

    def test_prior_writer_no_marker_needs_original_run_and_thread(self):
        self.start()
        row = self.prior_format()
        original = self.value.copy()
        at = datetime.fromisoformat(row['registered'])
        completed = (at + timedelta(seconds=1)).isoformat()
        self.events[1]['created_at'] = completed
        self.root['source_task_id'] = 'first'
        origin = dict(id='first', workspace_id='ws', issue_id='issue', agent_id='owner',
                      status='completed', started_at=row['registered'], completed_at=completed)
        def updated(*args, **kwargs):
            if args == ('issue', 'runs', 'issue'):
                return [deepcopy(origin)]
            if args[:2] == ('issue', 'timeline') and 'project_changed' in args[4]:
                return deepcopy(self.events[-3:])
            result = self.call(*args, **kwargs)
            if args[:2] == ('project', 'workflow'):
                result['workflow']['steps'][1]['instructions'] = '新版操作'
            if args[:2] == ('issue', 'get'):
                result['metadata'] = self.value.copy()
            return result
        with patch.object(wait, 'client', side_effect=updated):
            with patch.dict(origin, status='failed'):
                self.reject()
            with patch.dict(self.root, source_task_id='wrong'):
                self.reject()
            self.recovered()
            self.assertTrue(wait.handle(self.args)['read_only'])
        self.assertEqual(self.writes.count('in_review'), 1)
        self.assertTrue(original.items() <= self.value.items())

    def test_action_change_cannot_reuse_prior_approval(self):
        self.start()
        key, = self.value
        for field in ('action', 'reason', 'source', 'digest', 'stage'):
            with self.subTest(field=field), patch.dict(self.value, {key: json.dumps(
                    dict(json.loads(self.value[key]), **{field: 'another'}))}):
                self.reject()
        def changed(*args, **kwargs):
            result = self.call(*args, **kwargs)
            if args[:2] == ('project', 'workflow'):
                result['workflow']['steps'][0]['next_status_key'] = 'done'
            return result
        with patch.object(wait, 'client', side_effect=changed):
            self.reject()

    def test_reply(self):
        self.start()
        for attr, wrong in [('reply', 'other'), ('verified', False), ('evidence', 'another')]:
            with patch.object(self.args, attr, wrong):
                self.reject()
        for field, wrong in [('author_type', 'agent'), ('issue_id', 'another'), ('parent_id', 'other'),
                             ('deleted_at', 'now'), ('created_at', '2020-01-01T00:00:00Z')]:
            with patch.dict(self.reply, {field: wrong}):
                self.reject()
        self.recovered()
        with patch.dict(self.trigger):
            self.run_change('in_review', lambda: self.trigger.update(wakeup_joined=True))
            self.assertEqual(self.writes.count('in_review'), 1)
        self.stage = 'blocked'
        self.reject()

    def test_timeout_before_move(self):
        self.start()
        with patch.object(wait, 'move', side_effect=TimeoutError()), self.assertRaises(TimeoutError):
            wait.handle(self.args)
        self.assertEqual(self.writes, ['consume'])
        self.run = 'third'
        self.recovered()

    def test_before_consume(self):
        self.start()
        self.interrupt('before_consume')
        self.recovered()

    def test_after_consume(self):
        self.start()
        self.interrupt('after_consume')
        self.recovered()

    def test_before_dispatch(self):
        self.start()
        self.interrupt('before_dispatch')
        self.recovered()

    def test_after_dispatch_unknown(self):
        self.start()
        self.interrupt('after_dispatch')
        self.reject()
        self.assertEqual(self.writes, ['consume', 'dispatch'])

    def test_status_request_unknown(self):
        self.start()
        self.interrupt('before_status')
        self.reject()
        self.assertEqual(self.stage, 'blocked')
        self.assertEqual(self.writes.count('in_review'), 1)

    def test_crash_after_status(self):
        self.start()
        self.interrupt('after_status')
        self.assertTrue(wait.handle(self.args)['read_only'])
        self.recovered()
        self.events[-1]['actor_id'] = 'other'
        self.reject()

    def test_lost_receipts(self):
        self.start()
        self.faults = {k: TimeoutError() for k in ('after_consume', 'after_dispatch', 'after_seal', 'after_status')}
        self.recovered()

    def test_changed_while_consumed(self):
        self.start()
        self.interrupt('after_consume')
        for attr, wrong in [('owner', 'other'), ('blockers', 1), ('revision', self.revision + 1),
                            ('description', '新授权'), ('active', [dict(status='queued')]),
                            ('rules', [dict(enabled=True)]), ('stage', 'done'), ('stage', 'cancelled')]:
            with patch.object(self, attr, wrong):
                self.reject()
        for row in (self.reply, self.root):
            with patch.dict(row, revision=2):
                self.reject()
        with patch.dict(self.reply, id='new'), patch.object(self.args, 'reply', 'new'):
            self.reject()
        for changes in (dict(stage='in_progress'), dict(proof='old'), dict(anchor='earlier')):
            key = next(k for k, raw in self.value.items() if changes.keys() <= json.loads(raw).keys())
            with patch.dict(self.value, {key: json.dumps(dict(json.loads(self.value[key]), **changes))}):
                self.reject()
        self.events.append(dict(id='other', action='assignee_changed'))
        self.reject()

    def test_general_lead_returns_to_review(self):
        self.general = True
        self.start()
        self.trigger.update(kind='comment', attempt=1, trigger_comment_id='reply', delivered_comment_ids=['reply'])
        consumer = self.call('issue', 'runs', 'issue', '--active')[0]
        consumer['status'] = 'failed'
        self.interrupt('after_consume')
        self.trigger = dict(kind='direct', attempt=1)
        self.reject()  # 缺少原消费运行，不能只凭新运行放行。

        def history(*args, **kwargs):
            if args == ('issue', 'runs', 'issue'):
                return [consumer]
            return self.call(*args, **kwargs)

        with patch.object(wait, 'client', side_effect=history):
            self.recovered()

    def test_new_block_after_finished_legacy_wait(self):
        self.value[wait.KEY] = json.dumps(dict(run='previous', consumed='finished'))
        self.start()
        self.assertIn(wait.KEY, self.value)
        self.recovered()

    def test_no_legacy_replay(self):
        self.start()
        old = wait.record('issue')
        old.pop('anchor')
        old['consumed'] = 'previous'
        self.value = {wait.KEY: json.dumps(old)}
        self.reject()

    def test_unrelated_trigger_after_consume(self):
        self.start()
        self.interrupt('after_consume')
        for field in ('trigger_comment_id', 'wakeup_id', 'wakeup_system_rule', 'autopilot_run_id'):
            with patch.dict(self.trigger, {field: 'other'}):
                self.reject()
        self.trigger['trigger_comment_id'] = 'reply'
        self.recovered()

    def test_concurrent_entry_during_consume(self):
        self.start()
        attempts = []

        def overlap(*args, **kwargs):
            if args[:3] == ('issue', 'metadata', 'set'):
                attempts.append('compete')
                with self.assertRaisesRegex(wait.CommandError, '禁止并发'):
                    wait.handle(self.args)
            return self.call(*args, **kwargs)

        with patch.object(wait, 'client', side_effect=overlap):
            self.recovered()
        self.assertEqual(len(attempts), 3)
        self.assertTrue(wait.record('issue')['dispatch'])

    def test_cancel_after_metadata_read(self):
        self.start()
        check = wait.checked

        def cancel(*args):
            result = check(*args)
            if self.writes == ['consume', 'dispatch', 'seal']:
                self.stage = 'cancelled'
                self.revision += 1
            return result

        with patch.object(wait, 'checked', side_effect=cancel), self.assertRaises(wait.CommandError):
            wait.handle(self.args)
        self.assertEqual(self.stage, 'cancelled')
        self.assertEqual(self.writes, ['consume', 'dispatch', 'seal'])
        self.reject()

    def test_late_registration_after_unknown_request(self):
        def delay(*args, **kwargs):
            if args[:3] == ('issue', 'metadata', 'set'):
                with patch.object(wait, 'client', side_effect=self.call):
                    wait.handle_locked(self.args)
                    self.args.action, self.run = 'resume', 'second'
                    self.reply['created_at'] = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
                    self.revision += 1
                    self.faults['before_status'] = TimeoutError()
                    with self.assertRaisesRegex(wait.CommandError, '禁止重发'):
                        wait.handle_locked(self.args)
                    self.assertTrue(wait.record('issue')['sealed'])
            return self.call(*args, **kwargs)

        with patch.object(wait, 'client', side_effect=delay), self.assertRaises(wait.CommandError):
            wait.handle(self.args)
        self.run = 'third'
        self.assertEqual(sum(k.startswith(wait.KEY + '.') for k in self.value), 2)
        self.assertEqual(self.stage, 'blocked')
        self.reject()
        self.assertEqual(self.writes.count('in_review'), 1)

    def test_new_wait_rejects_last_answer(self):
        self.start()
        self.recovered()
        self.args.action = 'block'
        self.run = 'next'
        self.args.source = self.root['id'] = 'new-thread'
        wait.handle(self.args)
        self.run, self.args.action = 'later', 'resume'
        self.reject()
        self.args.evidence = 'new-thread'
        self.reject()
        self.reply.update(id='new', parent_id='new-thread',
                          created_at=(datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat())
        self.args.reply = 'new'
        self.assertEqual(wait.handle(self.args)['status'], 'in_review')
        self.assertEqual(self.writes.count('in_review'), 2)

    def test_late_consume_cannot_replace_sender(self):
        self.late_writer('consumed')

    def test_late_dispatch_cannot_replace_sender(self):
        self.late_writer('dispatch')

    def late_writer(self, field):
        self.start()
        winners = []

        def interleave(*args, **kwargs):
            if args[:3] == ('issue', 'metadata', 'set') and field in json.loads(args[-1]):
                # 模拟不共享目录锁的写入者在检查完成后率先执行整次恢复。
                with patch.object(wait, 'client', side_effect=self.call):
                    wait.handle_locked(self.args)
                    winners.append(wait.record('issue')['dispatch'])
            return self.call(*args, **kwargs)

        with patch.object(wait, 'client', side_effect=interleave), self.assertRaises(wait.CommandError):
            wait.handle(self.args)
        self.assertEqual(self.writes.count('in_review'), 1)
        self.assertEqual(winners, [wait.record('issue')['dispatch']])
        self.run = 'third'
        self.assertTrue(wait.handle(self.args)['read_only'])
        self.assertEqual(wait.record('issue')['sealed'], winners[0])

    def test_unconfirmed_sender_stays_blocked(self):
        self.start()
        self.interrupt('after_seal')
        self.reject()
        self.assertEqual(self.stage, 'blocked')

    def test_interrupted_registration_is_not_repeated(self):
        self.interrupt('after_register')
        self.reject()
        self.assertEqual(self.writes, ['register'])
        self.assertEqual(self.stage, 'in_review')

    def test_timer_missing_wakeup_after_consume(self):
        self.missing_wakeup('after_consume')

    def test_timer_missing_wakeup_after_status(self):
        self.missing_wakeup('after_status')

    def missing_wakeup(self, step):
        self.start(timer=True)
        with patch.object(wait, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = self.args.at
            self.interrupt(step)
            self.run = 'second'
            with patch.dict(self.trigger, wakeup_id=None):
                self.reject()
            self.run = 'third'
            self.recovered()

    def test_timer_expires_before_consume(self):
        self.expire_during_save([])

    def test_timer_expires_before_dispatch(self):
        self.expire_during_save(['consume'])

    def test_timer_expires_before_seal(self):
        self.expire_during_save(['consume', 'dispatch'])

    def expire_during_save(self, prior):
        self.start(timer=True)
        expires = self.args.at + timedelta(minutes=1)
        self.rules[0]['expires_at'] = expires.isoformat()
        with patch.object(wait, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = self.args.at
            check, save = wait.checked, wait.save

            def expire(*args):
                result = check(*args)
                clock.now.return_value = expires
                return result

            def delayed(*args):
                if self.writes == prior:
                    with patch.object(wait, 'checked', side_effect=expire):
                        return save(*args)
                return save(*args)

            with patch.object(wait, 'save', side_effect=delayed), self.assertRaises(wait.CommandError):
                wait.handle(self.args)
            self.assertEqual(self.stage, 'blocked')
            self.assertEqual(self.writes, prior)
            self.run = 'next'
            self.reject()

    def test_second_run_during_sender_check(self):
        self.start()
        self.run_change('seal', lambda: self.active.append(dict(id='other')))
        self.assertEqual(self.writes, ['consume', 'dispatch', 'seal'])

    def test_join_during_success_check(self):
        self.start()
        self.run_change('in_review', lambda: self.trigger.update(wakeup_joined=True))
        self.assertEqual(self.writes.count('in_review'), 1)

    def run_change(self, phase, mutate):
        evidence = wait.evidence

        def change(*args, **kwargs):
            result = evidence(*args, **kwargs)
            if self.writes[-1:] == [phase]:
                mutate()
            return result

        with patch.object(wait, 'evidence', side_effect=change), self.assertRaises(wait.CommandError):
            wait.handle(self.args)

    def test_timer_expires_during_last_read(self):
        self.start(timer=True)
        expires = self.args.at + timedelta(minutes=1)
        self.rules[0]['expires_at'] = expires.isoformat()
        with patch.object(wait, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = self.args.at
            confirm = wait.confirm_card

            def expire(snapshot, deadline=None):
                if deadline and self.writes[-1:] == ['seal']:
                    clock.now.return_value = expires
                return confirm(snapshot, deadline)

            with patch.object(wait, 'confirm_card', side_effect=expire), self.assertRaisesRegex(wait.CommandError, '过期'):
                wait.handle(self.args)
            self.assertEqual(self.stage, 'blocked')
            self.assertNotIn('in_review', self.writes)

    def test_changed_trigger_after_move(self):
        self.start()
        self.interrupt('after_consume')
        self.changed_after_move(self.trigger, wakeup_joined=True)

    def test_wrong_comment_after_move(self):
        self.start()
        self.changed_after_move(self.trigger, trigger_comment_id='other')

    def test_changed_reply_after_move(self):
        self.start()
        self.changed_after_move(self.reply, revision=2)

    def test_timer_reassigned_after_move(self):
        self.start(timer=True)
        with patch.object(wait, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = self.args.at
            self.changed_after_move(self.rules[0], last_task_id='other')

    def test_timer_expired_after_move(self):
        self.start(timer=True)
        with patch.object(wait, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = self.args.at
            self.changed_after_move(self.rules[0], expires_at=self.args.at.isoformat())

    def changed_after_move(self, target, **changes):
        def alter(*args, **kwargs):
            result = self.call(*args, **kwargs)
            if args[:2] == ('issue', 'status'):
                target.update(changes)
            return result

        with patch.object(wait, 'client', side_effect=alter), self.assertRaises(wait.CommandError):
            wait.handle(self.args)
        self.assertEqual(self.stage, 'in_review')
        self.reject()
        self.assertEqual(self.writes.count('in_review'), 1)

    def test_cancel_during_readback(self):
        self.start()
        self.recovered()
        self.change_during_readback('stage', 'cancelled')

    def test_withdrawal_during_readback(self):
        self.general = True
        self.start()
        self.recovered()
        self.change_during_readback('description', '撤回授权')

    def test_timer_withdrawal_during_readback(self):
        self.start(timer=True)
        with patch.object(wait, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = self.args.at
            self.recovered()
            self.change_during_readback('description', '撤回授权')

    def change_during_readback(self, field, value):
        read = wait.record
        reads = []

        def change(uid):
            result = read(uid)
            reads.append(uid)
            if len(reads) == 2:
                setattr(self, field, value)
                self.revision += 1
            return result

        with patch.object(wait, 'record', side_effect=change):
            self.reject()
        self.assertEqual(getattr(self, field), value)

    def test_timer_expires_during_readback(self):
        self.start(timer=True)
        expires = self.args.at + timedelta(minutes=1)
        self.rules[0]['expires_at'] = expires.isoformat()
        with patch.object(wait, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = self.args.at
            self.recovered()
            check = wait.checked

            def expire(*args):
                result = check(*args)
                clock.now.return_value = expires
                return result

            with patch.object(wait, 'checked', side_effect=expire):
                self.reject()

    def test_unknown_metadata_does_not_move(self):
        self.start()
        self.faults['before_consume'] = TimeoutError()
        self.reject()
        self.assertEqual(self.writes, [])
        self.run = 'third'
        self.recovered()

    def test_native_blocker_must_clear(self):
        self.start()
        self.blockers = 1
        self.reject()
        self.blockers = 0
        self.recovered()

    def test_timer_wrong_event(self):
        self.start(timer=True)
        with patch.object(wait, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = self.args.at + timedelta(minutes=1)
            for value in (['manual'], ['wakeup.timeout'], ['time.due', 'manual'], []):
                self.triggers = value
                self.reject()

    def test_timer(self):
        self.start(timer=True)
        self.reject()
        now = self.args.at + timedelta(minutes=1)
        with patch.object(wait, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = now
            for field, wrong in [('enabled', True), ('last_task_id', 'another'), ('id', 'wrong'),
                                 ('timed_out_at', now.isoformat()), ('expires_at', now.isoformat())]:
                with patch.dict(self.rules[0], {field: wrong}):
                    self.reject()
            self.interrupt('after_consume')
            with patch.dict(self.trigger, wakeup_id='wake'):
                self.reject()
            with patch.dict(self.trigger, trigger_comment_id='other'):
                self.reject()
            with patch.dict(self.rules[0], revision=2):
                self.reject()
            self.recovered()
