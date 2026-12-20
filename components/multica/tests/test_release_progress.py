"""离线验证计划的查询次数、独立回读、终端和计时记录。"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib import release_display as display, release_state as state
from lib.cli import CommandError
from lib.release_apply import Rollout
from lib.release_plan import STATES, check_statuses, report
from lib.terminal import cells, table
import main
import progress


class PlanReads(unittest.TestCase):
    def test_status_diagnostics_keep_unverified_catalog_blocked(self):
        rows = [dict(key=k, category=k) for k in STATES - {'delivery'}]
        delivery = dict(key='delivery', category='started', name='Delivery')
        check_statuses(rows + [delivery, dict(delivery, archived_at='old')])
        with self.assertRaisesRegex(CommandError, '缺少 delivery.*重复 todo.*其他列 custom'):
            check_statuses(rows + [dict(key=k, category=k) for k in ('todo', 'custom')])
        with self.assertRaisesRegex(CommandError, 'delivery/Delivery/done'):
            check_statuses(rows + [dict(delivery, category='done')])

    def test_blocked_plan_lists_differences_without_authorizing_writes(self):
        job = SimpleNamespace(before=None, errors=['执行与等待'], steps=[('升级 示例包', None, ())])
        with redirect_stdout(StringIO()) as out, patch('lib.release_plan.plan_identity') as identity, \
                self.assertRaisesRegex(CommandError, '执行与等待'):
            report(job, 'head')
        identity.assert_not_called()
        self.assertIn('升级 示例包', out.getvalue())
        self.assertIn('全量核对未完成', out.getvalue())

    def test_missing_workflow_reports_binding_instead_of_none(self):
        job = Rollout.__new__(Rollout)
        job.flows = {}
        with self.assertRaisesRegex(CommandError, '项目未显式绑定'):
            job.project_plan('p', dict(workflow_id=None), 'device', {}, [])

    def test_ambiguous_wait_identifies_original_card(self):
        row = dict(id='card-1', project_id='p', status='blocked', metadata={'kit_external_wait': 'old'})
        with patch.object(state, 'inventory', return_value={'card-1': row}), patch.object(state, 'active'), \
                patch.object(state, 'waiting_proof', side_effect=CommandError('须查原卡写入回执')), \
                self.assertRaisesRegex(CommandError, '工单 card-1 · 须查原卡写入回执'):
            state.window(Mock(), {'f': dict(project_ids=['p'])})

    def test_one_resource_query_per_project_ordered_merge(self):
        job = Rollout.__new__(Rollout)
        job.projects = {k: dict(title=k) for k in ('a', 'b')}
        barrier = Barrier(2)
        def read(*args):
            if args == ('daemon', 'status'):
                return {'daemon_id': 'machine'}
            if args[:3] == ('project', 'workflow', 'get'):
                barrier.wait(timeout=5)
                return args[-1]
            self.assertEqual(args[:3], ('project', 'resource', 'list'))
            return [args[-1]]

        job.client = Mock(side_effect=read)
        job.project_plan = Mock()
        job.scan_projects(Mock())
        self.assertEqual(job.client.call_count, 5)
        self.assertEqual([c.args[-2:] for c in job.project_plan.call_args_list], [('a', ['a']), ('b', ['b'])])

    def test_every_open_card_rechecked_each_time(self):
        items = {uid: dict(id=uid, status='blocked', metadata={}) for uid in ('a', 'b')}
        items['done'] = dict(id='done', status='done')
        calls = Counter()

        def client(*args):
            calls[args] += 1
            if args == ('autopilot', 'list'):
                return dict(autopilots=[], total=0)
            if args == ('issue', 'wakeup', 'list', 'a') and calls[args] == 2:
                return [dict(id='wake', issue_id='a', enabled=True)]
            return []

        with patch.object(state, 'inventory', return_value=items):
            before = state.window(client, {'f': dict(project_ids=['p'])}, Mock())
            after = state.window(client, {'f': dict(project_ids=['p'])}, Mock())
        self.assertNotEqual(before, after)
        for uid in ('a', 'b'):
            self.assertEqual(calls['issue', 'runs', uid, '--active'], 2)
            self.assertEqual(calls['issue', 'wakeup', 'list', uid], 2)
        self.assertEqual(sum(calls.values()), 10)

    def test_general_first_reads_never_supply_confirmation(self):
        args = ('issue', 'comment', 'list', 'i', '--thread', 'c', '--full')
        def client(*query):
            if query == args:
                return next(posts)
            if query == ('issue', 'get', 'i'):
                raise CommandError('原卡不可读')
            return []
        posts = iter(['原帖', '编辑后'])
        with ThreadPoolExecutor(max_workers=2) as pool:
            read = state.general_reads(client, dict(id='i', project_id='p'), dict(source='c'), pool)
            self.assertEqual(read(*args), '原帖')
            self.assertEqual(read(*args), '编辑后')
            with self.assertRaisesRegex(CommandError, '原卡不可读'):
                read('issue', 'get', 'i')

    def test_read_retry_counts_and_no_replay_of_write(self):
        native = Mock(side_effect=[CommandError('断线'), [], CommandError('断线')])
        p = progress.Progress()
        client = state.ReleaseClient(native, p)
        with patch.object(state, 'sleep'):
            client('issue', 'get', 'i')
            with self.assertRaises(CommandError):
                client('agent', 'update', 'a')
        self.assertEqual(native.call_count, 3)
        self.assertEqual(p.counts, {'cli': 3, 'retries': 1, 'issues': 2})


class Presentation(unittest.TestCase):
    def test_finished_stage_stays_above_live_line(self):
        stream = StringIO()
        stream.isatty = lambda: True
        clear = '\r\033[K'
        with patch.dict(os.environ, {'TERM': 'xterm', 'NO_COLOR': '1', 'COLUMNS': '100'}), \
                patch.object(progress, 'monotonic', return_value=0) as clock, \
                progress.Progress(stream=stream) as p:
            with p.stage('运行与等待', 2) as cards:
                cards.advance()
                with p.stage('核对 Skill', 1) as skills:
                    skills.advance()
                    clock.return_value = 8
                # 长阶段尚未退出，短阶段已换行，当前行只有剩余进度。
                self.assertIn(clear + '结束 · 核对 Skill 1/1 00:08\n' + clear +
                              '累计 00:08 · 运行与等待 1/2 00:08', stream.getvalue())
                cards.advance()
                clock.return_value = 17
            with self.assertRaises(ValueError), p.stage('复查'):
                raise ValueError('中断')
        lines = [line.split(clear)[-1] for line in stream.getvalue().split('\n')]
        self.assertEqual(lines, ['结束 · 核对 Skill 1/1 00:08', '结束 · 运行与等待 2/2 00:17',
                                 '中断 · 复查 00:00', ''])

    def test_progress_overlap_nonterminal_and_shell(self):
        stream = StringIO()
        with progress.Progress(stream=stream) as p:
            with p.stage('核对', 10) as bar, p.stage('读取'):
                state.parallel(lambda _: bar.advance(), range(10))
        record = p.record()
        self.assertEqual(record['stages'][-1]['done'], 10)
        self.assertFalse(p.worker.is_alive())
        self.assertNotIn('\033', stream.getvalue())
        result = subprocess.run([sys.executable, progress.__file__, '核对', '--', sys.executable,
                                 '-c', 'print(42); raise SystemExit(7)'], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout), (7, '42\n'))

    def test_color_and_narrow_table(self):
        stream = StringIO()
        stream.isatty = lambda: True
        with patch.dict(os.environ, {'TERM': 'xterm'}, clear=True):
            self.assertIn('\033[90m', progress.color('不变', 90, stream))
            self.assertNotEqual(display.PALETTE['↑ 升级'], display.PALETTE['↻ 同版更新'])
            os.environ['NO_COLOR'] = '1'
            self.assertEqual(progress.color('行', 33, stream), '行')
        with redirect_stdout(stream), patch('lib.terminal.get_terminal_size', return_value=os.terminal_size((20, 8))):
            table(('类型', '对象', '版本', '计划'), [('Skill', '含中文的长对象' * 4, 'v1', '不变')],
                  style=lambda i, line: line)
        self.assertLessEqual(max(map(cells, stream.getvalue().splitlines())), 20)

    def test_compact_and_history_do_not_contact_workspace(self):
        seats = ['甲', '乙', '丙', '丁']
        rows = [display.version_row('Agent', n, 7, 8, True) for n in seats]
        self.assertEqual(list(display.compact(rows, seats)), [('Agent', '工程四席 × 4', 'v7 → v8', '↑ 升级')])
        rows[0] = display.version_row('Agent', '甲', 8, 8, True)
        self.assertEqual(list(display.compact(rows, seats)), rows)
        self.assertEqual(rows[0][2:], ('v8', '↻ 同版更新'))
        rows.append(display.version_row('Skill', '包', 1, 1, False))
        with TemporaryDirectory() as root, patch.object(display, 'history_dir', return_value=Path(root)), \
                patch.object(display, 'rows_for', return_value=rows), patch.object(main, 'Multica') as cli:
            with progress.Progress(stream=StringIO()) as p:
                p.count('cli', 5)
            job = SimpleNamespace(steps=[None] * 4, squad={'members': seats}, roles={k: dict(name=k) for k in seats},
                                  client=SimpleNamespace(workspace_label='工作区'), projects={'p': {}},
                                  facts={'archive': {}}, live_agents={}, packages={}, entries={},
                                  progress=p, before=state.Window({}, {}, {}, ''))
            output = StringIO()
            with redirect_stdout(output):
                display.display(job, 'a' * 40, 'b' * 64)
            self.assertIn('本地提交 aaaaaaaa', output.getvalue())
            self.assertIn('待更新 4 项 · 升级 3 · 同版 1', output.getvalue())
            self.assertIn('未写入 Multica', output.getvalue())
            self.assertNotIn('不变', output.getvalue())
            record, = progress.history(root)
            cli.assert_not_called()
            self.assertEqual(record['key'], 'b' * 64)
            self.assertEqual(record['counts']['cli'], 5)
            progress.save_record(root, {'test': 1}, limit=1)
            self.assertEqual(list(progress.history(root)), [{'test': 1}])
            self.assertEqual(next(Path(root).iterdir()).stat().st_mode & 0o777, 0o600)
