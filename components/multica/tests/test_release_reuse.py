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
    def test_new_window_rereads_all_cards(self):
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
            before = state.window(read, {'f': dict(project_ids=['p'])})
            changed = True
            after = state.window(read, {'f': dict(project_ids=['p'])})
        self.assertNotEqual(before.states['idle'], after.states['idle'])
        self.assertEqual(proof.call_count, 2)
        for uid, n in [('idle', 2), ('timer', 2), ('wait', 2)]:
            self.assertEqual(calls['issue', 'runs', uid, '--active'], n)
            self.assertEqual(calls['issue', 'wakeup', 'list', uid], n)
        self.assertEqual(calls['autopilot', 'list'], 2)

    def test_full_check_detects_new_run_on_idle_card(self):
        job = app.Rollout.__new__(app.Rollout)
        job.client = state.ReleaseClient(Mock())
        job.projects, job.flows, job.migrations = {}, {}, set()
        job.before = state.Window({}, {'card': ({}, {})}, {}, 'old')
        fresh = state.Window({}, {'card': ({'new': {}}, {})}, {}, 'old')
        with patch.object(app, 'check_scope'), patch.object(app, 'window', return_value=fresh), \
                self.assertRaisesRegex(CommandError, '原卡'):
            job.check(full=True)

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

    def test_general_reuses_retired_thread_without_masking_current_reply(self):
        card = dict(id='i', project_id='p')
        old = ('issue', 'comment', 'list', 'i', '--thread', 'old', '--full')
        current = (*old[:-2], 'new', '--full')
        calls = Counter()

        def client(*args):
            calls[args] += 1
            return card if args[:2] == ('issue', 'get') else calls[args]

        def pending(read, card, runs):
            read(*old)
            return 'key', dict(source='new')

        def preview(read, *args):
            self.assertEqual(read(*old), 1)
            self.assertEqual((read(*current), read(*current)), (1, 2))
            return dict(dispatch=False, installed=False, marker='ok')

        flow = dict(project_ids=['p'], description='[workbench workflow key: kit-general]')
        with ThreadPoolExecutor(max_workers=4) as pool, patch.dict(state.WAIT_HISTORY, pending=pending,
                context_digests=lambda *_: ['digest']), patch.object(state, 'workflow_version', return_value=1), \
                patch.object(state.general_wait, 'preview', side_effect=preview):
            state.waiting_proof(client, card, flow, (), pool)
        self.assertEqual(calls[old], 1)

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
        with patch('lib.release_verify.verify_squad'), patch('lib.release_verify.verify_wait', side_effect=AssertionError('验收不查等待')), \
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


class AgentListDetail(unittest.TestCase):
    def test_fill_only_omitted_instructions_and_keep_snapshot(self):
        row = dict(id='a', workspace_id='w', updated_at='t', skills=[])
        client = Mock(side_effect=[[row, dict(id='b', instructions=''), dict(id='c', archived_at='t')],
                                   dict(row, instructions='actual', skills=['changed'])])
        result = state.ReleaseClient(client)('agent', 'list', '--include-archived')
        self.assertEqual(result[0], dict(row, instructions='actual'))
        self.assertEqual(client.call_count, 2)
        client.assert_called_with('agent', 'get', 'a')

    def test_changed_detail_is_not_a_new_baseline(self):
        row = dict(id='a', workspace_id='w', updated_at='t')
        for difference in (dict(updated_at='u'), dict(id='b'), dict(workspace_id='x'), dict(instructions=None)):
            detail = dict(row, instructions='actual') | difference
            with self.assertRaisesRegex(CommandError, '角色详情'):
                state.ReleaseClient(Mock(side_effect=[[row], detail]))('agent', 'list')

    def test_menu_does_not_request_unselected_agent_details(self):
        rows = [dict(id='a', name='unrelated')]
        client = Mock(return_value=rows)
        self.assertEqual(state.ComponentPreview(client)('agent', 'list'), rows)
        client.assert_called_once_with('agent', 'list')
