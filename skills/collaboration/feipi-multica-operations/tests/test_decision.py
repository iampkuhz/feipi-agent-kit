"""同一组来源反例、生成首屏及反向核对。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from decision import authority, digest, report, verify


def origin(action, **changes):
    return {**dict(kind='user', action=action, scope='proposal', version='v3',
                   ref='原始请求', revision=1, quote='方案给我看看', direct=True, current=True, verified=True), **changes}


def evidence(*actions, ref='原始请求', author='member', content='方案给我看看', **extra):
    return dict(ref=ref, revision=1, mode='quote', author_id='reader', author_type=author, sha256=digest(content),
                decisions=[dict(action=a, scope='proposal', version='v3', **extra) for a in actions])


class Decisions(unittest.TestCase):
    def setUp(self):
        self.sources = [evidence('authorize')]
        self.row = dict(issue='sample', decider='reader', scope='proposal', version='v3', independent=False, status='blocked',
                        owner='运维维护员', result='unpublished', origins=[origin('authorize')])
        self.row['observed'] = dict(issue='sample', version='v3', status='blocked',
                                    owner='运维维护员', stage='unpublished', evidence='平台读回')

    def test_intake(self):
        self.assertTrue(authority(self.row, self.sources)['authorized'])
        self.assertFalse(authority(self.row, self.sources)['human_stop'])
        for change in [dict(kind='suggestion'), dict(kind='member'), dict(direct=False),
                       dict(verified=False), dict(current=False), dict(scope='implement'),
                       dict(version='old'), dict(ref='')]:
            with self.subTest(change=change):
                self.row['origins'] = [origin('review', **change), origin('authorize', **change)]
                self.assertFalse(authority(self.row, self.sources)['human_stop'])
                self.assertFalse(authority(self.row, self.sources)['authorized'])
        clause = '此项须经本人确认'
        policy = dict(evidence('review', ref='规范第七条', author='policy', content=clause),
                      document_sha256=digest('规范全文'))
        self.sources = [policy, evidence('prerequisite', ref='条件', author='system')]
        self.row['origins'] = [origin('review', kind='rule', ref='规范第七条', quote=clause),
                               origin('prerequisite', kind='fact', ref='条件')]
        self.assertTrue(authority(self.row, self.sources)['human_stop'])
        self.assertTrue(authority(self.row, self.sources)['prerequisite'])
        self.assertFalse(authority(self.row, self.sources)['authorized'])

    def test_unpublished(self):
        summary = report(self.row, self.sources)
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
            report({k: v for k, v in self.row.items() if k != 'independent'}, self.sources)
        auto = report(self.row, self.sources)
        self.assertIn('已验收', auto)
        self.sources.append(evidence('review', ref='另行决定', content='等我确认'))
        self.row['origins'].append(origin('review', ref='另行决定', quote='等我确认'))
        self.assertTrue(authority(self.row, self.sources)['human_stop'])
        for call in (lambda: report(self.row, self.sources), lambda: verify(self.row, auto, self.sources)):
            with self.assertRaisesRegex(ValueError, '核实'):
                call()
        decision = dict(action='accept', version='v3', actor_type='member', member='reader',
                        comment_id='choice', current=True, artifact='v3-example')
        self.sources.append(evidence('accept', ref='choice', content='接受本版方案', artifact='v3-example'))
        self.row['origins'].append(origin('accept', ref='choice', quote='接受本版方案'))
        self.row['decision'] = decision
        self.assertIn('已验收', report(self.row, self.sources))
        for field, value in [('action', 'revise'), ('version', 'old'), ('member', 'other'),
                             ('comment_id', 'old'), ('artifact', 'older'), ('current', False)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                report(dict(self.row, decision={**decision, field: value}), self.sources)

    def test_omitted_revision_cannot_be_reported_as_completion(self):
        self.row.update(status='done', result='delivered', artifact='current')
        self.row['observed'].update(stage='delivered', status='done', accepted=True)
        self.sources.append(evidence('revise', ref='reply', artifact='current'))
        self.assertEqual(authority(self.row, self.sources)['revision_source'], 'reply')
        with self.assertRaises(ValueError):
            report(self.row, self.sources)

    def test_bound_refs_win_in_either_order(self):
        self.row.update(status='done', result='delivered', artifact='v3-example', authority='原始请求',
                        decision=dict(action='accept', version='v3', actor_type='member', member='reader',
                                      comment_id='choice', current=True, artifact='v3-example'))
        self.row['observed'].update(stage='delivered', status='done', accepted=True)
        self.sources.extend([evidence('authorize', ref='another'), evidence('review', ref='hold'),
                             evidence('accept', ref='choice', artifact='v3-example'),
                             evidence('accept', ref='again', artifact='v3-example')])
        self.row['origins'].extend([origin('review', ref='hold'), origin('authorize', ref='another'),
                                    origin('accept', ref='choice'),
                                    origin('accept', ref='again')])
        for _ in range(2):
            self.assertEqual(authority(self.row, self.sources)['authority'], '原始请求')
            self.assertIn('已验收', report(self.row, self.sources))
            self.row['origins'].reverse()
            self.sources.reverse()

    def test_independent_gate_and_general_wording(self):
        self.assertNotIn('试点', report(self.row, self.sources))
        self.assertNotIn('独立定义', report(self.row, self.sources))
        self.row.update(independent=True, status='done', result='delivered')
        self.row['observed'].update(stage='delivered', status='done', accepted=True)
        with self.assertRaises(ValueError):
            report(self.row, self.sources)
        self.row.update(operator='executor', artifact='a')
        self.row['observed']['review'] = dict(reviewer='other', passed=True, evidence='checks',
                                              artifact='a', version='v3')
        self.assertIn('无需用户操作', report(self.row, self.sources))
        self.assertFalse(authority(self.row, self.sources)['human_stop'])

    def test_recovery_and_decision(self):
        self.row['result'] = self.row['observed']['stage'] = 'recovered'
        with self.assertRaises(ValueError):
            report(self.row, self.sources)
        self.row['observed'].update(receipt='原回执', replayed=False)
        self.assertIn('未重复执行', verify(self.row, report(self.row, self.sources), self.sources))
        self.row['result'] = self.row['observed']['stage'] = 'decision'
        with self.assertRaises(ValueError):
            report(self.row, self.sources)
        self.sources.append(evidence('review', ref='确认要求', content='等我确认', question='通过本版方案'))
        self.row['origins'].append(origin('review', ref='确认要求', quote='等我确认'))
        self.assertIn('需用户决定是否通过本版方案', report(self.row, self.sources))
        self.sources.pop()
        with self.assertRaises(ValueError):
            report(self.row, self.sources)

    def test_all_current_review_questions_survive_reordering(self):
        self.row['result'] = self.row['observed']['stage'] = 'decision'
        hold = evidence('review', question='确认方案', ref='原始要求')
        hold['decisions'].append(dict(hold['decisions'][0], question='确认预算'))
        self.sources.append(hold)
        self.row['origins'].extend(origin('review', ref='原始要求', question=q) for q in ('确认预算', '确认方案'))
        body = report(self.row, self.sources)
        self.assertIn('确认方案', body)
        self.assertIn('确认预算', body)
        hold['decisions'].reverse()
        self.assertEqual(body, report(self.row, self.sources))
        self.row.update(status='done', result='delivered', artifact='current',
                        decision=dict(action='accept', version='v3', actor_type='member', member='reader',
                                      comment_id='choice', current=True, artifact='current'))
        self.row['observed'].update(stage='delivered', status='done', accepted=True)
        self.row['origins'].append(origin('accept', ref='choice'))
        answer = evidence('accept', ref='choice', artifact='current', questions=['确认方案'],
                          review_ref='原始要求', review_revision=1)
        self.sources.append(answer)
        with self.assertRaises(ValueError):
            report(self.row, self.sources)
        pending = dict(self.row, status='in_review', result='decision',
                       observed=dict(self.row['observed'], status='in_review', stage='decision'))
        self.assertNotIn('确认方案', report(pending, self.sources))
        self.assertIn('确认预算', report(pending, self.sources))
        second = evidence('accept', ref='other', artifact='current', questions=['确认预算'],
                          review_ref='原始要求', review_revision=1)
        self.sources.append(second)
        self.row['origins'].append(origin('accept', ref='other'))
        for ref in ('choice', 'other'):
            self.row['decision']['comment_id'] = ref
            self.assertIn('已验收', report(self.row, self.sources))
            self.sources.reverse()
        self.row['decision']['comment_id'] = 'choice'
        for change in (dict(author_id='different'), dict(author_type='agent'), dict(revision=2),
                       dict(decisions=[dict(second['decisions'][0], artifact='old')])):
            bad = [dict(s, **change) if s['ref'] == 'other' else s for s in self.sources]
            with self.subTest(change=change), self.assertRaises(ValueError):
                report(self.row, bad)
        self.row['decision']['comment_id'] = 'missing'
        with self.assertRaises(ValueError):
            report(self.row, self.sources)

    def test_implementation_receipt_does_not_reopen_accepted_items(self):
        self.row.update(result='decision', artifact='current', decision=dict(action='implement',
                        scope='implement', version='v3', actor_type='member', member='reader',
                        comment_id='go', current=True, artifact='current'))
        self.row['observed']['stage'] = 'decision'
        permit = evidence('implement', ref='go', artifact='current')
        permit['decisions'][0]['scope'] = 'implement'
        self.sources.extend([permit, evidence('review', ref='one', question='确认方案'),
                             evidence('review', ref='two', question='确认预算')])
        self.row['origins'].append(origin('implement', ref='go', scope='implement'))
        self.row['origins'].extend(origin('review', ref=ref) for ref in ('one', 'two'))
        self.assertIn('确认方案', report(self.row, self.sources))
        for ref, question in [('yes', '确认方案'), ('ok', '确认预算')]:
            self.sources.append(evidence('accept', ref=ref, artifact='current', questions=[question],
                                         review_ref='one' if ref == 'yes' else 'two', review_revision=1))
            self.row['origins'].append(origin('accept', ref=ref))
            if ref == 'yes':
                partial = report(self.row, self.sources)
                self.assertNotIn('确认方案', partial)
                self.assertIn('确认预算', partial)
        wait = evidence('prerequisite', author='system', ref='机器前置')
        wait['decisions'][0]['scope'] = 'implement'
        self.sources.append(wait)
        self.assertFalse(authority(self.row, self.sources)['human_stop'])
        with self.assertRaises(ValueError):
            verify(self.row, partial, self.sources)
        self.row.update(status='done', result='delivered')
        self.row['observed'].update(stage='delivered', status='done', accepted=True)
        with self.assertRaisesRegex(ValueError, '实施阶段'):
            report(self.row, self.sources)

    def test_blocked_impact_before_evidence(self):
        self.row['observed']['wait'] = dict(missing='发布权限', impact='线上尚未生效', provider='平台',
                                            source='原卡', condition='权限回执到达', stage='in_progress')
        body = report(self.row, self.sources)
        self.assertTrue(body.startswith('**blocked · 缺发布权限，线上尚未生效'))
        self.assertIn('恢复 in_progress', body)
        with self.assertRaises(ValueError):
            report(dict(self.row, progress=['离线检查通过']))
        with self.assertRaises(ValueError):
            verify(self.row, '检查通过。' + body)
