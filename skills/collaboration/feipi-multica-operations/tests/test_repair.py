"""隔离重放实际 Workflow 声明、返修命令及原生换列和提及的可观察效果。"""
from contextlib import redirect_stdout, chdir
from copy import deepcopy
from io import StringIO
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import repair
import wait

WS, CARD, DEV, QA, COORD, ANALYST = (str(UUID(int=i)) for i in range(1, 7))
ROLES = {'implementer': DEV, 'verifier': QA, 'coordinator': COORD, 'analyst': ANALYST}
CONFIG = ROOT.parents[2] / 'components/multica/runtime/config'


def report(version, condition='双向更新'):
    return dict(candidate=version, condition=condition, input='解除关联', expected='两端清除',
                actual='列表仍保留旧关联', evidence='合成记录/' + version)


class Repair(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(TemporaryDirectory())))
        self.enterContext(patch.dict(os.environ, dict(MULTICA_TASK_ID='run', MULTICA_TOKEN='mat_synthetic',
                          MULTICA_WORKSPACE_ID=WS, MULTICA_AGENT_ID=QA, MULTICA_CLI_PATH='synthetic',
                          MULTICA_SERVER_URL='https://example.invalid'), clear=True))
        self.enterContext(patch.object(repair, 'client', side_effect=self.cli))
        self.enterContext(patch.object(wait, 'client', side_effect=self.cli))
        flow = json.loads((CONFIG / 'workflows/engineering.json').read_text())
        self.agents = []
        self.seats = {}
        for step in flow['steps']:
            if 'new_status' in step:
                step.pop('new_status')
                step['status_key'] = 'started_2'
            for role in ('next_status_key', 'back_status_key'):
                if step.get(role) == 'delivery':
                    step[role] = 'started_2'
            if 'handler' not in step:
                step['handler'] = dict(type='none')
                continue
            key = step['handler']['id']
            spec = json.loads((CONFIG / 'agents' / key / 'agent.json').read_text())
            actor = ROLES[key.removeprefix('feitato-')]
            self.agents.append(dict(name=spec['name'], id=actor, workspace_id=WS))
            step['handler']['id'] = actor
            self.seats[step['status_key']] = actor
        self.flow = dict(id='flow', steps=flow['steps'], workspace_id=WS, is_default=False)
        self.card = dict(id=CARD, workspace_id=WS, project_id='project', assignee_id=QA,
                         assignee_type='agent', status='in_review', blocked_count=0, description_revision=1, revision=1, metadata={})
        self.path = [dict(id='start', action='status_changed')]
        self.run = self.task(QA)
        self.run['id'] = 'run'
        self.queue, self.rules, self.history, self.comments, self.keys = [], [], [], {}, {}
        self.delayed = {}

    def task(self, actor, trigger=None):
        return dict(id=str(uuid4()), issue_id=CARD, workspace_id=WS, agent_id=actor, attempt=1,
                    kind='comment' if trigger else 'direct', trigger_comment_id=trigger, status='running')

    def enqueue(self, target, trigger=None):
        self.history.append((self.card['status'], target))
        self.queue.append(dict(self.task(target, trigger), status='queued'))

    def receive(self):
        self.assertEqual(len(self.queue), 1)
        self.run = dict(self.queue.pop(), status='running')
        os.environ.update(MULTICA_AGENT_ID=self.run['agent_id'], MULTICA_TASK_ID=self.run['id'])

    def cli(self, *args, **kwargs):
        return deepcopy(self.handle(*args))

    def handle(self, *args):
        if args[:2] == ('issue', 'get'):
            return self.card
        if args[:2] == ('project', 'workflow'):
            return dict(workflow=self.flow)
        if args[:2] == ('issue', 'timeline'):
            return self.path[-int(args[-1]):]
        if args[:2] == ('issue', 'runs'):
            return [self.run, *self.queue]
        if args[:3] == ('issue', 'wakeup', 'list'):
            return self.rules
        if args[:2] == ('agent', 'list'):
            return self.agents
        if args[:3] == ('issue', 'metadata', 'list'):
            return self.card['metadata']
        if args[:3] == ('issue', 'metadata', 'set'):
            self.card['metadata'][args[args.index('--key') + 1]] = args[-1]
            self.card['revision'] += 1
            return
        if args[:3] == ('issue', 'comment', 'list'):
            # --thread 可由回复定位整条线程，不能把相邻回复当作直接答复。
            def root(cid):
                while self.comments.get(cid, {}).get('parent_id'):
                    cid = self.comments[cid]['parent_id']
                return cid
            key = args[args.index('--thread') + 1]
            # CLI 0.15.0 的分页结果可能滞后，即使同时传了 --full。
            stale = self.delayed if '--tail' in args or '--full' not in args else {}
            return [stale.get(cid, row) for cid, row in self.comments.items() if root(cid) == root(key)]
        if args[:3] == ('issue', 'comment', 'add'):
            key = args[args.index('--idempotency-key') + 1]
            if key in self.keys:
                return self.keys[key]
            body = Path(args[args.index('--content-file') + 1]).read_text()
            parent = args[args.index('--parent') + 1] if '--parent' in args else None
            cid = str(uuid4())
            self.card['revision'] += 1
            row = dict(id=cid, issue_id=CARD, author_type='agent', source_task_id=self.run['id'],
                       author_id=self.run['agent_id'], content=body, revision=1, parent_id=parent)
            self.comments[cid] = self.keys[key] = row
            if not body.startswith('/note'):
                for target in re.findall(r'mention://agent/([0-9a-f-]+)', body):
                    self.enqueue(target, cid)
            return row
        if args[:2] == ('issue', 'status'):
            dest = args[3]
            self.path.append(dict(action='status_changed', actor_id=self.run['agent_id'], actor_type='agent',
                                  id=str(uuid4()), details={'from': self.card['status'], 'to': dest}))
            if args[-1] == '--no-start':
                self.card.update(status=dest, revision=self.card['revision'] + 1)
                return
            self.card.update(status=dest, assignee_id=self.seats[dest], revision=self.card['revision'] + 1)
            self.enqueue(self.seats[dest])
            return
        raise AssertionError(args)

    def invoke(self, action, record):
        Path('input.json').write_text(json.dumps(record))
        argv = ['repair.py', action, CARD, 'input.json']
        if self.run.get('trigger_comment_id'):
            argv += ['--parent', self.run['trigger_comment_id']]
        with patch.object(sys, 'argv', argv), redirect_stdout(StringIO()) as out:
            repair.main()
        receipt = json.loads(out.getvalue())
        self.assertEqual(receipt['run'], self.queue[0]['id'])
        return receipt['comment']

    def submit(self, failure, version):
        return self.invoke('resubmit', dict(candidate=version, failure=failure, replay='旧例和新增反例均通过',
                                             evidence='合成自测/' + version))

    def cycle(self, condition='双向更新'):
        first = self.invoke('reject', report('v1'))
        self.receive()
        self.submit(first, 'v2')
        self.receive()
        second = self.invoke('reject', dict(report('v2', condition), input='改名', actual='另一端仍显示旧名'))
        self.receive()
        return dict(previous=first, failure=second, candidate='v2', mode='adjacent',
                    replay='v2 解除通过，改名失败，记录/2', reason='共同入口未覆盖改名，需重新划定写入范围')

    def test_different_defects(self):
        request = self.cycle('名称格式')
        with self.assertRaises(repair.CommandError):
            self.invoke('request', request)
        self.submit(request['failure'], 'v3')
        self.assertEqual(self.history, [('in_progress', DEV), ('in_review', QA)] * 2)
        self.assertIn('解除关联', self.comments[request['previous']]['content'])
        self.assertIn('改名', self.comments[request['failure']]['content'])

    def test_replan_returns_to_owner_once(self):
        request = self.cycle()
        cid = self.invoke('request', request)
        self.assertEqual(self.card['assignee_id'], DEV)
        with self.assertRaises(repair.CommandError):
            self.invoke('request', request)
        self.receive()
        plan = dict(candidate='v2', scope='统一处理双向关联', retest='解除、改名、迁移逐项复验')
        reply = self.invoke('plan', plan)
        self.assertEqual(self.comments[reply]['parent_id'], cid)
        self.assertIn('迁移', self.comments[reply]['content'])
        self.receive()
        self.submit(request['failure'], 'v3')
        self.assertEqual(self.history, [('in_progress', DEV), ('in_review', QA), ('in_progress', DEV),
                                        ('in_progress', COORD), ('in_progress', DEV), ('in_review', QA)])

    def check_withdrawals(self, ids, operation):
        for name, cid in ids.items():
            for delayed in (False, True):
                self.card['revision'] += 1
                before = deepcopy((self.card, self.history, self.queue, self.comments))
                preview = {cid: self.comments[cid].copy()} if delayed else {}
                with self.subTest(withdrawn=name, delayed=delayed), patch.dict(self.delayed, preview), \
                        patch.dict(self.comments[cid], revision=2, content='/note 撤回'):
                    with self.assertRaises(repair.CommandError):
                        operation()
                self.assertEqual((self.card, self.history, self.queue, self.comments), before)

    def test_recheck_each_replan_source(self):
        request = self.cycle()
        ids = {k: request[k] for k in ('previous', 'failure')}
        self.check_withdrawals(ids, lambda: self.invoke('request', request))
        ids['request'] = self.invoke('request', request)
        self.receive()
        plan = dict(candidate='v2', scope='统一双向更新', retest='解除、改名')
        self.check_withdrawals(ids, lambda: self.invoke('plan', plan))
        ids['plan'] = self.invoke('plan', plan)
        self.receive()
        self.check_withdrawals(ids, lambda: self.submit(request['failure'], 'v3'))
        self.submit(request['failure'], 'v3')
        self.assertEqual(self.history[-2:], [('in_progress', DEV), ('in_review', QA)])

    def wait_command(self, *args):
        with patch.object(sys, 'argv', ['wait.py', args[0], CARD, *args[1:]]), redirect_stdout(StringIO()):
            wait.main()

    def post_wait(self):
        source = str(uuid4())
        self.comments[source] = dict(id=source, issue_id=CARD, author_id=DEV, author_type='agent',
                                     parent_id=self.run['trigger_comment_id'], source_task_id=self.run['id'],
                                     content='/note 缺少凭证', revision=1)
        self.card['revision'] += 1
        return source

    def block_and_answer(self, source):
        self.wait_command('block', '--source', source, '--reason', '等待凭证')
        self.assertEqual(self.card['status'], 'blocked')
        self.assertFalse(self.queue)
        reply = str(uuid4())
        self.comments[reply] = dict(id=reply, issue_id=CARD, author_id='member', author_type='member',
                                    parent_id=source, revision=1, content='可取回',
                                    created_at=(datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat())
        self.card['revision'] += 1
        self.queue.append(self.task(DEV, reply))
        self.receive()
        return ('resume', '--evidence', source, '--reply', reply, '--verified')

    def test_nested_wait_keeps_plan_and_both_failures(self):
        request = self.cycle()
        ids = {k: request[k] for k in ('previous', 'failure')}
        ids['request'] = self.invoke('request', request)
        self.receive()
        ids['plan'] = self.invoke('plan', dict(candidate='v2', scope='统一双向更新', retest='解除、改名'))
        self.receive()
        source = self.post_wait()
        for change in (dict(parent_id=None), dict(parent_id=ids['request']), dict(source_task_id='other')):
            with self.subTest(change=change), patch.dict(self.comments[source], change):
                with self.assertRaises(wait.CommandError):
                    self.wait_command('block', '--source', source, '--reason', '等待凭证')
                self.assertFalse(self.card['metadata'])
                self.assertEqual(self.card['status'], 'in_progress')
        resume = self.block_and_answer(source)
        reply = self.run['trigger_comment_id']
        before = deepcopy(self.card)
        for row, change in [(self.comments[reply], dict(parent_id=ids['plan'])),
                            (self.comments[source], dict(source_task_id='other')),
                            (self.comments[ids['plan']], dict(revision=2)),
                            (self.run, dict(trigger_comment_revision=2)),
                            (self.run, dict(trigger_comment_id=None))]:
            with self.subTest(change=change), patch.dict(row, change):
                with self.assertRaises(wait.CommandError):
                    self.wait_command(*resume)
                self.assertEqual(self.card, before)
        self.wait_command(*resume)
        self.assertEqual(self.card['status'], 'in_progress')
        self.assertFalse(self.queue)
        self.check_withdrawals(dict(ids, source=source, reply=reply), lambda: self.submit(request['failure'], 'v3'))
        cid = self.submit(request['failure'], 'v3')
        self.assertEqual(self.comments[cid]['parent_id'], reply)
        self.assertEqual(self.history[-3:], [('in_progress', COORD), ('in_progress', DEV), ('in_review', QA)])

    def test_resubmit_after_silent_resume(self):
        failure = self.invoke('reject', report('v1'))
        self.receive()
        source = self.post_wait()
        self.wait_command(*self.block_and_answer(source))
        self.assertFalse(self.queue)
        self.check_withdrawals(dict(failure=failure, source=source, reply=self.run['trigger_comment_id']),
                               lambda: self.submit(failure, 'v2'))
        receipts = self.card['metadata']
        seal = next(key for key, value in receipts.items() if 'sealed' in json.loads(value))
        saved = receipts.pop(seal)
        with self.assertRaises(repair.CommandError):
            self.submit(failure, 'v2')
        receipts[seal] = saved
        self.submit(failure, 'v2')
        self.assertEqual(self.history, [('in_progress', DEV), ('in_review', QA)])

    def test_stale_or_busy(self):
        request = self.cycle()
        self.rules.append(dict(enabled=True))
        with self.assertRaises(repair.CommandError):
            self.invoke('request', request)
        self.rules.clear()
        for change in [dict(candidate='old'), dict(reason=''), dict(mode='count'),
                       dict(reason='[@其他](mention://agent/' + QA + ')')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.invoke('request', dict(request, **change))
        self.card['description_revision'] += 1
        with self.assertRaises(repair.CommandError):
            self.invoke('request', request)
        self.assertFalse(self.queue)
        self.assertEqual(len(self.comments), 3)

    def test_repeated_handoff(self):
        request = self.cycle('双向更新')
        request.update(mode='handoff', replay='两版返修均遗漏同一端的复验记录，详见交接差异',
                       reason='重划两端复验责任')
        self.invoke('request', request)
        self.receive()
        with self.assertRaises(repair.CommandError):
            self.invoke('plan', dict(candidate='old', scope='补足证据', retest='重跑两端'))
        self.assertFalse(self.queue)
        self.assertEqual(self.history.count(('in_progress', COORD)), 1)
