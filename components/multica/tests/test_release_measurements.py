"""用不同规模、耗时和调用量的样本复验发布记录读取。"""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import unittest


measurements = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'maintenance/measurements.py'))
summarize, replay = measurements['summarize'], measurements['replay']


def capture(*times):
    rows = []
    for index, t in enumerate(times):
        counts = dict(cli=10+index)
        stages = [dict(name='读取工作区', seconds=1, done=2, total=2)]
        plan = dict(workspace='demo', commit='a'*40, scope='两项目', changes=0, counts=counts, stages=stages)
        phase = dict(name='Plan', done=True, counts=counts, stages=stages)
        rows.append(dict(plan=plan, apply=dict(commit=plan['commit'], success=True, seconds=t,
                                               phases=[phase], counts=counts),
                         wall_seconds=t+1, load_before={}, load_after={}, writes=0, retries=0, errors=[], exit_code=0))
    return dict(commit='a'*40, samples=rows, command='apply')


def bind(data):
    for row in data['samples']:
        for key in ('plan', 'apply'):
            row[key+'_sha256'] = sha256(json.dumps(row[key], ensure_ascii=False).encode()).hexdigest()
    return data


class Measurements(unittest.TestCase):
    def test_facts_do_not_impose_thresholds(self):
        result = summarize(bind(capture(22, 33)))
        self.assertEqual(result['median_seconds'], 27.5)
        self.assertEqual(result['range_seconds'], [22, 33])
        self.assertEqual([r['counts']['cli'] for r in result['samples']], [10, 11])

    def test_bad_origin_or_incomplete_work(self):
        data = bind(capture(22))
        data['samples'][0]['apply']['seconds'] = 15
        with self.assertRaisesRegex(ValueError, '指纹'):
            summarize(data)
        for change in (lambda r: r['plan'].update(workspace='other'),
                       lambda r: r['apply'].update(commit='b'*40),
                       lambda r: r['apply']['phases'][0].update(counts=dict(cli=42)),
                       lambda r: r['apply'].update(success=False),
                       lambda r: r['plan']['stages'][0].update(done=1),
                       lambda r: r.update(retries=1),
                       lambda r: r.update(writes=1),
                       lambda r: r['apply']['phases'].append(dict(name='Apply'))):
            data = capture(7, 9)
            change(data['samples'][1])
            with self.assertRaises(ValueError):
                summarize(bind(data))

    def test_serial_phases_bound_parallel_work_and_preserve_order(self):
        def sample():
            data = capture(10)
            row = data['samples'][0]
            row['plan'].update(changes=1, seconds=1.99)
            row['writes'] = 1
            phases = row['apply']['phases']
            phases.extend(dict(name=name, done=True, counts={}, stages=[]) for name in ('Apply', 'Verify'))
            for n, phase in enumerate(phases):
                phase.update(seconds=[2, 4, 4.001][n], time=f'2026-01-01T00:00:{[2, 6, 10][n]:02d}Z')
            phases[-1]['stages'] = [dict(seconds=3), dict(seconds=3)]
            return data

        self.assertEqual(summarize(bind(sample()))['sample_count'], 1)
        for change in (lambda p, phases: phases[1].update(seconds=8),
                       lambda p, phases: phases[2].update(time='2026-01-01T00:00:05Z'),
                       lambda p, phases: p.update(seconds=9),
                       lambda p, phases: phases[-1]['stages'][0].update(seconds=-1),
                       lambda p, phases: phases[-1]['stages'][0].update(seconds=5)):
            data = sample()
            row = data['samples'][0]
            change(row['plan'], row['apply']['phases'])
            with self.subTest(change=change), self.assertRaises(ValueError):
                summarize(bind(data))

    def test_multiple_possible_plans(self):
        data = capture(7, 9)
        data['samples'][1]['plan'].update(counts=dict(cli=10), time='later')
        with self.assertRaisesRegex(ValueError, '唯一匹配'):
            summarize(bind(data))

    def test_success_requires_completed_phases_and_consistent_counts(self):
        data = capture(17)
        row = data['samples'][0]
        row['plan']['changes'] = row['writes'] = 1
        with self.assertRaises(ValueError):
            summarize(bind(data))
        result = row['apply']
        result['phases'].extend([dict(name='Apply', done=True, counts=dict(cli=3)),
                                 dict(name='Verify', done=True, counts=dict(cli=2, retries=1))])
        row['retries'] = 1
        result['counts'] = dict(cli=15, retries=1)
        self.assertEqual(summarize(bind(data))['samples'][0]['counts']['cli'], 15)
        result['phases'][-1]['done'] = False
        with self.assertRaises(ValueError):
            summarize(bind(data))
        result['phases'][-1]['done'] = True
        result['counts']['cli'] = 9
        with self.assertRaises(ValueError):
            summarize(bind(data))

    def test_sparse_counters_distinguish_observation_from_absence(self):
        data = capture(17)
        row = data['samples'][0]
        result = summarize(bind(data))['samples'][0]
        self.assertIsNone(result['observed']['tasks'])
        self.assertEqual(result['missing_counters'], ['issues', 'tasks', 'reused', 'retries'])
        row.update(stdout='全程总耗时 00:17（含启动和选择） · 发布阶段 CLI 调用 10 次 · 工单 0 次'
                          ' · 角色任务 0 次 · 复用 4 次 · 重试 0 次\n')
        row['plan'].update(key='demo', seconds=2)
        row['apply']['phases'][0].update(seconds=3)
        result = summarize(bind(data))['samples'][0]
        self.assertEqual(result['observed'], dict(cli=10, issues=0, tasks=0, reused=4, retries=0))
        self.assertEqual(result['plan_key'], 'demo')
        self.assertEqual(result['phase_seconds'], [3])
        self.assertEqual(result['wall_seconds'], 18)
        self.assertEqual(result['matched_plan'], 1)
        self.assertEqual(result['counter_source']['reused'], 'stdout')
        self.assertEqual(result['counter_source']['cli'], 'apply.counts')
        self.assertEqual(result['missing_counters'], [])
        stdout = row['stdout']
        for old, new in [('10 次', '11 次'), ('工单 0 次', '工单 11 次')]:
            row['stdout'] = stdout.replace(old, new)
            with self.subTest(new=new), self.assertRaises(ValueError):
                summarize(bind(data))

    def test_retry_is_also_a_call_and_can_be_an_issue_request(self):
        data = capture(10)
        row = data['samples'][0]
        counts = row['plan']['counts']
        counts.update(issues=10, retries=1)
        row['retries'] = 1
        self.assertEqual(summarize(bind(data))['samples'][0]['observed']['retries'], 1)
        for value in (10, 11):
            counts['retries'] = row['retries'] = value
            with self.subTest(retries=value), self.assertRaises(ValueError):
                summarize(bind(data))

    def test_inconsistent_times_and_incomplete_observations(self):
        for change in (lambda r: r.update(wall_seconds=float('nan')),
                       lambda r: r.update(exit_code=False), lambda r: r.update(writes=None),
                       lambda r: r.update(errors=None), lambda r: r.update(retries=False),
                       lambda r: r['plan'].update(seconds=35),
                       lambda r: r['apply']['phases'][0].update(seconds=25),
                       lambda r: r['plan']['stages'][0].update(seconds=28),
                       lambda r: r.update(start='2026-01-01T02:00:00Z', end='2026-01-01T01:00:00Z')):
            data = capture(17)
            change(data['samples'][0])
            with self.subTest(change=change), self.assertRaises(ValueError):
                summarize(bind(data))
        data = bind(capture(17))
        data['median_seconds'] = 1
        with self.assertRaises(ValueError):
            summarize(data)


