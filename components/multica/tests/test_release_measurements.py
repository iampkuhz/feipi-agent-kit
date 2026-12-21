"""用不同规模、耗时和调用量的样本复验发布记录读取。"""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import unittest


summarize = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'maintenance/measurements.py'))['summarize']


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
