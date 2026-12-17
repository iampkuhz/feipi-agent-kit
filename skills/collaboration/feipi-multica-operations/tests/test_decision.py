"""同一组来源反例、生成首屏及反向核对。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from decision import authority, report, verify


def origin(action, **changes):
    return {**dict(kind='user', action=action, scope='proposal', version='v3',
                   ref='原始请求', direct=True, current=True, verified=True), **changes}


class Decisions(unittest.TestCase):
    def setUp(self):
        self.row = dict(issue='sample', scope='proposal', version='v3', independent=False, status='blocked',
                        owner='运维维护员', result='unpublished', origins=[origin('authorize')])
        self.row['observed'] = dict(issue='sample', version='v3', status='blocked',
                                    owner='运维维护员', stage='unpublished', evidence='平台读回')

    def test_intake(self):
        self.assertTrue(authority(self.row)['authorized'])
        self.assertFalse(authority(self.row)['human_stop'])
        for change in [dict(kind='suggestion'), dict(kind='member'), dict(direct=False),
                       dict(verified=False), dict(current=False), dict(scope='implement'),
                       dict(version='old'), dict(ref='')]:
            with self.subTest(change=change):
                self.row['origins'] = [origin('review', **change), origin('authorize', **change)]
                self.assertFalse(authority(self.row)['human_stop'])
                self.assertFalse(authority(self.row)['authorized'])
        self.row['origins'] = [origin('review', kind='rule'), origin('prerequisite', kind='fact')]
        self.assertTrue(authority(self.row)['human_stop'])
        self.assertTrue(authority(self.row)['prerequisite'])
        self.assertFalse(authority(self.row)['authorized'])

    def test_unpublished(self):
        summary = report(self.row)
        self.assertTrue(summary.startswith('**线上未发布'))
        for part in ('blocked', '运维维护员', '无需用户操作'):
            self.assertIn(part, summary)
        for bad in ('检查通过。' + summary, summary.replace('未发布', '已上线'), summary + '请先审批'):
            with self.assertRaises(ValueError):
                verify(self.row, bad)
        with self.assertRaises(ValueError):
            report(dict(self.row, status='done'))

    def test_approval_cannot_be_hidden_by_status_or_accepted_flag(self):
        self.row.update(result='delivered', status='done', artifact='v3-example', decider='reader')
        self.row['observed'].update(stage='delivered', status='done', accepted=True)
        with self.assertRaises(ValueError):
            report({k: v for k, v in self.row.items() if k != 'independent'})
        auto = report(self.row)
        self.assertIn('已验收', auto)
        self.row['origins'].append(origin('review'))
        self.assertTrue(authority(self.row)['human_stop'])
        for call in (lambda: report(self.row), lambda: verify(self.row, auto)):
            with self.assertRaisesRegex(ValueError, '核实'):
                call()
        decision = dict(action='accept', version='v3', actor_type='member', member='reader',
                        comment_id='choice', current=True, artifact='v3-example')
        self.row['origins'].append(origin('accept', ref='choice'))
        self.row['decision'] = decision
        self.assertIn('已验收', report(self.row))
        for field, value in [('action', 'revise'), ('version', 'old'), ('member', 'other'),
                             ('comment_id', 'old'), ('artifact', 'older'), ('current', False)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                report(dict(self.row, decision={**decision, field: value}))

    def test_independent_gate_and_general_wording(self):
        self.assertNotIn('试点', report(self.row))
        self.assertNotIn('独立定义', report(self.row))
        self.row.update(independent=True, status='done', result='delivered')
        self.row['observed'].update(stage='delivered', status='done', accepted=True)
        with self.assertRaises(ValueError):
            report(self.row)
        self.row.update(operator='executor', artifact='a')
        self.row['observed']['review'] = dict(reviewer='other', passed=True, evidence='checks',
                                              artifact='a', version='v3')
        self.assertIn('无需用户操作', report(self.row))
        self.assertFalse(authority(self.row)['human_stop'])

    def test_recovery_and_decision(self):
        self.row['result'] = self.row['observed']['stage'] = 'recovered'
        with self.assertRaises(ValueError):
            report(self.row)
        self.row['observed'].update(receipt='原回执', replayed=False)
        self.assertIn('未重复执行', verify(self.row, report(self.row)))
        self.row['result'] = self.row['observed']['stage'] = 'decision'
        with self.assertRaises(ValueError):
            report(self.row)
        self.row['origins'].append(origin('review', question='通过本版方案'))
        self.assertIn('需用户决定是否通过本版方案', report(self.row))
        self.row['origins'][-1]['current'] = False
        with self.assertRaises(ValueError):
            report(self.row)

    def test_blocked_impact_before_evidence(self):
        self.row['observed']['wait'] = dict(missing='发布权限', impact='线上尚未生效', provider='平台',
                                            source='原卡', condition='权限回执到达', stage='in_progress')
        body = report(self.row)
        self.assertTrue(body.startswith('**blocked · 缺发布权限，线上尚未生效'))
        self.assertIn('恢复 in_progress', body)
        with self.assertRaises(ValueError):
            report(dict(self.row, progress=['离线检查通过']))
        with self.assertRaises(ValueError):
            verify(self.row, '检查通过。' + body)