class Report(unittest.TestCase):
    def test_actual_ids_skips_and_multiple_observations(self):
        class Example(unittest.TestCase):
            def test_actions(self):
                for code in (1, 0):
                    print(json.dumps(dict(case=self.id(), exit_code=code)))

            @unittest.skip('缺输入')
            def test_skipped(self):
                pass

        report = replay(unittest.defaultTestLoader.loadTestsFromTestCase(Example))
        self.assertEqual(report['tests'], 2)
        self.assertEqual(report['skipped'], [[Example('test_skipped').id(), '缺输入']])
        self.assertEqual(report['cases'], [Example('test_actions').id(), Example('test_skipped').id()])
        self.assertEqual([r['exit_code'] for r in report['observations']], [1, 0])
        for row in report['observations']:
            raw = report['stdout'].splitlines()[row['line'] - 1]
            self.assertEqual(json.loads(raw)['case'], row['case'])

    def test_empty_or_failed_run_is_not_a_pass(self):
        self.assertNotEqual(replay(unittest.TestSuite())['exit_code'], 0)
        report = replay(unittest.TestSuite([unittest.FunctionTestCase(lambda: self.fail('反例'))]))
        self.assertNotEqual(report['exit_code'], 0)
        self.assertIn('反例', report['stderr'])
