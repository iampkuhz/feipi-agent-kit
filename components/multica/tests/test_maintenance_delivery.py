"""隔离验证。合成发布端只允许一次创建，合成业务卡只允许原卡换列和一次条件。"""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_maintenance as fixtures
from lib.cli import CommandError
from lib.maintenance import _run
from lib.maintenance_checks import advance, local_gate
from lib.maintenance_delivery import (DefinitionWriter, admin_publication, deliver, ledger_snapshot,
                                      operator_ledger, publication, writer_device)
from lib.maintenance_recovery import binding, fingerprint
from lib.maintenance_release import preview


class Delivery(unittest.TestCase):
    def test_local_code_delivery_cannot_close_from_artifact_alone(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'local-delivery.json').write_text('{}')
            # 不依赖宿主 umask 拒绝访问。固定为私有绑定，明确模拟无效项目入口。
            (root / 'local-delivery.json').chmod(0o600)
            (root / 'project-run').write_text('')
            def resources(*args):
                return [dict(resource_type='local_directory', resource_ref=dict(local_path=str(root / 'repo')))]
            card = dict(project_id='project')
            record = dict(scope='implement', artifact='candidate')
            with self.assertRaises(ValueError):
                local_gate(resources, card, 'run', record)
            local_gate(resources, card, 'run', dict(record, delivery='non_code'))
            with self.assertRaises(CommandError):
                local_gate(lambda *args: [], card, 'run', dict(record, delivery='local'))

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.c = fixtures.Cloud()
        root = Path(self.temp.name).resolve()
        self.enterContext(patch('lib.maintenance_delivery.operator_data', return_value=root))
        self.enterContext(patch.dict(os.environ, FEIPI_DATA_DIR=str(root)))
        self.ledger = operator_ledger(self.c.workspace)
        self.ledger.touch(mode=0o600)
        db = sqlite3.connect(self.ledger)
        db.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, expected TEXT, result TEXT)')
        db.close()
        self.plan = preview(self.c, self.c.pid)
        self.request = self.prepare(self.plan)
        for key in ('check_operator', 'verify_checkout'):
            hook = patch('lib.maintenance_delivery.' + key)
            setattr(self, key, hook.start())
            self.addCleanup(hook.stop)
        hook = patch('builtins.input', side_effect=AssertionError('无需用户操作'))
        hook.start()
        self.addCleanup(hook.stop)

    def prepare(self, plan, **extra):
        helper = fixtures.Release()
        helper.cloud = self.c
        auth = helper.approval(plan)
        auth['review'].update(expected=plan['expected'], issue='card', description='scope',
                              projects=list(auth['projects']), main='merge')
        return dict(auth, grant=dict(issue='card', description='scope'), plan=plan, **extra)

    def submit(self, request=None, writer=lambda c, r, s: c):
        return deliver(self.c, request or self.request, self.ledger, writer=writer)

    def admin(self, request=None, operation='release', mode='apply'):
        self.c.config_path = self.ledger.parent / 'config.json'
        path = self.ledger.parent / 'approval.json'
        path.write_text(json.dumps(request or self.request))
        path.chmod(0o600)
        args = SimpleNamespace(operation=operation, approval=path, request=path,
                               project=self.c.pid, rollback=mode == 'rollback', mode=mode)
        with patch('lib.maintenance.Multica', return_value=self.c), patch('lib.maintenance.verify_checkout'), \
                patch('lib.maintenance.in_task_context', return_value=False), patch('lib.routes.verify_checkout'), \
                patch('lib.maintenance_delivery.writer_device'), patch('lib.maintenance_delivery.sole_operator'):
            return _run(args)

    def pending(self):
        with closing(sqlite3.connect(self.ledger)) as db:
            return db.execute('SELECT count(*) FROM jobs WHERE result IS NULL').fetchone()[0]

    def lost_create(self, start, follow):
        hidden = []
        call = self.c.call

        def delay(*args):
            result = call(*args)
            if args[:2] == ('workflow', 'create'):
                self.assertEqual(self.pending(), 1)
                hidden.append(self.c.flows.pop())
                raise TimeoutError()
            return result

        with patch.object(self.c, 'call', side_effect=delay):
            with self.assertRaises((CommandError, TimeoutError)):
                start()
            for retry in (follow, start, self.submit, lambda: self.admin(self.another_candidate())):
                with self.assertRaises(CommandError):
                    retry()
                self.assertEqual(self.pending(), 1)
        self.assertEqual(self.c.writes, ['publish'])
        self.c.flows.extend(hidden)
        result = start()
        self.assertEqual(self.pending(), 0)
        self.assertEqual(start(), result)
        self.assertEqual(self.submit()['receipt'], result.get('receipt', result))
        self.assertEqual(self.c.writes, ['publish'])

    def test_admin_timeout_then_delivery_only_observes(self):
        # 终端没有任务端的 plan，需要从账本恢复原预览。
        approval = {k: v for k, v in self.request.items() if k not in ('grant', 'plan')}
        self.lost_create(lambda: self.admin(approval), self.submit)

    def test_delivery_timeout_then_admin_cannot_create(self):
        self.lost_create(self.submit, self.admin)

    def test_admin_process_exit_then_delivery_confirms_original(self):
        call = self.c.call
        received = self.ledger.parent / 'received.json'

        def stop(*args):
            result = call(*args)
            if args[:2] == ('workflow', 'create'):
                received.write_text(json.dumps(result))
                os._exit(79)
            return result

        child = os.fork()
        if not child:
            try:
                with patch.object(self.c, 'call', side_effect=stop):
                    self.admin()
            finally:
                os._exit(90)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), 79)
        self.assertEqual(self.pending(), 1)
        for retry in (self.submit, self.admin):
            with self.assertRaises(CommandError):
                retry()
        self.c.flows.append(json.loads(received.read_text()))
        self.assertEqual(self.submit()['receipt'], self.admin())
        self.assertEqual(self.pending(), 0)
        self.assertFalse(self.c.writes)

    def test_admin_preflight_and_atomic_reservation(self):
        with self.assertRaises(CommandError):
            self.admin(dict(self.request, expected='other'))
        self.assertEqual(self.pending(), 0)
        with closing(sqlite3.connect(self.ledger)) as db:
            db.execute("CREATE TRIGGER stop BEFORE INSERT ON jobs BEGIN SELECT RAISE(ABORT,'stop'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.admin()
        self.assertEqual(self.pending(), 0)
        self.assertFalse(self.c.writes)

    def test_previous_pending_is_untouched(self):
        with closing(sqlite3.connect(self.ledger)) as db:
            db.execute("INSERT INTO jobs VALUES('historic','switch',NULL)")
            db.commit()
            for retry in (self.admin, self.submit, lambda: self.admin(self.request, 'routes')):
                with self.assertRaisesRegex(CommandError, '未确认的发布'):
                    retry()
            self.assertEqual(db.execute('SELECT * FROM jobs').fetchall(), [('historic', 'switch', None)])
        self.assertFalse(self.c.writes)

    def test_admin_switch_and_rollback_replay(self):
        self.admin()
        switch = self.prepare(preview(self.c, self.c.pid))
        receipt = self.admin(switch)
        self.assertEqual(receipt, self.admin(switch))
        rollback = self.prepare(preview(self.c, self.c.pid, True), switch_receipt=receipt,
                                side_effects_checked=True)
        self.assertEqual(self.admin(rollback, mode='rollback'), self.admin(rollback, mode='rollback'))
        with self.assertRaises(CommandError):
            self.admin(switch)
        self.assertEqual(len(self.c.writes), 3)

    def test_route_partial_readback_does_not_start_next_step(self):
        from lib.routes import route
        state = dict(kind='daily', project='p', agent='a', name='agent', instructions=False, owner=None,
                     source=None, target='general', current=None, count=0)
        req = dict(self.request, project='p')
        call = self.c.call
        writes = []

        def delay(*args):
            if args[:2] == ('project', 'update'):
                writes.append(args)
                self.assertEqual(self.pending(), 1)
                raise TimeoutError()
            return call(*args)

        with patch('lib.routes.snapshot', side_effect=lambda *a: deepcopy(state)), \
                patch.object(self.c, 'call', side_effect=delay):
            req['expected'] = route(self.c, req, 'plan')['expected']
            with self.assertRaises(TimeoutError):
                self.admin(req, 'routes')
            for retry in (lambda: self.admin(req, 'routes'), self.submit, self.admin):
                with self.assertRaises(CommandError):
                    retry()
            state['owner'] = 'a'
            with self.assertRaisesRegex(CommandError, '部分路由'):
                self.admin(req, 'routes')
            self.assertEqual(self.pending(), 0)
            self.assertEqual(len(writes), 1)
            self.assertFalse(self.c.writes)

    def route_fixture(self, *, owner=None, kind='daily', faults=(), stop_at_owner=False):
        from lib.routes import route
        state = dict(kind=kind, project='p', agent='a', name='agent', instructions=False, owner=owner,
                     source=None, target='general', current=None, count=0, protected='original')
        req = dict(deepcopy(self.request), project='p')
        # 夹具中的旧 expected 属于定义发布，路由按各轮预览独立审批。
        req['review'].pop('expected')
        call = self.c.call
        writes = []

        def send(*args):
            if '--dry-run' in args:
                return call(*args)
            writes.append(args)
            self.assertEqual(self.pending(), 1)
            if args[1] == 'update':
                state['owner'] = 'a' if args[-1] else None
            else:
                state['current'] = None if args[-1] == 'default' else args[-1]
            if len(writes) in faults:
                raise TimeoutError()

        def replan():
            req['expected'] = route(self.c, req, 'plan')['expected']

        self.enterContext(patch('lib.routes.snapshot', side_effect=lambda *a: deepcopy(state)))
        self.enterContext(patch.object(self.c, 'call', side_effect=send))
        replan()
        if 1 in faults and owner is None:
            with self.assertRaises(TimeoutError):
                self.admin(req, 'routes')
            with self.assertRaisesRegex(CommandError, '部分路由'):
                self.admin(req, 'routes')
            self.assertEqual(self.pending(), 0)
            self.assertEqual(len(writes), 1)
            if stop_at_owner:
                return state, req, writes, replan
            replan()
            with self.assertRaisesRegex(CommandError, '独立复核'):
                self.admin(req, 'routes')
            req['review']['evidence'] = 'continue after owner set'
        if 2 in faults and owner is None:
            with self.assertRaises(TimeoutError):
                self.admin(req, 'routes')
        receipt = self.admin(req, 'routes')
        self.assertEqual(self.admin(req, 'routes'), receipt)
        self.assertEqual(len(writes), 2 if owner is None else 1)
        req.update(rollback=True, receipt=receipt, side_effects_checked=True)
        replan()
        return state, req, writes, replan, lambda: self.admin(req, 'routes', 'rollback')

    def test_resume_after_adding_owner_retains_original_ownership_through_all_four_interruptions(self):
        state, req, writes, replan, rollback = self.route_fixture(faults=(1, 2, 3, 4))
        self.assertIsNone(req['receipt']['before']['owner'])
        self.assertNotEqual(req['receipt']['owner_step'], req['receipt']['operation'])
        with self.assertRaises(TimeoutError):
            rollback()
        with self.assertRaisesRegex(CommandError, '部分路由'):
            rollback()
        replan()
        req['review']['evidence'] = 'clear after restoring default'
        with self.assertRaises(TimeoutError):
            rollback()
        for _ in range(2):
            self.assertEqual(rollback()['after'], req['receipt']['before'])
        self.assertIsNone(state['owner'])
        self.assertEqual(len(writes), 4)
        self.assertEqual(self.pending(), 0)

    def test_owner_step_preview_reads_committed_state_without_claiming_publication(self):
        state, req, writes, replan = self.route_fixture(faults=(1,), stop_at_owner=True)
        with publication(self.c.workspace, self.ledger) as writer:
            writer.execute('DELETE FROM route_cycles')
            replan()
            with ledger_snapshot(self.c.workspace) as reader:
                self.assertEqual(reader.execute('SELECT count(*) FROM route_cycles').fetchone(), (1,))
                with self.assertRaises(sqlite3.OperationalError):
                    reader.execute('DELETE FROM route_cycles')
        req['review']['evidence'] = 'continue after owner set'
        self.assertIsNone(self.admin(req, 'routes')['before']['owner'])
        self.assertEqual(state['current'], 'general')
        self.assertEqual(len(writes), 2)

    def test_owner_step_drift_or_missing_proof_never_becomes_a_new_apply(self):
        state, req, writes, replan = self.route_fixture(faults=(1,), stop_at_owner=True)
        req['review']['evidence'] = 'continue after owner set'
        with patch.dict(state, protected='changed'):
            replan()
            with self.assertRaisesRegex(CommandError, '原账本'):
                self.admin(req, 'routes')
        replan()
        with closing(sqlite3.connect(self.ledger)) as db:
            db.execute('DELETE FROM route_cycles')
            db.commit()
        for attempt in (replan, lambda: self.admin(req, 'routes')):
            with self.assertRaisesRegex(CommandError, '保留现场'):
                attempt()
        self.assertEqual(len(writes), 1)
        self.assertEqual(self.pending(), 0)
        self.assertEqual(state['owner'], 'a')

    def test_owner_step_requires_both_confirmations_before_rollback(self):
        state, req, writes, _, rollback = self.route_fixture(faults=(1,), kind='news')
        with closing(sqlite3.connect(self.ledger)) as db:
            db.execute('DELETE FROM admin_intents WHERE operation=?', (req['receipt']['owner_step'],))
            db.commit()
        with self.assertRaisesRegex(CommandError, '原账本'):
            rollback()
        self.assertEqual(len(writes), 2)
        self.assertEqual(state, req['receipt']['after'])
        self.assertEqual(self.pending(), 0)

    def test_route_interrupted_at_second_step_and_rollback(self):
        state, req, writes, _, rollback = self.route_fixture(faults=(2,))
        for _ in range(2):
            self.assertEqual(rollback()['after'], req['receipt']['before'])
        self.assertEqual(len(writes), 4)
        self.assertEqual(self.pending(), 0)

    def test_rollback_replans_only_the_missing_owner_change(self):
        state, req, writes, replan, rollback = self.route_fixture(faults=(3, 4))
        with self.assertRaises(TimeoutError):
            rollback()
        self.assertEqual(self.pending(), 1)
        original = req['expected']
        replan()
        with self.assertRaisesRegex(CommandError, '未确认'):
            rollback()
        req['expected'] = original
        with self.assertRaisesRegex(CommandError, '部分路由'):
            rollback()
        self.assertEqual(self.pending(), 0)
        self.assertEqual(state, dict(req['receipt']['before'], owner='a'))
        replan()
        with self.assertRaisesRegex(CommandError, '独立复核'):
            rollback()
        req['review']['evidence'] = 'reviewed remaining change'
        with self.assertRaises(TimeoutError):
            rollback()
        self.assertEqual(self.pending(), 1)
        for _ in range(2):
            self.assertEqual(rollback()['after'], req['receipt']['before'])
        self.assertEqual(self.pending(), 0)
        # 外部再次设置相同负责人，也不能靠换复核材料重复清除。
        state['owner'] = 'a'
        req['review']['evidence'] = 'different evidence'
        with self.assertRaisesRegex(CommandError, '已有同一发布记录'):
            rollback()
        self.assertEqual(writes[-2:], [('project', 'workflow', 'set', 'p', 'default'),
                                      ('project', 'update', 'p', '--lead', '')])
        self.assertEqual(len(writes), 4)

    def test_unrelated_return_to_default_cannot_justify_clearing_owner(self):
        state, req, writes, replan, rollback = self.route_fixture()
        state['current'] = None
        replan()
        req['review']['evidence'] = 'new review'
        with self.assertRaisesRegex(CommandError, '原账本'):
            rollback()
        self.assertEqual(len(writes), 2)
        self.assertEqual(state['owner'], 'a')

    def test_rollback_continuation_rejects_drift_and_changed_receipt(self):
        state, req, writes, replan, rollback = self.route_fixture(kind='news', faults=(3,))
        with self.assertRaises(TimeoutError):
            rollback()
        with self.assertRaisesRegex(CommandError, '部分路由'):
            rollback()
        req['review']['evidence'] = 'new review'
        for changes in (dict(owner='other'), dict(owner=None), dict(protected='drift'), dict(count=1),
                        dict(project='other'), dict(candidate='other')):
            with self.subTest(changes=changes), patch.dict(state, changes):
                replan()
                with self.assertRaises(CommandError):
                    rollback()
        replan()
        for obj, change in ((req['receipt']['before'], dict(owner='a')),
                            (req['receipt']['after'], dict(current=None)),
                            (req, dict(side_effects_checked=False)),
                            (req['review'], dict(reviewer=req['operator']))):
            with patch.dict(obj, change), self.assertRaises(CommandError):
                rollback()
        self.assertEqual(len(writes), 3)
        self.assertEqual(rollback()['after'], req['receipt']['before'])
        self.assertEqual(len(writes), 4)

    def test_rollback_preserves_existing_owner_even_after_lost_response(self):
        state, req, writes, replan, rollback = self.route_fixture(owner='a', faults=(2,))
        with patch.dict(req['receipt']['before'], owner=None), self.assertRaisesRegex(CommandError, '原账本'):
            replan()
            rollback()
        replan()
        with self.assertRaises(TimeoutError):
            rollback()
        self.assertEqual(rollback()['after'], req['receipt']['before'])
        self.assertEqual(state['owner'], 'a')
        self.assertEqual(len(writes), 2)
        self.assertEqual(self.pending(), 0)

    def test_changed_receipt_cannot_relabel_added_owner_as_existing(self):
        state, req, writes, replan, rollback = self.route_fixture()
        with patch.dict(req['receipt']['before'], owner='a'), self.assertRaisesRegex(CommandError, '原账本'):
            replan()
            rollback()
        self.assertEqual(len(writes), 2)
        self.assertEqual(state, req['receipt']['after'])
        self.assertEqual(self.pending(), 0)

    def two_route_cycles(self, first_owner, second_owner, *, kind='daily', interrupt=False):
        state, req, writes, replan, rollback = self.route_fixture(
            owner=first_owner, kind=kind, faults=(3, 7) if interrupt else ())
        first = deepcopy(req['receipt'])
        first_plan = req['expected']
        original = {k: deepcopy(v) for k, v in req.items() if k not in ('rollback', 'receipt', 'side_effects_checked')}
        original['expected'] = fingerprint([first['before'], first['before']['target'], False])
        if interrupt:
            with self.assertRaises(TimeoutError):
                rollback()
            with self.assertRaisesRegex(CommandError, '部分路由'):
                rollback()
            replan()
            req['review']['evidence'] = 'first remainder'
        self.assertEqual(rollback()['after'], first['before'])
        self.assertEqual(rollback()['after'], first['before'])
        state['owner'] = second_owner
        start = deepcopy(state)
        for field in ('rollback', 'receipt', 'side_effects_checked'):
            del req[field]
        req['review']['evidence'] = 'second apply'
        replan()
        second = self.admin(req, 'routes')
        self.assertEqual(second['before'], start)
        self.assertEqual(second['after'], first['after'])
        self.assertNotEqual(second['operation'], first['operation'])
        # 相同现场可按第一轮原请求查回，查回不能重新激活它。
        self.assertEqual(self.admin(original, 'routes'), first)
        req.update(rollback=True, receipt=second, side_effects_checked=True)
        req['review']['evidence'] = 'second rollback'
        replan()
        self.assertNotEqual(req['expected'], first_plan)
        return state, req, writes, replan, rollback, first, first_plan

    def check_stale_route_receipt(self, first_owner, second_owner, **options):
        state, req, writes, replan, rollback, first, first_plan = self.two_route_cycles(
            first_owner, second_owner, **options)
        second = req['receipt']
        preview = req['expected']
        count = len(writes)
        with patch.dict(req, receipt=first):
            # 第二轮预览后替换回执。
            with self.assertRaisesRegex(CommandError, '原预览'):
                rollback()
            # 预览前就选用已回退的回执，且给出新的复核材料。
            replan()
            with self.assertRaisesRegex(CommandError, '仍有效'):
                rollback()
        self.assertEqual(req['expected'], preview)
        for changes in (dict(evidence='review'), dict(expected=first_plan), dict(operation=first['operation'])):
            with patch.dict(req['review'], changes), self.assertRaisesRegex(CommandError, '复核'):
                rollback()
        self.assertEqual(len(writes), count)
        self.assertEqual(state, second['after'])
        self.assertEqual(self.pending(), 0)
        req['review'].update(expected=preview, operation=second['operation'])
        self.assertEqual(rollback()['after'], second['before'])
        self.assertEqual(rollback()['after'], second['before'])
        self.assertEqual(len(writes), count + (2 if second_owner is None else 1))
        self.assertEqual(state['owner'], second_owner)

    def test_old_receipt_cannot_clear_second_cycle_existing_owner(self):
        self.check_stale_route_receipt(None, 'a')

    def test_old_receipt_cannot_preserve_second_cycle_added_owner(self):
        self.check_stale_route_receipt('a', None, kind='news')

    def test_identical_snapshots_still_require_the_current_operation(self):
        self.check_stale_route_receipt(None, None)

    def test_partial_rollback_is_bound_to_its_own_cycle(self):
        state, req, writes, replan, rollback, first, _ = self.two_route_cycles(None, None, interrupt=True)
        with self.assertRaises(TimeoutError):
            rollback()
        with self.assertRaisesRegex(CommandError, '部分路由'):
            rollback()
        req['review']['evidence'] = 'second remainder'
        with patch.dict(req, receipt=first):
            replan()
            with self.assertRaises(CommandError):
                rollback()
        self.assertEqual(len(writes), 7)
        self.assertEqual(state['owner'], 'a')
        replan()
        self.assertEqual(rollback()['after'], req['receipt']['before'])
        self.assertEqual(len(writes), 8)
        self.assertEqual(self.pending(), 0)

    def test_rollback_confirmation_failure_keeps_original_claim(self):
        state, req, writes, _, rollback = self.route_fixture()
        with closing(sqlite3.connect(self.ledger)) as db:
            db.execute("CREATE TRIGGER stop BEFORE UPDATE ON route_cycles BEGIN SELECT RAISE(ABORT,'stop'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                rollback()
            self.assertEqual(self.pending(), 1)
            self.assertEqual(db.execute('SELECT closed FROM route_cycles').fetchall(), [(None,)])
            db.execute('DROP TRIGGER stop')
            self.assertEqual(rollback()['after'], req['receipt']['before'])
            self.assertEqual(self.pending(), 0)
            self.assertEqual(db.execute('SELECT count(closed) FROM route_cycles').fetchone(), (1,))
        self.assertEqual(state['owner'], None)
        self.assertEqual(len(writes), 4)

    def monitor_client(self):
        """调度夹具与发布夹具在同一个临时工作区使用同一份真实 SQLite 账本。"""
        from test_reassessment import MonitorTests
        monitor = MonitorTests()
        monitor.setUp()
        self.addCleanup(monitor.doCleanups)
        monitor.client.config_path = self.ledger.parent / 'config.json'
        monitor.client.workspace = monitor.api.workspace = monitor.request['workspace'] = self.c.workspace
        for row in (monitor.manager, monitor.news, monitor.api.card, monitor.api.agent,
                    monitor.api.flow, monitor.api.project):
            row['workspace_id'] = self.c.workspace
        self.assertEqual(operator_ledger(monitor.client.workspace), self.ledger)
        return monitor

    def run_monitor(self, monitor, request):
        with patch.object(self, 'c', monitor.client):
            return self.admin(request, 'monitor')

    def test_monitor_pending_blocks_both_ends_until_exact_readback(self):
        monitor = self.monitor_client()
        request = monitor.approved_request()

        def lost(_):
            self.assertEqual(self.pending(), 1)
            raise TimeoutError()

        monitor.change_after_write('create', lost)
        with self.assertRaises(TimeoutError):
            self.run_monitor(monitor, request)
        with self.assertRaises(CommandError):
            self.submit()
        with closing(sqlite3.connect(self.ledger)) as db:
            saved = json.loads(db.execute('SELECT checkpoint FROM admin_intents').fetchone()[0])
            self.assertFalse({'args', 'scope', 'receipt_digest'} & saved.keys())
        # 即使能读到同名对象，没有原生创建回执也不能认领。
        for _ in range(2):
            with self.assertRaisesRegex(CommandError, '原生回执'):
                self.run_monitor(monitor, request)
        self.assertEqual((len(monitor.writes), self.pending()), (1, 1))

    def test_monitor_exit_after_reservation_keeps_both_writers_stopped(self):
        monitor = self.monitor_client()
        request = monitor.approved_request()
        with patch('lib.routes.send_review', side_effect=SystemExit), self.assertRaises(SystemExit):
            self.run_monitor(monitor, request)
        with self.assertRaisesRegex(CommandError, '原生回执'):
            self.run_monitor(monitor, request)
        with self.assertRaises(CommandError):
            self.submit()
        self.assertEqual((monitor.writes, self.pending()), ([], 1))

    def test_monitor_local_receipt_without_matching_checkpoint_cannot_resume(self):
        from lib.maintenance_delivery import AdminJournal
        monitor = self.monitor_client()
        request = monitor.approved_request()
        reserve = AdminJournal.reserve

        def interrupt(journal, checkpoint):
            if 'receipt_digest' in checkpoint:
                raise SystemExit()
            reserve(journal, checkpoint)

        with patch.object(AdminJournal, 'reserve', interrupt), self.assertRaises(SystemExit):
            self.run_monitor(monitor, request)
        with self.assertRaisesRegex(CommandError, '原生回执'):
            self.run_monitor(monitor, request)
        self.assertEqual((len(monitor.writes), self.pending()), (1, 1))

    def test_monitor_paired_receipts_resume_read_only_through_shared_ledger(self):
        from lib.routes import review_plan
        monitor = self.monitor_client()

        def interrupt(*args, **kwargs):
            if kwargs.get('written'):
                raise SystemExit()
            return review_plan(*args, **kwargs)

        for number, action in enumerate(('create', 'schedule'), 1):
            request = monitor.approved_request()
            with patch('lib.routes.review_plan', side_effect=interrupt), self.assertRaises(SystemExit):
                self.run_monitor(monitor, request)
            with self.assertRaises(CommandError):
                self.submit()
            for row, drift in ((monitor.rows[-1], {'id': 'replacement'}), (monitor.news, {'status': 'active'})):
                with patch.dict(row, drift), self.assertRaises(CommandError):
                    self.run_monitor(monitor, request)
                self.assertEqual(self.pending(), 1)
            for _ in range(2):
                self.assertEqual(self.run_monitor(monitor, request)['action'], action)
            self.assertEqual((len(monitor.writes), self.pending()), (number, 0))
        self.assertEqual(len(monitor.triggers), 1)

    def test_monitor_lost_schedule_response_keeps_pending_on_both_ends(self):
        monitor = self.monitor_client()
        self.run_monitor(monitor, monitor.approved_request())
        request = monitor.approved_request()

        def lost(_):
            raise TimeoutError()

        monitor.change_after_write('trigger-add', lost)
        with self.assertRaises(TimeoutError):
            self.run_monitor(monitor, request)
        with self.assertRaises(CommandError):
            self.submit()
        with self.assertRaisesRegex(CommandError, '原生回执'):
            self.run_monitor(monitor, request)
        self.assertEqual((len(monitor.writes), len(monitor.triggers), self.pending()), (2, 1, 1))

    def test_no_input_and_same_result(self):
        first = self.submit()
        self.assertEqual(first['status'], 'verified')
        self.assertEqual(first, self.submit())
        self.assertEqual(self.c.writes, ['publish'])
        self.assertEqual(self.c.flows[1]['project_ids'], [])
        self.check_operator.side_effect = CommandError('权限撤销')
        with self.assertRaises(CommandError):
            self.submit()

    def test_lost_receipt_after_execution(self):
        def writer(c, request, spec):
            def send(*args):
                c(*args)
                raise TimeoutError()
            return send
        response = self.submit(writer=writer)
        self.assertEqual(response, self.submit())
        self.assertEqual(self.c.writes, ['publish'])

    def another_candidate(self):
        second = deepcopy(self.request)
        second['candidate'] = second['ci']['head'] = second['review']['head'] = 'second'
        return second

    def test_split_ledgers_cannot_duplicate_or_bypass_pending_operation(self):
        other = self.ledger.with_name('other.db')
        other.write_bytes(self.ledger.read_bytes())
        other.chmod(0o600)

        def second():
            with self.assertRaisesRegex(CommandError, '原运维账本'):
                deliver(self.c, self.request, other, writer=lambda c, r, s: c)

        def writer(c, request, spec):
            second()
            with self.assertRaisesRegex(CommandError, '未确认的发布'):
                self.submit()

            def crash(*args):
                c(*args)
                raise SystemExit()

            return crash

        with self.assertRaises(SystemExit):
            self.submit(writer=writer)
        second()
        with self.assertRaisesRegex(CommandError, '未确认的发布'):
            self.submit(self.another_candidate())
        self.assertEqual(self.submit()['status'], 'verified')
        second()
        self.assertEqual(self.c.writes, ['publish'])

    def test_no_new_ledger_on_path_override_loss_or_alias(self):
        with patch.dict(os.environ, FEIPI_DATA_DIR=str(self.ledger.parent / 'other')):
            with self.assertRaisesRegex(CommandError, '分账本'):
                self.submit()
        old = self.ledger.with_name('saved')
        self.ledger.rename(old)
        with self.assertRaisesRegex(CommandError, '原运维账本'):
            self.submit()
        self.assertFalse(self.ledger.exists())
        self.ledger.symlink_to(old)
        with self.assertRaisesRegex(CommandError, '原运维账本'):
            self.submit()
        self.ledger.unlink()
        self.ledger.touch(mode=0o600)
        with self.assertRaisesRegex(CommandError, '空库'):
            self.submit()
        self.assertFalse(self.c.writes)

    def test_admin_and_task_use_same_device_and_pending_ledger(self):
        operator = dict(self.c.role, description='[workbench agent key: multica-operator-p version: 2]',
                        max_concurrent_tasks=3)
        daemon = dict(daemon_id=self.c.daemon, status='running')
        runtime = dict(self.c('runtime', 'list')[0], runtime_mode='local')

        class Terminal:
            workspace = operator['workspace_id']
            agents = [operator]

            def __call__(self, *cmd):
                return {('agent', 'list'): self.agents, ('daemon', 'status'): daemon,
                        ('runtime', 'list'): [runtime]}[cmd]

        terminal = Terminal()
        for agents in ([], [operator, dict(operator, id='other')]):
            with patch.object(terminal, 'agents', agents), self.assertRaisesRegex(CommandError, '唯一运维'):
                with admin_publication(terminal):
                    self.fail('缺失或重复身份不能进入')
        with patch.dict(daemon, daemon_id='other'):
            with self.assertRaisesRegex(CommandError, '跨设备'):
                writer_device(terminal, operator)
            with self.assertRaisesRegex(CommandError, '跨设备'), admin_publication(terminal):
                self.fail('其他设备不能进入')
        with admin_publication(terminal):
            with self.assertRaisesRegex(CommandError, '未确认的发布'):
                self.submit()

        def interrupt(c, request, spec):
            with self.assertRaisesRegex(CommandError, '未确认的发布'), admin_publication(terminal):
                self.fail('存在竞争写入')
            raise SystemExit()

        with self.assertRaises(SystemExit):
            self.submit(writer=interrupt)
        with self.assertRaisesRegex(CommandError, '未确认的发布'), admin_publication(terminal):
            self.fail('不能跨过未决意图')
        self.assertFalse(self.c.writes)

    def test_different_candidate_during_platform_write(self):
        entered, resume = Event(), Event()

        def writer(c, request, spec):
            entered.set()
            self.assertTrue(resume.wait(10))
            return c

        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.submit, writer=writer)
            try:
                self.assertTrue(entered.wait(10))
                with self.assertRaisesRegex(CommandError, '未确认的发布'):
                    self.submit(self.another_candidate())
                self.assertFalse(self.c.writes)
            finally:
                resume.set()
            self.assertEqual(first.result(), self.submit())
        self.assertEqual(self.c.writes, ['publish'])

    def test_crash_after_send_only_original_can_reconcile(self):
        def writer(c, request, spec):
            def send(*args):
                c(*args)
                raise SystemExit('模拟进程退出')
            return send

        with self.assertRaises(SystemExit):
            self.submit(writer=writer)
        with self.assertRaisesRegex(CommandError, '未确认的发布'):
            self.submit(self.another_candidate())
        self.assertEqual(self.submit()['status'], 'verified')
        self.assertEqual(self.c.writes, ['publish'])

    def test_ambiguous_response_never_resent(self):
        def writer(c, request, spec):
            def send(*args):
                raise TimeoutError()
            return send
        with self.assertRaises(CommandError):
            self.submit(writer=writer)
        with self.assertRaises(CommandError):
            self.submit()
        self.assertEqual(self.c.writes, [])

    def test_rejected_before_cli_is_archived_without_replaying(self):
        self.verify_checkout.side_effect = [None, CommandError('主干漂移')]
        with patch('lib.maintenance_delivery.subprocess.run') as cli:
            with self.assertRaisesRegex(CommandError, '主干漂移'):
                self.submit(writer=DefinitionWriter)
            self.verify_checkout.side_effect = None
            with self.assertRaisesRegex(CommandError, '发送前撤销'):
                self.submit(writer=DefinitionWriter)
            cli.assert_not_called()
        db = sqlite3.connect(self.ledger)
        self.addCleanup(db.close)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM jobs').fetchone(), (0,))
        audit = db.execute('SELECT expected, action, reason FROM unsent').fetchall()
        self.assertEqual(audit, [(self.plan['expected'], 'publish', 'CommandError')])
        self.assertEqual(self.submit(self.another_candidate())['status'], 'verified')
        self.assertEqual(self.c.writes, ['publish'])
        self.assertEqual(db.execute('SELECT COUNT(*) FROM unsent').fetchone(), (1,))

    def test_switch_and_rollback_reject_before_cli_then_accept_new_grant(self):
        self.submit()
        request = self.prepare(preview(self.c, self.c.pid))
        for action in ('switch', 'rollback'):
            self.assertEqual(request['action'], action)
            self.check_operator.side_effect = [None, CommandError('授权变化')]
            with patch('lib.maintenance_delivery.subprocess.run') as cli:
                with self.assertRaisesRegex(CommandError, '授权变化'):
                    self.submit(request, writer=DefinitionWriter)
                cli.assert_not_called()
            self.check_operator.side_effect = None
            request['grant']['run'] = 'new-run'
            result = self.submit(request)
            self.assertEqual(result['status'], 'verified')
            if action == 'switch':
                request = self.prepare(preview(self.c, self.c.pid, True),
                                       switch_receipt=result['receipt'], side_effects_checked=True)
        self.assertEqual(len(self.c.writes), 3)

    def test_cli_timeout_keeps_intent_even_when_definition_is_missing(self):
        self.c.cli = 'synthetic'
        with patch('lib.maintenance_delivery.subprocess.run', side_effect=TimeoutError) as cli:
            with self.assertRaisesRegex(CommandError, '停止重发'):
                self.submit(writer=DefinitionWriter)
            with self.assertRaises(CommandError):
                self.submit(writer=DefinitionWriter)
            with self.assertRaisesRegex(CommandError, '未确认的发布'):
                self.submit(self.another_candidate())
            cli.assert_called_once()
        self.assertFalse(self.c.writes)

    def test_audit_failure_does_not_release_intent(self):
        def reject(_):
            db = sqlite3.connect(self.ledger)
            try:
                db.execute("CREATE TRIGGER stop BEFORE DELETE ON jobs BEGIN SELECT RAISE(ABORT,'stop'); END")
            finally:
                db.close()
            raise CommandError('主干漂移')

        self.verify_checkout.side_effect = lambda req: reject(req) if self.verify_checkout.call_count == 2 else None
        with self.assertRaises(sqlite3.IntegrityError):
            self.submit(writer=DefinitionWriter)
        self.verify_checkout.side_effect = None
        with self.assertRaisesRegex(CommandError, '未确认的发布'):
            self.submit(self.another_candidate())
        db = sqlite3.connect(self.ledger)
        self.addCleanup(db.close)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM unsent').fetchone(), (0,))
        self.assertFalse(self.c.writes)

    def test_preconditions(self):
        for key in ('expected', 'issue', 'description', 'main', 'head', 'projects'):
            with patch.dict(self.request['review'], {key: 'stale'}), self.assertRaises(CommandError):
                self.submit()
        with patch.dict(self.request['review'], reviewer='release'), self.assertRaises(CommandError):
            self.submit()
        with patch.dict(self.request['ci'], passed=False), self.assertRaises(CommandError):
            self.submit()
        with patch.dict(self.c.role, permission_mode='public'), self.assertRaises(CommandError):
            self.submit()
        with patch.dict(self.request, candidate='other'), self.assertRaises(CommandError):
            self.submit()
        self.assertFalse(self.c.writes)

    def test_binding_event_and_safe_rollback(self):
        self.submit()
        switch = self.prepare(preview(self.c, self.c.pid))
        self.assertEqual(self.submit(switch)['status'], 'verified')
        self.assertEqual(self.c.writes, ['publish', self.c.flows[1]['id']])
        receipt = self.submit(switch)['receipt']
        rollback = self.prepare(preview(self.c, self.c.pid, True), switch_receipt=receipt,
                                side_effects_checked=True)
        self.assertEqual(self.submit(rollback)['status'], 'verified')
        after = self.submit(rollback)['receipt']['after']
        self.assertEqual(after['source'], after['previous_flow'])
        self.assertEqual(len(self.c.writes), 3)
        previous = self.submit(rollback)
        request = self.prepare(preview(self.c, self.c.pid), previous_operation=previous)
        request['review']['previous_operation'] = previous['operation']
        self.assertEqual(self.submit(request)['status'], 'verified')
        self.assertEqual(self.submit(request)['status'], 'verified')
        self.assertEqual(len(self.c.writes), 4)

    def test_writer_rejects_wrong_definition(self):
        with self.assertRaises(CommandError):
            DefinitionWriter(self.c, self.request, fixtures.definition())('workflow', 'create', '--name', 'other')


class CheckEvent(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch('lib.maintenance_checks.time', wraps=time))
        self.clock.time.return_value = 60
        self.fx = fixtures.Recovery()
        self.fx.setUp()
        self.card = self.fx.card
        self.journal = Path(self.enterContext(TemporaryDirectory())) / 'intent'
        self.workspace = self.card['workspace_id']
        self.card['description'] = '合成'
        self.record = self.fx.record
        self.source = fixtures.uid()
        self.record.update(gates_passed=False, check_source=self.source, check_expires=120,
                           workflow='v2', description=fingerprint('合成'), scope='proposal')
        self.record['origins'] = [self.fx.origin('authorize')]
        self.fx.sources = [self.fx.original('authorize', 'proposal')]
        self.other = dict(self.card, id=self.source)
        self.wakes, self.writes = [], []
        self.comment = dict(id=self.fx.request, issue_id=self.card['id'], revision=1, content='合成请求',
                            author_type='member', author_id=self.record['decider'])
        self.checkpoint = dict(current_run=self.fx.run['id'], record=self.record)
        self.comments = [self.comment]
        env = patch.dict(os.environ, MULTICA_AGENT_ID=self.fx.lead, MULTICA_TASK_ID=self.fx.run['id'])
        env.start()
        self.addCleanup(env.stop)
        current = patch('lib.maintenance_checks.current_task', side_effect=lambda: self.fx.run['id'])
        current.start()
        self.addCleanup(current.stop)

    def __call__(self, *args, **kwargs):
        if args[:3] == ('project', 'resource', 'list'):
            return []
        if not args or args[0] != 'issue':
            return super().__call__(*args, **kwargs)
        if args[1] == 'get':
            return deepcopy(self.card if args[2] == self.card['id'] else self.other)
        if args[1:3] == ('comment', 'list'):
            if args[4] == '--roots-only':
                self.assertEqual(args[3:], (self.card['id'], '--roots-only', '--summary'))
                return [dict(c, reply_count=sum(r.get('parent_id') == c['id'] for r in self.comments))
                        for c in self.comments if not c.get('parent_id')]
            self.assertEqual(args[4], '--thread')
            self.assertEqual(args[6:8], ('--tail', '30'))
            root = next(c for c in self.comments if c['id'] == args[5])
            replies = [c for c in self.comments if c.get('parent_id') == args[5]]
            if len(args) > 8:
                first = next(c for c in replies if c['id'] == args[-1])
                self.assertEqual(args[8:], ('--before', first['created_at'], '--before-id', first['id']))
                replies = replies[:replies.index(first)]
            return deepcopy([root] + replies[-30:])
        if args[1] == 'runs':
            return [self.fx.run]
        if args[1:3] == ('wakeup', 'runs'):
            return [dict(task_id=self.fx.run['id'])]
        if args[1:3] == ('wakeup', 'list'):
            return deepcopy(self.wakes)
        raise AssertionError(args)

    def write(self, client, *args):
        self.writes.append(args)
        if args[0] == 'status':
            self.assertEqual(args[1], self.card['id'])
            self.assertEqual(args[-1], '--no-start')
            self.card.update(status=args[2], revision=self.card['revision'] + 1)
        else:
            self.assertEqual(args[:3], ('wakeup', 'create', self.card['id']))
            self.assertEqual(args[args.index('--until-issue') + 1], self.source)
            self.wakes.append(dict(id=fixtures.uid(), instruction=args[-1], agent_id=self.fx.lead,
                                   mode='once', enabled=True))
        raise TimeoutError('写入后丢回执')

    def invoke(self):
        return advance(self, self.checkpoint, 60, lambda c, p: (self.fx.lead, 'v2'), self.write, self.journal,
                       sources=self.fx.sources)

    def test_recovery_rechecks_dependency_and_cannot_consume_twice(self):
        self.fx.step('blocked')
        self.record.pop('check_source')
        self.other.update(status='done', revision=8)
        wait = dict(stage='in_progress', owner=self.fx.lead, entries=1, version='v3', source=self.source,
                    kind='dependency', expires=80, on_expiry='diagnose', condition='done',
                    missing='report', evidence='receipt')
        event = dict(source=self.source, version='v3', issue=self.card['id'], run=self.fx.run['id'],
                     revision=8, kind='dependency', condition='done', delivered=True, evidence='receipt',
                     state='done', current=True, cancelled=False)
        self.record.update(wait=wait, event=event)
        for key, value in [('status', 'cancelled'), ('status', 'in_review'), ('revision', 9),
                           ('project_id', fixtures.uid())]:
            with patch.dict(self.other, {key: value}), self.assertRaises(CommandError):
                self.invoke()
        for change in (dict(run=fixtures.uid()), dict(issue=fixtures.uid()), dict(timeout=True)):
            with patch.dict(event, change), self.assertRaises(CommandError):
                self.invoke()
        for kind in ('once', 'reply'):
            with patch.dict(event, kind=kind), patch.dict(wait, kind=kind), self.assertRaises(CommandError):
                self.invoke()
        for change in (dict(owner=fixtures.uid()), dict(entries=True), dict(entries=2)):
            with patch.dict(wait, change), self.assertRaises(CommandError):
                self.invoke()
        with patch('lib.maintenance_checks.time.monotonic', side_effect=[0, 20]), self.assertRaises(CommandError):
            self.invoke()
        self.assertEqual(self.writes, [])
        self.assertEqual(self.invoke()['target'], 'in_progress')
        with self.assertRaises(CommandError):
            self.invoke()
        self.assertEqual(len(self.writes), 1)

    def test_source_drift_and_agent_impersonation_stop_before_write(self):
        for change in (dict(author_type='agent'), dict(author_id=fixtures.uid()), dict(revision=2),
                       dict(content='修订'), dict(issue_id=fixtures.uid()), dict(content_truncated=True)):
            with self.subTest(change=change), patch.dict(self.comment, change), self.assertRaises(CommandError):
                self.invoke()
        with patch.object(self.fx, 'sources', []), self.assertRaises(CommandError):
            self.invoke()
        def drift(*args):
            result = self(*args)
            if args[1:3] == ('comment', 'list'):
                self.comment['revision'] += 1
            return result
        drift.workspace = self.workspace
        with self.assertRaises(CommandError):
            advance(drift, self.checkpoint, 60, lambda c, p: (self.fx.lead, 'v2'), self.write, self.journal,
                    sources=self.fx.sources)
        self.assertEqual(self.writes, [])

    def test_actual_commands_rebound_gate(self):
        step = self.invoke()
        self.assertEqual(step['wakeup'], self.wakes[0]['id'])
        with self.assertRaises(CommandError):
            self.invoke()
        self.assertEqual(len(self.writes), 2)
        self.wakes[0]['enabled'] = False
        self.other['status'] = 'done'
        self.fx.run['id'] = self.checkpoint['current_run'] = fixtures.uid()
        self.record.update(binding=step['binding'], review_for='acceptance', gates_passed=True,
                           event=dict(issue=self.card['id'], source=self.source, current=True,
                                      version='v3', artifact='sample', revision=self.other['revision'],
                                      expires=120, evidence='ok', passed=True, timeout=False, wakeup=step['wakeup']))
        with patch.dict(self.other, status='cancelled'), self.assertRaises(CommandError):
            self.invoke()
        with patch.object(self.clock, 'time', return_value=120), self.assertRaisesRegex(CommandError, '过期'):
            self.invoke()
        self.assertEqual(self.card['status'], 'in_review')
        self.assertEqual(len(self.writes), 2)
        self.assertEqual(self.invoke()['binding']['status'], 'done')
        self.assertEqual(len(self.writes), 3)

    def test_same_run_requires_review_and_readback(self):
        self.record.pop('check_source')
        self.record.update(gates_passed=True)
        first = self.invoke()
        self.assertEqual((first['target'], first['review_for']), ('in_review', 'local'))
        self.record.update(binding=first['binding'], review_for='checks')
        with patch.dict(self.record, artifact='unreviewed'), self.assertRaises(CommandError):
            self.invoke()
        self.assertEqual(self.invoke()['target'], 'done')
        self.assertEqual([w[2] for w in self.writes], ['in_review', 'done'])

    def test_verified_check_returns_to_execution(self):
        self.record.update(remaining=['implement'])
        self.fx.sources[0] = self.fx.original('authorize', 'proposal', 'implement')
        self.record['origins'].append(self.fx.origin('authorize', scope='implement'))
        step = self.invoke()
        self.wakes[0]['enabled'] = False
        self.other['status'] = 'done'
        self.fx.run['id'] = self.checkpoint['current_run'] = fixtures.uid()
        self.record.update(binding=step['binding'], review_for='checks', gates_passed=True,
                           event=dict(issue=self.card['id'], source=self.source, current=True,
                                      version='v3', artifact='sample', revision=self.other['revision'],
                                      expires=120, evidence='ok', passed=True, timeout=False, wakeup=step['wakeup']))
        with patch.dict(self.other, status='cancelled'), self.assertRaises(CommandError):
            self.invoke()
        active = self.invoke()['binding']
        self.assertEqual(active['status'], 'in_progress')
        self.assertEqual(len(self.writes), 3)
        for field in ('event', 'check_source', 'check_expires'):
            self.record.pop(field)
        self.record.update(scope='implement', remaining=[], artifact='new', binding=active)
        next_step = self.invoke()
        self.record.update(binding=next_step['binding'], review_for='local')
        self.assertEqual(self.invoke()['binding']['status'], 'done')

    def test_command_keeps_fractional_start_when_wall_clock_rolls_back(self):
        args = SimpleNamespace(operation='advance', checkpoint=self.journal.with_name('checkpoint.json'),
                               sources=self.journal.with_name('sources.json'))
        for path, data in [(args.checkpoint, self.checkpoint), (args.sources, self.fx.sources)]:
            path.write_text(json.dumps(data))
            path.chmod(0o600)
        self.clock.time.side_effect = [119.875, 115]
        self.clock.monotonic.side_effect = [10, 10.125]
        with patch('lib.maintenance.time', self.clock), patch('lib.maintenance.Reader', return_value=self), \
                patch('lib.maintenance.scope', return_value=(self.fx.lead, 'v2')), \
                patch('lib.maintenance.advance', side_effect=lambda *a, **kw: advance(*a, write=self.write, **kw)), \
                self.assertRaisesRegex(CommandError, '未提交换列'):
            _run(args)
        self.assertFalse(self.writes)
        self.assertEqual(json.loads(args.checkpoint.with_suffix('.wait.json').read_text())['state'],
                         'expired_before_status')

    def test_expired_after_status_keeps_receipt_without_wakeup_or_replay(self):
        self.clock.time.side_effect = lambda: 120 if self.card['status'] == 'in_review' else 60
        with self.assertRaisesRegex(CommandError, '未创建唤醒'):
            self.invoke()
        receipt = json.loads(self.journal.read_text())
        self.assertEqual(receipt['state'], 'expired_before_wakeup')
        self.assertEqual(receipt['binding'], binding(self.card, self.fx.lead))
        self.assertEqual(receipt['run'], self.fx.run['id'])
        with self.assertRaises(CommandError):
            self.invoke()
        self.assertEqual(self.writes, [('status', self.card['id'], 'in_review', '--no-start')])
        self.assertEqual(self.wakes, [])

    def test_wait_intent_survives_registration_failure(self):
        with TemporaryDirectory() as directory:
            journal = Path(directory) / 'intent'
            def fail_registration(client, *args):
                if args[0] == 'wakeup':
                    raise TimeoutError()
                self.write(client, *args)
            with self.assertRaises(CommandError):
                advance(self, self.checkpoint, 60, lambda c, p: (self.fx.lead, 'v2'),
                        fail_registration, journal, sources=self.fx.sources)
            self.assertEqual(json.loads(journal.read_text())['state'], 'prepared')
            self.assertEqual(self.card['status'], 'in_review')
            self.assertEqual(len(self.wakes), 0)

    def test_lost_checkpoint_cannot_erase_registered_wait(self):
        step = self.invoke()
        self.wakes[0]['enabled'] = False
        self.other['status'] = 'cancelled'
        self.fx.run['id'] = self.checkpoint['current_run'] = fixtures.uid()
        self.record.update(binding=step['binding'], review_for='checks', gates_passed=True)
        del self.record['check_source']
        for wakes in [self.wakes, []]:
            with self.subTest(wakes=len(wakes)), patch.object(self, 'wakes', wakes), self.assertRaises(CommandError):
                self.invoke()
        self.assertEqual(self.card['status'], 'in_review')
        self.assertEqual(len(self.writes), 2)

    def test_current_delivery_task(self):
        from lib.maintenance_delivery import check_operator
        with patch('lib.maintenance_delivery.current_task', return_value='other'), \
                patch('lib.maintenance_delivery.in_task_context', return_value=True), \
                self.assertRaises(CommandError):
            check_operator(self, dict(grant=dict(run='stale')))

    def test_no_historical_card_or_other_project(self):
        with patch('lib.maintenance_checks.current_task', return_value='other'), self.assertRaises(CommandError):
            self.invoke()
        with patch.dict(self.other, project_id=fixtures.uid()), self.assertRaises(CommandError):
            self.invoke()
        with patch.dict(self.card, status='in_review'), self.assertRaises(CommandError):
            self.invoke()
        self.assertFalse(self.writes)
