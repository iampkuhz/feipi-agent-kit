"""隔离演练。使用操作包实际生成的等待和回执，不访问 Cloud。"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.cli import CommandError
from lib.config import CONFIG, load_json
from lib.maintenance_recovery import SKILL, RECOVERY, reassessment
from lib.workflow import retained_markers, apply_workflow, check_release_window, plan_statuses, workflow_steps, workflow_description, workflow_version
sys.path[:0] = [str(SKILL / 'scripts'), str(SKILL / 'tests')]
import test_wait as split
import test_wait_upgrade as old
import wait
import wait_transfer

ENGINE = reassessment()


def engineering(owner):
    steps = load_json(CONFIG / 'workflows/engineering.json')['steps']
    steps[4]['status_key'] = steps[4].pop('new_status')['key']
    steps[3]['handler']['id'] = owner
    steps[3]['instructions'] = '旧版步骤'
    for step in steps:
        step.setdefault('handler', {'type': 'none'})
    return steps


class History:
    """仅有命中、空清单和原生只读命令。"""
    def __init__(self, card, flow, runs, events):
        self.card = card
        self.flow = flow
        self.workspace = card['workspace_id']
        self.runs = runs
        self.events = events
        self.uid = card['id']
        self.project = dict(id=card['project_id'], workflow_id=flow['id'], workspace_id=self.workspace,
                            status='in_progress', lead_type='agent', lead_id=card['assignee_id'])

    def __call__(self, *args):
        if args[:2] == ('issue', 'list'):
            return dict(total=1, issues=[self.card], offset=0, has_more=False)
        if args[:2] == ('issue', 'timeline'):
            rows = self.events
            if '--action' in args:
                actions = args[args.index('--action')+1].split(',')
                rows = [e for e in rows if e.get('action') in actions]
            return deepcopy(rows[-int(args[-1]):] if '--tail' in args else rows)
        if args[:2] == ('issue', 'runs'):
            return [] if '--active' in args else self.runs
        return {('issue', 'get'): self.card, ('workflow', 'list'): [self.flow],
                ('project', 'list'): [self.project], ('issue', 'wakeup'): [], ('issue', 'comment'): []}[args[:2]]

    def scan(self):
        db = ENGINE['initialize'](sqlite3.connect(':memory:'))
        scope = dict(workspace=self.workspace, excluded=['except'], only=None, manager='manager',
                     policy=RECOVERY['reassessment'])
        now = ENGINE['epoch'](self.events[-1]['created_at']) + 72 * 3600
        try:
            return ENGINE['scan'](self, scope, db, now, 'schedule')
        finally:
            db.close()


class Transfer(unittest.TestCase):
    def setUp(self):
        self.w = w = old.Upgrade()
        self.addCleanup(w.doCleanups)
        w.setUp()
        w.card.update(labels=[], properties={})
        self.flow = dict(id=old.FLOW, workspace_id=old.WS, project_ids=[old.PID], is_default=False,
                         description='[workbench workflow key: kit-engineering]', steps=engineering(old.OWNER))
        w.old['digest'] = wait.context_digests(w.card, self.flow)[1]
        w.data[wait.KEY] = json.dumps(w.old, ensure_ascii=False)
        self.original = deepcopy(w.data)
        self.post, self.answer = w.root, w.events.pop()
        self.before = deepcopy(self.flow)
        self.target = deepcopy(self.flow['steps'])
        self.target[3]['instructions'] = '新版步骤'
        w.card['revision'] -= 1
        self.read = History(w.card, self.flow, [w.first], w.events)
        self.reply = False
        request = w.request

        def native(domain, command, *args):
            if (domain, command) == ('project', 'workflow'):
                return dict(workflow=self.flow)
            if (domain, command) == ('issue', 'comment') and not self.reply:
                return [self.post]
            if (domain, command) == ('issue', 'runs') and not self.reply:
                return [w.first]
            return request(domain, command, *args)
        self.enterContext(patch.object(w, 'request', side_effect=native))

    def plan(self):
        return wait_transfer.preview(self.w.call, old.WS, old.UID, self.target, old.BASE + timedelta(seconds=5000))

    def enable_reply(self):
        self.reply = True
        self.w.events.append(self.answer)
        self.w.card['revision'] += 1

    def test_real_wait_survives_instruction_change_without_consumption(self):
        w = self.w
        record = self.plan()
        self.assertEqual(record, self.plan())
        self.assertFalse(record['dispatch'])
        self.assertNotEqual(record['before'], record['marker'])
        self.assertEqual(wait.context_digests(w.card, self.flow)[1], w.old['digest'])
        self.flow['steps'] = self.target
        self.assertNotEqual(wait.context_digests(w.card, self.flow)[1], w.old['digest'])
        with self.assertRaises(ValueError):
            self.plan()
        self.flow.update(self.before)
        self.assertEqual(self.plan(), record)
        self.assertEqual(w.writes, [])
        self.assertEqual(w.data, self.original)
        self.flow.update(steps=self.target, description=record['marker'] + '\n' + self.before['description'])
        self.assertTrue(self.plan()['installed'])
        self.assertEqual(w.data, self.original)
        self.enable_reply()
        with patch.dict(self.flow, description=self.before['description']):
            w.reject()
        with patch.dict(self.target[3], instructions='第三版'):
            w.reject()
        with patch.dict(w.root, revision=2):
            w.reject()
        with patch.dict(w.card, title='授权范围变更'):
            w.reject()
        self.assertFalse(w.resume()['read_only'])
        self.assertTrue(w.resume()['read_only'])
        self.assertEqual(w.writes, ['consumed', 'dispatch', 'sealed', 'status'])
        self.assertEqual(w.data[wait.KEY], self.original[wait.KEY])
        # 已发送后回退只允许查回原请求，绝不重发。
        self.flow.update(self.before)
        self.assertTrue(w.resume()['read_only'])
        self.assertEqual(w.writes.count('status'), 1)

    def test_legacy_transfer_marker_and_mixed_duplicates(self):
        from base64 import urlsafe_b64decode
        marker = self.plan()['marker']
        pair = urlsafe_b64decode(marker.split()[-1][:-1] + '==').hex()
        legacy = f'[workbench wait transfer: {pair[:64]} {pair[64:]}]'
        self.flow.update(steps=self.target, description=legacy)
        self.assertTrue(self.plan()['installed'])
        self.flow['description'] += '\n' + marker
        with self.assertRaisesRegex(ValueError, '重复'):
            self.plan()
        self.flow['description'] = marker[:-4] + ('AA' if marker[-4:-2] != 'AA' else 'BB') + marker[-2:]
        with self.assertRaises(ValueError):
            self.plan()

    def test_full_upgrade_restarts_ambiguous_old_registration_only_after_verification(self):
        from lib.release_state import waiting_proof
        w = self.w
        w.events.insert(2, old.activity('description_updated', 6))
        w.old['revision'] += 1
        w.card['revision'] += 1
        w.card['description_revision'] += 1
        w.data[wait.KEY] = json.dumps(w.old, ensure_ascii=False)
        before = deepcopy(w.data)
        proof = waiting_proof(w.call, w.card, self.flow, ({}, {}))
        self.assertEqual(proof[0], 'restart')
        self.assertEqual(w.data, before)
        with self.assertRaises(ValueError):
            waiting_proof(w.call, w.card, self.flow, ({'active': {}}, {}))

    def test_independently_pinned_revision_and_original_reply(self):
        w = self.w
        edit = old.activity('description_updated', 6)
        w.events.insert(2, edit)
        w.old['revision'] += 1
        w.card['revision'] += 1
        w.card['description_revision'] += 1
        w.data[wait.KEY] = json.dumps(w.old, ensure_ascii=False)
        original = w.data[wait.KEY]
        with self.assertRaisesRegex(ValueError, '合并更新'):
            self.plan()
        pinned = wait.wait_legacy.revision_checkpoint(w.card, self.flow, w.events, w.block, wait.fingerprint)
        for desc in (pinned + 'x', pinned + '\n' + pinned, ''):
            with patch.dict(self.flow, description=desc + '\n' + self.before['description']), self.assertRaises(ValueError):
                self.plan()
        self.flow['description'] = pinned + '\n' + self.before['description']
        plan = self.plan()
        self.assertEqual(plan['checkpoint'], pinned)
        self.assertFalse(plan['dispatch'])
        for row, update in [(edit, dict(id='other')), (w.card, dict(revision=w.card['revision']+1)),
                            (self.flow, dict(id='other')), (w.card, dict(properties={'changed':'x'}))]:
            with patch.dict(row, update), self.assertRaises(ValueError):
                self.plan()
        definition = load_json(CONFIG / 'workflows/engineering.json')
        self.target = wait.wait_history.prior_input(dict(steps=self.target))['steps']
        plan = self.plan()
        markers = [pinned, plan['marker']]
        description = workflow_description(definition, markers)
        self.assertLessEqual(len(description.encode()), 256)
        self.assertTrue(all(description.splitlines().count(m) == 1 for m in markers))
        self.assertEqual(workflow_version(dict(description=description)), definition['version'])
        with self.assertRaisesRegex(CommandError, '256'):
            workflow_description(definition, markers * 2)
        self.flow.update(steps=self.target, description=description)
        self.assertTrue(self.plan()['installed'])
        self.enable_reply()
        with patch.dict(self.flow, description=plan['marker']+'\n'+self.before['description']):
            w.reject()
        # 再升级两次流程说明，原登记与原阶段不变。只有阻塞前原件能独立核实。
        next_steps = deepcopy(self.target)
        next_steps[3]['instructions'] = '更新说明'
        retained = retained_markers(self.flow)
        self.assertEqual(retained, markers)
        self.flow.update(steps=next_steps, description=workflow_description(
            dict(definition, version=definition['version'] + 1), retained))
        with patch.dict(w.card, title='更换候选'):
            w.reject()
        for change in (dict(next_status_key='done'), dict(route_by_instructions=True),
                       dict(back_status_key='todo')):
            with patch.dict(next_steps[3], change):
                w.reject()
        with patch.dict(self.flow, id='another'):
            w.reject()
        self.assertFalse(w.resume()['read_only'])
        next_steps[3]['instructions'] = '再更新说明'
        self.assertTrue(w.resume()['read_only'])
        self.assertEqual(w.data[wait.KEY], original)
        self.assertEqual(w.writes, ['consumed','dispatch','sealed','status'])

    def test_only_verified_recovery_can_retire_a_superseded_legacy_record(self):
        w = self.w
        row = dict(w.old, stage='in_review')
        following = dict(row, revision=20, run='next', source='next-post', registered=old.stamp(48))
        nxt = dict(w.first, id='next', created_at=old.stamp(37), started_at=old.stamp(38),
                   completed_at=old.stamp(50))
        sender = dict(w.run, status='completed', started_at=old.stamp(22), completed_at=old.stamp(34),
                      delivered_comment_ids=[old.ANSWER])
        restore = old.activity('status_changed', 25, **{'from':'blocked','to':'in_review'})
        def check():
            wait.wait_history.retired_registration(lambda *a:[w.root,w.reply], w.card,
                [w.first, sender, nxt], row, w.first, restore, following)
        check()
        for obj, change in [(sender, dict(delivered_comment_ids=[])), (w.reply, dict(parent_id='other')),
                            (w.root,dict(revision=2)), (following,dict(run=w.first['id'])),
                            (sender,dict(status='failed')), (sender,dict(agent_id='different'))]:
            with patch.dict(obj, change), self.assertRaises(ValueError):
                check()
        restore['created_at'] = old.stamp(12)
        with patch.dict(w.root, revision=3, source_task_id='next', updated_at=old.stamp(41)):
            check()
            with patch.dict(w.root, updated_at=old.stamp(30)), self.assertRaises(ValueError):
                check()
        self.assertEqual(w.writes, [])

    def test_no_transfer_on_drift_or_answer(self):
        with patch.dict(self.target[3]['handler'], id='other'), self.assertRaises(ValueError):
            self.plan()
        with patch.dict(self.target[3], back_status_key='todo'), self.assertRaises(ValueError):
            self.plan()
        with patch.dict(self.w.card, description='不同的原始授权'), self.assertRaises(ValueError):
            self.plan()
        with patch.dict(self.post, source_task_id='other'), self.assertRaises(ValueError):
            self.plan()
        self.enable_reply()
        with self.assertRaises(ValueError):
            self.plan()
        self.assertEqual(self.w.writes, [])

    def test_delivery_key_rehearsal_is_structural_and_reversible(self):
        source = self.flow['steps']
        source[4]['status_key'] = source[3]['next_status_key'] = 'retired-column'
        self.w.old['digest'] = wait.context_digests(self.w.card, self.flow)[1]
        self.w.data[wait.KEY] = json.dumps(self.w.old, ensure_ascii=False)
        original = deepcopy(self.w.data)
        record = self.plan()
        with patch.dict(self.flow, steps=self.target, description=record['marker']):
            self.assertTrue(self.plan()['installed'])
        self.assertEqual(self.plan(), record)
        self.assertEqual(self.w.data, original)
        self.assertEqual(self.w.writes, [])

    def test_release_requires_target_marker_and_original_post(self):
        record = self.plan()
        targets = {old.FLOW: self.target}
        def read(*args):
            if args[:2] == ('issue', 'comment'):
                return [self.post]
            return self.read(*args)
        read.workspace = old.WS
        with self.assertRaises(CommandError):
            check_release_window(read, [self.flow], targets)
        self.flow['description'] = record['marker'] + '\n' + self.before['description']
        self.assertEqual(check_release_window(read, [self.flow], targets), {old.FLOW: [record['marker']]})
        with patch.dict(self.flow['steps'][3], instructions='预演后原步骤漂移'), self.assertRaises(CommandError):
            check_release_window(read, [self.flow], targets)
        with patch.dict(self.target[3], instructions='未验版本'), self.assertRaises(CommandError):
            check_release_window(read, [self.flow], targets)
        with patch.dict(self.post, content='改写过的原帖'), self.assertRaises(CommandError):
            check_release_window(read, [self.flow], targets)
        self.assertEqual(self.w.writes, [])

    def prepare_publication(self):
        definition = load_json(CONFIG / 'workflows/engineering.json')
        definition['steps'][3]['instructions'] = self.target[3]['instructions']
        agents = {a['handler']['id']: b['handler']['id'] for a, b in zip(definition['steps'], self.target)
                  if (a.get('handler') or {}).get('type') == 'agent'}
        self.w.card['status_category'] = 'blocked'
        marker = self.plan()['marker']
        self.flow.update(name=definition['name'], description=marker + '\n' + self.flow['description'])
        current = deepcopy(self.flow)
        self.updates = []

        def client(*args, **kwargs):
            if args[:2] == ('issue', 'list'):
                fields = args[-1].split(',')
                return dict(total=1, offset=0, has_more=False, issues=[{k: self.w.card[k] for k in fields}])
            if args[:2] == ('issue', 'comment'):
                return [self.post]
            if args[:2] == ('workflow', 'get'):
                return deepcopy(self.flow)
            if args[:2] == ('issue-status', 'list'):
                return [dict(key='delivery', name='Delivery', category='started', is_system=False)]
            if args[:2] == ('workflow', 'update'):
                self.updates.append(args[2])
                self.flow['description'] = args[args.index('--description') + 1]
                self.flow['steps'] = json.loads(Path(args[args.index('--steps-file') + 1]).read_text())
                return
            return self.read(*args)
        client.workspace = old.WS
        plan = plan_statuses(client, workflow_steps(definition, agents), current)
        markers = check_release_window(client, [current], {old.FLOW: self.target})[old.FLOW]
        self.assertEqual(markers, [marker])

        def publish(transfers=markers, verify_package=None):
            apply_workflow(client, agents, definition, current, status_plan=plan, transfers=transfers,
                           verify_package=verify_package)
        return publish

    def test_property_changed_after_preview_never_updates_workflow(self):
        publish = self.prepare_publication()
        self.w.card['properties']['p'] = 'new'
        self.w.card['revision'] += 1
        self.w.events.append(old.activity('property_changed', 17, property_id='p',
                                          op='set', property_type='text', value='new'))
        with self.assertRaisesRegex(ValueError, '登记后属性已变化'):
            self.plan()
        with self.assertRaisesRegex(CommandError, old.UID + '.*登记后属性已变化'):
            publish()
        self.assertEqual(self.updates, [])
        self.assertEqual(self.w.writes, [])
        self.assertEqual(self.w.data, self.original)

    def test_publication_rechecks_original_run_and_revision(self):
        publish = self.prepare_publication()
        for obj, delta in ((self.w.first, dict(status='failed')), (self.w.first, dict(started_at=old.stamp(9))),
                           (self.w.card, dict(revision=self.w.card['revision'] + 1))):
            with self.subTest(delta=delta), patch.dict(obj, delta):
                with self.assertRaises(ValueError):
                    self.plan()
                with self.assertRaises(CommandError):
                    publish()
        with self.assertRaisesRegex(CommandError, '接管清单变化'):
            publish(transfers=[])
        with self.assertRaisesRegex(CommandError, '操作包复核'):
            publish()
        self.assertEqual(self.updates, [])
        verify = Mock()
        publish(verify_package=verify)
        verify.assert_called_once_with()
        self.assertEqual(self.updates, [old.FLOW])
        self.assertTrue(self.plan()['installed'])
        self.assertEqual(self.w.writes, [])
        self.assertEqual(self.w.data, self.original)

    def test_split_wait_has_one_reply_across_update_and_rollback(self):
        w = split.Wait()
        self.addCleanup(w.doCleanups)
        w.setUp()
        native = w.call
        flow = dict(id='flow', workspace_id='ws', is_default=False, steps=engineering('owner'))
        def call(*args, **kw):
            if args[:2] == ('project', 'workflow'):
                return dict(workflow=flow)
            result = native(*args, **kw)
            if args[:2] == ('issue', 'get'):
                result.update(metadata=w.value.copy(), description_revision=0)
            return result
        with patch.object(wait, 'client', side_effect=call):
            w.start()
            w.prior_format()
            w.revision -= 1  # 此时尚无答复
            original = deepcopy(w.value)
            reg = json.loads(next(iter(original.values())))
            at = datetime.fromisoformat(reg['registered'])
            def stamp(n):
                return (at + timedelta(seconds=n)).isoformat()
            for event, n in zip(w.events, (-3, 1)):
                event['created_at'] = stamp(n)
            w.root.update(source_task_id='first', created_at=stamp(-1))
            run = dict(id='first', status='completed', issue_id='issue', workspace_id='ws',
                       agent_id='owner', created_at=stamp(-2), completed_at=stamp(2))
            def read(*args):
                if args[:2] == ('issue', 'runs'):
                    return [run]
                if args[:2] == ('issue', 'timeline'):
                    return deepcopy(w.events)
                if args[:2] == ('issue', 'comment'):
                    return [w.root]
                return call(*args)
            target = deepcopy(flow['steps'])
            target[3]['instructions'] = '新步骤'
            preview = wait_transfer.preview(read, 'ws', 'issue', target, at + timedelta(seconds=4))
            self.assertFalse(preview['dispatch'])
            self.assertEqual(w.value, original)
            w.revision += 1
            with patch.dict(flow, steps=target):
                w.reject()
                flow['description'] = preview['marker']
                w.recovered()
            self.assertTrue(wait.handle(w.args)['read_only'])
            self.assertEqual(w.writes.count('in_review'), 1)
            self.assertTrue(original.items() <= w.value.items())

    @contextmanager
    def general_publication(self, on_update=None):
        w = split.Wait()
        self.addCleanup(w.doCleanups)
        w.setUp()
        w.stage = 'in_progress'
        project = dict(id='project', workspace_id='ws', workflow_id=old.FLOW, lead_type='agent',
                       lead_id='owner', archived_at=None)
        source = load_json(CONFIG / 'workflows/general.json')['steps']
        for row in source:
            row.setdefault('handler', {'type': 'none'})
        target = deepcopy(source)
        source[1]['instructions'] = '旧版原帖等待'
        marker = '[workbench workflow key: kit-general]'
        flow = dict(name='General', id=old.FLOW, workspace_id='ws', is_default=False, description=marker,
                    project_ids=['project'], steps=source)
        native = w.call
        def call(*args, **kw):
            if args[:2] == ('project', 'workflow'):
                return dict(workflow=deepcopy(flow))
            if args[:2] == ('project', 'get'):
                return deepcopy(project)
            result = native(*args, **kw)
            if args[:2] == ('issue', 'get'):
                result.update(metadata=w.value.copy(), description_revision=0, status_category='blocked')
            return result

        with patch.object(wait, 'client', side_effect=call):
            self.assertEqual(wait.handle(w.args)['resume'], 'in_progress')
            w.prior_format()
            w.writes.clear()
            original = deepcopy(w.value)
            reg = json.loads(next(iter(original.values())))
            at = datetime.fromisoformat(reg['registered'])
            def stamp(n):
                return (at + timedelta(seconds=n)).isoformat()
            for event, n in zip(w.events, (-3, 1)):
                event['created_at'] = stamp(n)
            w.root.update(source_task_id='first', created_at=stamp(-1))
            run = dict(id='first', status='completed', issue_id='issue', workspace_id='ws',
                       agent_id='owner', created_at=stamp(-2), completed_at=stamp(2))

            updates, replies = [], []

            def read(*args, **kwargs):
                if args[:2] == ('workflow', 'list'):
                    return [deepcopy(flow)]
                if args[:2] == ('workflow', 'get'):
                    return deepcopy(flow)
                if args[:2] == ('workflow', 'update'):
                    updates.append(args[2])
                    flow['description'] = args[args.index('--description') + 1]
                    flow['steps'] = json.loads(Path(args[args.index('--steps-file') + 1]).read_text())
                    for step in flow['steps']:
                        step.setdefault('handler', {'type': 'none'})
                    if on_update:
                        on_update()
                    return
                if args[:2] == ('issue', 'list'):
                    card = call('issue', 'get', 'issue')
                    fields = args[-1].split(',')
                    return dict(offset=0, total=1, has_more=False, issues=[{k: card[k] for k in fields}])
                if args[:2] == ('issue', 'runs'):
                    return [] if '--active' in args else [run]
                if args[:2] == ('issue', 'timeline'):
                    return deepcopy(w.events)
                if args[:2] == ('issue', 'comment'):
                    self.assertEqual(args[4:], ('--thread', w.root['id'], '--full'))
                    return [w.root, *replies]
                return call(*args)
            read.workspace = 'ws'
            def plan(steps):
                return wait_transfer.preview(read, 'ws', 'issue', steps, at + timedelta(seconds=4))
            before = plan(source)
            preview = plan(target)
            self.assertFalse(preview['dispatch'])
            self.assertEqual(before['marker'], preview['before'])
            self.assertNotEqual(before['marker'], preview['marker'])
            with self.assertRaises(CommandError):
                check_release_window(read, [flow], {old.FLOW: target})
            flow['description'] = preview['marker'] + '\n' + marker
            self.assertEqual(check_release_window(read, [flow], {old.FLOW: target}), {old.FLOW: [preview['marker']]})
            for obj, fields in ((project, dict(lead_id='other')), (project, dict(archived_at=stamp(3))),
                                (project, dict(workflow_id='other')), (project, dict(lead_type='member')),
                                (target[2], dict(handler={'type': 'agent', 'id': 'owner'}))):
                with self.subTest(fields=fields), patch.dict(obj, fields):
                    with self.assertRaises(ValueError):
                        plan(target)
                    with self.assertRaises(CommandError):
                        check_release_window(read, [flow], {old.FLOW: target})
            current = deepcopy(flow)
            definition = load_json(CONFIG / 'workflows/general.json')

            def publish():
                verify = Mock()
                apply_workflow(read, {}, definition, current, transfers=[preview['marker']], verify_package=verify)
                verify.assert_called_once_with()

            with patch.object(w, 'owner', 'other'), self.assertRaises(CommandError):
                publish()
            with patch.dict(project, lead_id='other'), self.assertRaises(CommandError):
                publish()
            w.rules.append(dict(kind='event', mode='once', enabled=True))
            with self.assertRaises(CommandError):
                check_release_window(read, [flow], {old.FLOW: target})
            with self.assertRaises(CommandError):
                publish()
            self.assertEqual(updates, [])
            self.assertTrue(w.rules.pop()['enabled'])
            yield SimpleNamespace(w=w, flow=flow, current=current, project=project, original=original,
                                  target=target, plan=lambda: plan(target), publish=publish, replies=replies,
                                  updates=updates, stamp=stamp)

    @contextmanager
    def general_transfer(self):
        with self.general_publication() as p:
            w = p.w
            p.publish()
            self.assertEqual(p.updates, [old.FLOW])
            self.assertEqual(p.flow['steps'], p.target)
            self.assertTrue(p.plan()['installed'])
            self.assertEqual(w.value, p.original)
            self.assertFalse(w.writes)
            w.run, w.args.action = 'second', 'resume'
            w.reply['created_at'] = p.stamp(5)
            w.revision += 1
            w.trigger.update(kind='comment', attempt=1, trigger_comment_id='reply', delivered_comment_ids=['reply'])
            yield w, p.flow, p.current, p.project, p.original

    def add_split_review(self, p):
        ask = dict(p.w.root, id='ask', parent_id=p.w.root['id'], content='请核实', created_at=p.stamp(3))
        receipt = dict(ask, id='audit', parent_id='ask', author_id='other', source_task_id='assess',
                       created_at=p.stamp(4), content='复核结果\nKit upstream v1 ' + 'f' * 64)
        p.replies.extend([ask, receipt])
        p.w.revision += 2

    def test_split_receipt_invalidates_preapproved_general_transfer(self):
        with self.general_publication() as p:
            self.add_split_review(p)
            for parent in ('ask', 'thread', 'wrong'):
                with self.subTest(parent=parent), patch.dict(p.replies[-1], parent_id=parent):
                    with self.assertRaisesRegex(ValueError, '拆分重审'):
                        p.plan()
                    with self.assertRaisesRegex(CommandError, '拆分重审'):
                        p.publish()
            self.assertEqual(p.updates, [])
            self.assertEqual(p.flow, p.current)
            self.assertEqual(p.w.value, p.original)
            self.assertFalse(p.w.writes)

    def test_truncated_review_cannot_prove_wait_is_clear(self):
        with self.general_publication() as p:
            self.add_split_review(p)
            p.replies[-1].update(content='复核结果', content_truncated=True)
            with self.assertRaisesRegex(ValueError, '线程内容不完整'):
                p.plan()
            with self.assertRaisesRegex(CommandError, '线程内容不完整'):
                p.publish()
            self.assertEqual(p.updates, [])

    def test_split_receipt_during_workflow_write_stops_readback(self):
        # 模拟最后一次读取后才到达。回读须报错，不能把这次切换当成已核实。
        with self.general_publication(on_update=lambda: self.add_split_review(p)) as p:
            with self.assertRaisesRegex(CommandError, '拆分重审'):
                p.publish()
            self.assertEqual(p.updates, [old.FLOW])
            self.assertEqual(p.w.value, p.original)
            self.assertFalse(p.w.writes)

    def test_general_project_lead_transfer_preserves_original_wait(self):
        with self.general_transfer() as (w, flow, current, project, original):
            with patch.dict(w.trigger, clear=True):
                w.reject()
            for drift in (dict(coalesced_comment_ids=['other']), dict(supplement_comment_ids=['other']),
                          dict(attempt=2), dict(attribution=dict(rerun_of_task_id='first'))):
                with self.subTest(drift=drift), patch.dict(w.trigger, drift):
                    w.reject()
            with patch.dict(w.reply, revision=2):
                w.reject()
            confirm = wait.confirm_card

            def extra_delivery(*args):
                with patch.dict(w.trigger, delivered_comment_ids=['reply', 'other']):
                    return confirm(*args)

            with patch.object(wait, 'confirm_card', side_effect=extra_delivery):
                w.reject()
            self.assertFalse(w.writes)
            with patch.dict(project, lead_id='other'):
                w.reject()
            self.assertEqual(wait.handle(w.args)['status'], 'in_progress')
            w.run = 'third'
            self.assertTrue(wait.handle(w.args)['read_only'])
            flow.update(current)
            self.assertTrue(wait.handle(w.args)['read_only'])
            self.assertEqual(w.writes, ['consume', 'dispatch', 'seal', 'in_progress'])
            self.assertTrue(original.items() <= w.value.items())

    def test_general_late_delivery_preserves_receipts_and_stops_before_transition(self):
        steps = ['consume', 'dispatch', 'seal']
        for field in ('supplement_comment_ids', 'delivered_comment_ids'):
            for index, step in enumerate(steps):
                with self.subTest(field=field, step=step), self.general_transfer() as (w, flow, current, _, original):
                    client = wait.client

                    def deliver(*args, **kwargs):
                        result = client(*args, **kwargs)
                        if args[:3] == ('issue', 'metadata', 'set') and w.writes[-1] == step:
                            w.trigger[field] = w.trigger.get(field, []) + ['other']
                        return result

                    with patch.object(wait, 'client', side_effect=deliver), self.assertRaises(wait.CommandError):
                        wait.handle(w.args)
                    self.assertEqual(w.stage, 'blocked')
                    self.assertEqual(w.writes, steps[:index + 1])
                    self.assertTrue(original.items() <= w.value.items())
                    saved = deepcopy(w.value)
                    w.reject()
                    flow.update(current)
                    w.reject()
                    self.assertEqual(w.value, saved)

    def test_general_interrupted_consumer_rechecked_before_continuation(self):
        with self.general_transfer() as (w, flow, current, _, original):
            consumer = w.call('issue', 'runs', 'issue', '--active')[0]
            consumer['status'] = 'failed'
            w.interrupt('after_consume')
            self.assertEqual(w.writes, ['consume'])
            w.trigger.clear()
            w.trigger.update(kind='direct', attempt=1)
            client = wait.client

            def history(*args, **kwargs):
                if args == ('issue', 'runs', 'issue'):
                    return [consumer]
                return client(*args, **kwargs)

            with patch.object(wait, 'client', side_effect=history):
                with patch.dict(consumer, supplement_comment_ids=['other']):
                    w.reject()
                    with patch.dict(flow, current):
                        w.reject()
                for fields in (dict(supplement_comment_ids=['other']), dict(attempt=2),
                               dict(rerun_of_task_id='second')):
                    with patch.dict(w.trigger, fields):
                        w.reject()
                self.assertEqual(wait.handle(w.args)['status'], 'in_progress')
            self.assertEqual(w.writes, ['consume', 'dispatch', 'seal', 'in_progress'])
            self.assertTrue(original.items() <= w.value.items())

    def test_general_delivery_after_transition_stops_then_only_reads_back(self):
        with self.general_transfer() as (w, _, _, _, original):
            client = wait.client

            def deliver(*args, **kwargs):
                result = client(*args, **kwargs)
                if args[:2] == ('issue', 'status'):
                    w.trigger['supplement_comment_ids'] = ['other']
                return result

            with patch.object(wait, 'client', side_effect=deliver), self.assertRaises(wait.CommandError):
                wait.handle(w.args)
            self.assertEqual(w.stage, 'in_progress')
            w.run = 'third'
            w.trigger.clear()
            self.assertTrue(wait.handle(w.args)['read_only'])
            self.assertEqual(w.writes, ['consume', 'dispatch', 'seal', 'in_progress'])
            self.assertTrue(original.items() <= w.value.items())

    def test_completed_single_key_with_sender_and_history(self):
        self.enable_reply()
        w = self.w
        w.resume()
        w.run.update(status='completed', completed_at=old.stamp(6100))
        self.read.runs = w.runs
        self.assert_released(self.read)
        with patch.dict(w.events[-1], actor_id='someone'):
            self.assert_held(self.read)
        with patch.dict(w.run, completed_at=old.stamp(100)):
            self.assert_held(self.read)
        with patch.dict(w.data):
            del w.data[next(k for k, v in w.data.items() if 'sealed' in json.loads(v))]
            self.assert_held(self.read)

    def assert_held(self, read):
        batch = read.scan()
        self.assertEqual(batch['conflicts'], [read.uid])
        self.assertFalse(batch['candidates'])
        with self.assertRaises(CommandError):
            check_release_window(read, [read.flow])

    def assert_released(self, read):
        original = deepcopy(read.card['metadata'])
        batch = read.scan()
        self.assertFalse(batch['conflicts'])
        candidate, = batch['candidates']
        self.assertEqual(candidate['issue'], read.uid)
        self.assertEqual(candidate['reason'], 'stalled')
        self.assertFalse(batch['dispatch'])
        self.assertEqual(check_release_window(read, [read.flow]), {})
        self.assertEqual(read.card['metadata'], original)

    def test_prior_split_registration_with_seal_does_not_block_next_stage(self):
        w = split.Wait()
        self.addCleanup(w.doCleanups)
        w.setUp()
        w.general = True
        w.start()
        w.recovered()
        card = w.call('issue', 'get', 'issue')
        card.update(labels=[], properties={}, description_revision=0, metadata=w.value)
        flow = w.call('project', 'workflow', 'get', 'project')['workflow']
        flow.update(project_ids=['project'], description='[workbench workflow key: kit-general]')
        reg = json.loads(next(iter(w.value.values())))
        at = datetime.fromisoformat(reg['registered'])
        def stamp(n):
            return (at + timedelta(seconds=n)).isoformat()
        for event, seconds in zip(w.events, (-2, 1, 6)):
            event['created_at'] = stamp(seconds)
        runs = [dict(id=name, status='completed', issue_id='issue', workspace_id='ws', agent_id='owner',
                     created_at=stamp(n), started_at=stamp(n), completed_at=stamp(n+4))
                for name, n in [('first', -1), ('second', 4)]]
        read = History(card, flow, runs, w.events)
        self.assert_released(read)
        card['status'] = 'in_progress'
        w.events.append(dict(id='later', action='status_changed', created_at=stamp(10),
                             details={'from': 'in_review', 'to': 'in_progress'}))
        self.assert_released(read)
        with patch.dict(w.value, {'kit_external_wait.next': json.dumps(dict(reg, revision=10, anchor='later'))}):
            self.assert_held(read)
        with patch.dict(w.value):
            key = next(k for k, v in w.value.items() if 'sealed' in json.loads(v))
            w.value[key] = json.dumps(dict(sealed='wrong'))
            self.assert_held(read)
        self.assertEqual(w.writes.count('in_review'), 1)
