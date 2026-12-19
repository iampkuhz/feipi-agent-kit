"""按 CLI 调用次数和新旧原件断言缓存边界，不依赖机器快慢。"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib import release_apply as app, release_display as display, release_state as state
from lib.cli import CommandError
from lib.release_verify import verify_packages, verify_release
import progress


class ReleaseReuse(unittest.TestCase):
    def test_idle_cards_only_reused_in_intermediate_read(self):
        calls = Counter()
        items = {uid: dict(id=uid, status='todo', project_id='p', metadata={}) for uid in ('idle', 'timer', 'wait')}
        items['wait']['metadata'] = {'kit_external_wait.a': 1}
        changed = False

        def read(*args):
            calls[args] += 1
            if args == ('autopilot', 'list'):
                return dict(autopilots=[], total=0)
            if args[:3] == ('issue', 'wakeup', 'list') and (args[-1] == 'timer' or changed):
                return [dict(id='w', issue_id=args[-1], enabled=True)]
            return []

        with patch.object(state, 'inventory', return_value=items), patch.object(
                state, 'waiting_proof', return_value=('current', 'digest')) as proof:
            before = state.window(read, {})
            self.assertEqual(state.window(read, {}, baseline=before), before)
            changed = True
            after = state.window(read, {})
        self.assertNotEqual(before.states['idle'], after.states['idle'])
        self.assertEqual(proof.call_count, 3)
        for uid, n in [('idle', 2), ('timer', 3), ('wait', 3)]:
            self.assertEqual(calls['issue', 'runs', uid, '--active'], n)
            self.assertEqual(calls['issue', 'wakeup', 'list', uid], n)
        self.assertEqual(calls['autopilot', 'list'], 3)

    def test_final_must_reread_even_initially_idle_cards(self):
        empty = state.Window({}, {}, {}, 'old')
        original = SimpleNamespace(steps=[], before=empty, projects={}, flows={})
        for changed in (False, True):
            original.steps = ['更新'] if changed else []
            job = app.Rollout.__new__(app.Rollout)
            job.client = state.ReleaseClient(Mock())
            job.projects, job.flows, job.before, job.plan = {}, {}, empty, Mock()
            fresh = state.Window({}, {'card': ({'new': {}}, {})}, {}, 'old')
            with patch.object(app, 'Rollout', return_value=job), patch.object(app, 'check_scope'), \
                    patch.object(app, 'window', return_value=fresh) as reread, patch.object(app, 'report') as report, \
                    patch.object(app, 'local_revision', return_value='sha'), self.assertRaisesRegex(CommandError, '原卡'):
                app.inspect_plan(job.client, *([None] * 5), final=True, original=original)
            job.plan.assert_called_once_with(None if changed else empty)
            reread.assert_called_once()
            self.assertIsNone(reread.call_args.kwargs.get('baseline'))
            report.assert_not_called()

    def test_general_reuses_first_runs_only(self):
        query = ('issue', 'runs', 'i')
        fetch = Mock(return_value=['new'])
        client = state.ReleaseClient(fetch)
        with ThreadPoolExecutor(max_workers=4) as pool:
            read = state.general_reads(client, dict(id='i', project_id='p'), dict(source='c'), pool,
                                       {query: ['initial']})
            self.assertEqual(read(*query), ['initial'])
            self.assertEqual(read(*query), ['new'])
        self.assertEqual(sum(c.args == query for c in fetch.call_args_list), 1)

    def test_verify_routes_reuse_checked_objects_once(self):
        project = dict(id='p', workspace_id='ws', title='普通', workflow_id='f', lead_id='a', archived_at=None,
                       status='planned', lead_type='agent', visibility='private', resource_count=0)
        flow = dict(id='f', workspace_id='ws', project_ids=['p'], steps=[], is_default=False,
                    description='[workbench workflow key: kit-general]')
        responses = {('project', 'workflow', 'get', 'p'): dict(project_id='p', workflow=flow, uses_default=False),
                     ('project', 'list'): [project], ('workflow', 'list'): [flow], ('agent', 'list'): [],
                     ('skill', 'list'): [], ('project', 'get', 'p'): project}
        native = Mock(workspace='ws', side_effect=lambda *args: responses[args])
        client = state.ReleaseClient(native)
        checks = SimpleNamespace(client=client, roles={}, inventory=({}, {}, {}), sources={}, packages={})
        projects, flows, routes = {'p': project}, {'f': flow}, {}
        with patch('lib.release_verify.verify_squad'), patch('lib.release_verify.verify_waits'), \
                patch.object(state, 'isolated_tests') as tests:
            verify_release(checks, projects, {}, flows, [('一致',)], {}, routes=routes)
            count = native.call_count
            state.functional(client, projects, flows, [], routes)
            self.assertEqual(native.call_count, count)
            state.functional(client, projects, flows, [], routes)
            self.assertEqual(native.call_count, count + 2)
            self.assertEqual(tests.call_count, 2)

    def test_all_packages_once_in_parallel(self):
        rows = [dict(id=name, name=name, updated_at='initial') for name in ('one', 'two')]
        barrier = Barrier(2)
        def compare(name, row):
            barrier.wait(timeout=5)
            return ''
        checks = SimpleNamespace(sources={'one': 1, 'two': 2}, package=Mock(side_effect=compare), packages={})
        old = verify_packages(checks, rows)
        rows[0]['updated_at'] = 'changed'
        self.assertNotEqual(old, verify_packages(checks, rows))
        self.assertEqual(checks.package.call_count, 2)

    def test_total_includes_startup_and_phase_clock_resets(self):
        out = StringIO()
        client = state.ReleaseClient(None)
        with redirect_stdout(out), redirect_stderr(out), patch.object(display, 'save_record') as save, \
                patch.object(display, 'monotonic', return_value=8) as clock, patch.object(progress, 'monotonic', clock):
            timer = display.ApplyProgress(client, 0)
            with timer.phase(1):
                clock.return_value = 20
            with timer.phase(2):
                with client.progress.stage('回读'):
                    client.progress.count('cli')
                    clock.return_value = 24
            timer.finish(True)
        self.assertIn('累计 00:20 · 回读 00:00', out.getvalue())
        self.assertIn('本阶段 00:04 · 累计 00:24', out.getvalue())
        self.assertIn('全程总耗时 00:24', out.getvalue())
        self.assertEqual(save.call_args.args[1]['counts'], {'cli': 1})
        self.assertIsNone(client.progress)
