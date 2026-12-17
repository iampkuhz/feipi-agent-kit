"""同一组原件贯通建卡、首屏和 General。只用合成卡与内存 CLI。"""
from copy import deepcopy
from itertools import permutations
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_maintenance as fixtures
import test_maintenance_delivery as delivery
from lib.cli import CommandError
from lib.maintenance import _run
from lib.maintenance_recovery import DECISIONS


class CurrentInputs(unittest.TestCase):
    def setUp(self):
        self.cli = cli = delivery.CheckEvent()
        cli.setUp()
        self.addCleanup(cli.doCleanups)
        self.r = cli.record
        self.r.pop('check_source')
        self.r.update(gates_passed=True, issue=cli.card['id'], owner='维护员')
        self.fx = cli.fx
        self.sources = self.fx.sources
        self.comments = cli.comments
        cli.comment['content'] = '合成方案给我看看'
        self.sources[0]['sha256'] = DECISIONS['digest'](cli.comment['content'])
        self.r['origins'][0]['quote'] = cli.comment['content']
        self.r['origins'].append(self.fx.origin('review', kind='handoff', quote='上席建议先等批准'))
        cli.checkpoint['sources'] = deepcopy(self.sources)

    def member(self, action, content, *, parent=None, **fields):
        ref = fixtures.uid()
        comment = dict(self.cli.comment, id=ref, content=content, parent_id=parent)
        self.comments.append(comment)
        source = self.fx.original(action, 'proposal', ref=ref, content=content)
        source['decisions'][0].update(fields)
        self.sources.append(source)
        self.r['origins'].append(self.fx.origin(action, ref=ref, quote=content))
        if action == 'accept':
            self.r['decision'] = dict(action='accept', member=self.r['decider'], actor_type='member',
                                      comment_id=ref, version='v3', artifact='sample', current=True)
        return ref

    def draft(self):
        blocks = [f"**逐字原文** {i['ref']} · r{i['revision']} · v3\n\n> {i['quote']}"
                  for i in self.r['origins'] if i['kind'] == 'user']
        return '## 用户来源\n\n' + '\n\n'.join(blocks) + '\n\n## Agent 派生内容\n\n建议等批准。'

    def screen(self, result):
        status = 'done' if result == 'delivered' else 'in_review'
        observed = dict(issue=self.r['issue'], owner='维护员', version='v3', status=status,
                        stage=result, accepted=True, evidence='合成回执')
        return dict(self.r, status=status, result=result, observed=observed)

    def test_body_answer_does_not_accept_budget(self):
        self.fx.step('in_review')
        budget = self.member('review', '预算部分等我单独确认', question='接受预算')
        self.member('accept', '我只验收正文')
        for before in (True, False):
            self.comments[1]['created_at'], self.comments[2]['created_at'] = (('1', '2') if before else ('2', '1'))
            for rows in permutations(self.sources):
                self.fx.sources = rows
                DECISIONS['verify_intake'](self.r, rows, self.draft())
                self.assertEqual(DECISIONS['authority'](self.r, rows)['review_sources'], [budget])
                waiting = self.screen('decision')
                output = DECISIONS['report'](waiting, rows)
                self.assertIn('接受预算', DECISIONS['verify'](waiting, output, rows))
                with self.assertRaises(ValueError):
                    DECISIONS['report'](self.screen('delivered'), rows)
                self.assertEqual(self.fx.evaluate()['reason'], 'await_decision')
                with self.assertRaises(CommandError):
                    self.cli.invoke()
        self.assertEqual(self.cli.writes, [])
        self.fx.sources = self.sources
        answer = self.sources[-1]['decisions'][0]
        for questions in ([], ['接受正文'], ['接受预算']):
            answer.update(questions=questions)
            self.assertIsNone(self.fx.evaluate()['target'])
        answer.update(review_ref=budget, review_revision=1, questions=['接受正文'])
        self.assertIsNone(self.fx.evaluate()['target'])

    def test_reopened_question_needs_current_reply(self):
        self.fx.step('in_review')
        first = self.member('review', '先确认预算', question='接受预算')
        self.member('accept', '本次预算通过', review_ref=first, review_revision=1, questions=['接受预算'])
        self.assertEqual(self.fx.evaluate()['target'], 'done')
        self.sources[1]['revision'] = self.r['origins'][-2]['revision'] = 2
        self.assertIsNone(self.fx.evaluate()['target'])
        self.sources[1]['revision'] = self.r['origins'][-2]['revision'] = 1
        again = self.member('review', '预算重新确认', question='接受预算')
        self.assertEqual(DECISIONS['authority'](self.r, self.sources)['review_sources'], [again])
        self.member('accept', '再次确认预算', review_ref=again, review_revision=1, questions=['接受预算'])
        self.assertIn('已验收', DECISIONS['report'](self.screen('delivered'), self.sources))
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def test_missing_answer_is_an_operator_check(self):
        hold = self.member('review', '另验正文', question='接受正文')
        ref = self.member('accept', '正文通过', review_ref=hold, review_revision=1, questions=['接受正文'])
        self.r['origins'].pop()
        self.assertEqual(DECISIONS['authority'](self.r, self.sources)['recheck_sources'], [ref])
        with self.assertRaisesRegex(ValueError, '重核'):
            DECISIONS['report'](self.screen('decision'), self.sources)
        self.assertEqual(self.fx.evaluate()['reason'], 'check_sources')
        with self.assertRaisesRegex(CommandError, '重核'):
            self.cli.invoke()
        self.assertEqual(self.cli.writes, [])

    def test_unbound_legacy_answer_needs_operator_reconciliation(self):
        self.fx.step('in_review')
        hold = self.member('review', '预算须等我单独验收', question='接受预算')
        reply = self.member('accept', '我确认预算。', questions=['接受预算'])
        answer = self.sources[-1]['decisions'][0]
        for extra in ({}, dict(review_ref=hold), dict(review_revision=1), dict(review_revision=True)):
            with self.subTest(extra=extra), patch.dict(answer, extra):
                DECISIONS['verify_intake'](self.r, self.sources, self.draft())
                auth = DECISIONS['authority'](self.r, self.sources)
                self.assertEqual(auth['recheck_sources'], [reply])
                self.assertFalse(auth['human_stop'])
                for stage in ('decision', 'delivered'):
                    with self.assertRaisesRegex(ValueError, '重核'):
                        DECISIONS['report'](self.screen(stage), self.sources)
                self.assertEqual(self.fx.evaluate()['reason'], 'check_sources')
                with self.assertRaisesRegex(CommandError, '重核'):
                    self.cli.invoke()
        self.assertEqual(self.cli.writes, [])
        for other in (dict(review_ref=fixtures.uid(), review_revision=1),
                      dict(review_ref=hold, review_revision=0), dict(questions=['接受正文'])):
            with self.subTest(other=other), patch.dict(answer, other):
                auth = DECISIONS['authority'](self.r, self.sources)
                self.assertEqual(auth['recheck_sources'], [])
                self.assertEqual(auth['review_sources'], [hold])
                self.assertIn('接受预算', DECISIONS['report'](self.screen('decision'), self.sources))
        answer.update(review_ref=hold, review_revision=1)
        DECISIONS['verify_intake'](self.r, self.sources, self.draft())
        self.assertIn('已验收', DECISIONS['report'](self.screen('delivered'), self.sources))
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def test_workflow_hash_cannot_create_a_policy(self):
        self.r['workflow'] = DECISIONS['digest']('当前 General 流程')
        fake = dict(self.fx.original('review', 'proposal', ref='不存在的条款'),
                    author_type='policy', sha256=self.r['workflow'])
        self.sources.append(fake)
        with self.assertRaisesRegex(ValueError, '对应'):
            DECISIONS['verify_intake'](self.r, self.sources, self.draft())
        self.assertFalse(DECISIONS['authority'](self.r, self.sources)['human_stop'])
        with self.assertRaisesRegex(ValueError, '重核'):
            DECISIONS['report'](self.screen('decision'), self.sources)
        item = self.fx.origin('review', kind='rule', ref=fake['ref'], quote='当前 General 流程')
        self.r['origins'].append(item)
        for mode in ('quote', 'summary'):
            if mode == 'summary':
                item.pop('quote')
                item['summary'] = '流程摘要'
                fake.update(mode=mode, summary_sha256=DECISIONS['digest'](item['summary']))
            for record in (self.r, {k: v for k, v in self.r.items() if k != 'workflow'}):
                for attrs in ({}, dict(document_sha256=fake['sha256'])):
                    with patch.dict(fake, attrs):
                        self.assertFalse(DECISIONS['authority'](record, self.sources)['human_stop'])
                        with self.assertRaisesRegex(ValueError, '对应'):
                            DECISIONS['verify_intake'](record, self.sources, self.draft())
                        with self.assertRaisesRegex(ValueError, '重核'):
                            DECISIONS['report'](dict(self.screen('decision'), workflow=record.get('workflow')),
                                                self.sources)
        with self.assertRaisesRegex(CommandError, '重核'):
            delivery.advance(self.cli, self.cli.checkpoint, 60, lambda c, p: (self.fx.lead, self.r['workflow']),
                             self.cli.write, self.cli.journal, sources=self.sources)
        self.assertEqual(self.cli.writes, [])

    def test_unsolicited_acceptance_preserves_automatic_gates(self):
        self.member('accept', '我只验收正文', questions=['接受正文'])
        first = self.cli.invoke()
        self.assertEqual(first['review_for'], 'local')
        self.r.update(binding=first['binding'], review_for='acceptance')
        for change in (dict(automatic=False), dict(risk='high'), dict(gates_passed=False)):
            with patch.dict(self.r, change), self.assertRaises(CommandError):
                self.assertEqual(self.fx.evaluate()['reason'], 'await_checks')
                self.cli.invoke()
        with patch.dict(self.r, artifact='另一产物'), self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual(self.cli.invoke()['reason'], 'verified')

    def test_withdrawal_reuses_only_the_same_review(self):
        self.member('review', '等我单独确认', question='接受预算')
        first = self.cli.invoke()
        self.assertEqual(first['review_for'], 'acceptance')
        self.r.update(binding=first['binding'])
        msg = '撤回本次预算等待'
        self.comments[-1].update(revision=2, content=msg)
        self.sources[-1].update(revision=2, sha256=DECISIONS['digest'](msg), decisions=[])
        with patch.dict(self.r, artifact='换过的产物'), self.assertRaises(CommandError):
            self.cli.invoke()
        with patch.dict(self.r, gates_passed=False), self.assertRaises(CommandError):
            self.cli.invoke()
        with patch.dict(self.sources[0]['decisions'][0], action='deny'), self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def withdrawal(self, *, revision_delta=1, new_run=True):
        self.cli.card['updated_at'] = '2026-12-17T00:00:00Z'
        root = self.member('review', '等我单独确认', question='接受预算')
        first = self.cli.invoke()
        self.assertEqual(first['review_for'], 'acceptance')
        reply = self.member('withdraw', '撤回预算等待，按原授权交付', parent=root)
        for row in self.sources[-2:]:
            row['history'], row['decisions'] = row['decisions'], []
        self.comments[-1]['created_at'] = '2026-12-17T00:00:30Z'
        if new_run:
            self.fx.run.update(id=fixtures.uid(), kind='comment', trigger_comment_id=reply,
                               created_at='2026-12-17T00:01:00Z', attempt=1,
                               attribution=dict(source='direct_human', precise=True, initiator=dict(id=self.r['decider']),
                                                evidence=dict(kind='comment', ref_id=reply)))
        self.cli.checkpoint['current_run'] = self.fx.run['id']
        self.cli.card['revision'] += revision_delta
        self.fx.step('in_review')
        return root, reply

    def recheck(self):
        result = self.cli.invoke()
        self.assertEqual(result['reason'], 'recheck_required')
        self.assertIsNone(result['target'])
        self.assertEqual(result['binding'], self.r['binding'])
        self.assertEqual(self.cli.invoke(), result)
        self.assertEqual(len(self.cli.writes), 1)
        self.r['checks'] = ['新运行实物回读通过']
        self.sources[-1]['recheck'] = dict(ticket=result['ticket'], checks=self.r['checks'])

    def test_reply_rechecks_once_and_recovers_lost_response(self):
        self.withdrawal()
        self.recheck()
        evidence = self.sources[-1]['recheck']
        for args in (dict(ticket='伪造'), dict(checks=['旧回执'])):
            with patch.dict(evidence, args), self.assertRaises(CommandError):
                self.cli.invoke()
        with patch.dict(self.r, checks=['ok']), patch.dict(evidence, checks=['ok']), self.assertRaises(CommandError):
            self.cli.invoke()
        with patch.dict(self.r, gates_passed=False), self.assertRaises(CommandError):
            self.cli.invoke()
        with patch.dict(self.fx.run, id=fixtures.uid()), self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual(self.cli.invoke()['target'], 'done')
        with self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual([op[2] for op in self.cli.writes], ['in_review', 'done'])

    def test_reply_needs_fresh_event_and_original_authority(self):
        root, reply = self.withdrawal()
        hold, withdrawal = self.sources[-2:]
        for fields in (dict(kind='direct'), dict(attempt=2), dict(trigger_comment_id=root), dict(wakeup_id=fixtures.uid()),
                       dict(trigger_thread_id=fixtures.uid()), dict(trigger_comment_revision=2),
                       dict(autopilot_run_id=fixtures.uid()), dict(retry_of_task_id=fixtures.uid()),
                       dict(attribution={}), dict(attribution=dict(precise=True, source='direct_human',
                                                                   evidence=dict(kind='comment', ref_id=root)))):
            with self.subTest(fields=fields), patch.dict(self.fx.run, fields), self.assertRaises(CommandError):
                self.cli.invoke()
        for fields in (dict(parent_id=self.fx.request), dict(deleted_at='已删除'), dict(revision=2),
                       dict(author_type='agent'), dict(author_id=fixtures.uid())):
            with self.subTest(fields=fields), patch.dict(self.comments[-1], fields), self.assertRaises(CommandError):
                self.cli.invoke()
        other = fixtures.uid()
        with patch.dict(self.comments[-1], author_id=other), patch.dict(withdrawal, author_id=other), \
                self.assertRaises(CommandError):
            self.cli.invoke()
        for fields in (dict(artifact='已替换'), dict(version='v4'), dict(description='变更'),
                       dict(automatic=False), dict(risk='high'), dict(verified=False)):
            with self.subTest(fields=fields), patch.dict(self.r, fields), self.assertRaises(CommandError):
                self.cli.invoke()
        for item, value in ((hold, dict(history=[])), (withdrawal, dict(history=[])),
                            (withdrawal['history'][0], dict(action='accept')),
                            (self.r['origins'][-1], dict(quote='不是原回复')),
                            (self.sources[0]['decisions'][0], dict(action='deny'))):
            with patch.dict(item, value), self.assertRaises(CommandError):
                self.cli.invoke()
        self.assertEqual(len(self.cli.writes), 1)
        self.recheck()
        with patch.dict(self.comments[-1], revision=2), self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual(len(self.cli.writes), 1)

    def test_reply_rechecks_trigger_before_commit_and_never_resends_unknown_write(self):
        self.withdrawal(revision_delta=0)
        self.recheck()
        def changed(*args):
            values = self.cli(*args)
            if args[1] == 'runs':
                changed.calls += 1
                if changed.calls > 1:
                    return [dict(self.fx.run, trigger_comment_id=fixtures.uid())]
            return values
        changed.workspace = self.cli.workspace
        changed.calls = 0
        with self.assertRaises(CommandError):
            delivery.advance(changed, self.cli.checkpoint, 60,
                             lambda c, p: (self.fx.lead, 'v2'), self.cli.write, self.cli.journal,
                             sources=self.sources)
        self.assertEqual(len(self.cli.writes), 1)
        with patch.object(self.cli, 'write', side_effect=TimeoutError) as send:
            for _ in range(2):
                with self.assertRaises(CommandError):
                    self.cli.invoke()
            send.assert_called_once()

    def test_same_run_reply_after_comment_revision_increment(self):
        self.withdrawal(new_run=False)
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def test_same_run_unknown_status_is_not_sent_twice(self):
        self.withdrawal(new_run=False)
        with patch.object(self.cli, 'write', side_effect=TimeoutError) as send:
            for _ in range(2):
                with self.assertRaises(CommandError):
                    self.cli.invoke()
            send.assert_called_once()

    def test_same_run_edited_hold_is_not_sent_twice(self):
        self.member('review', '等我单独确认', question='接受预算')
        first = self.cli.invoke()
        self.r.update(binding=first['binding'])
        msg = '撤回本次预算等待'
        self.comments[-1].update(revision=2, content=msg)
        self.sources[-1].update(revision=2, sha256=DECISIONS['digest'](msg), decisions=[])
        with patch.object(self.cli, 'write', side_effect=TimeoutError) as send:
            for _ in range(2):
                with self.assertRaises(CommandError):
                    self.cli.invoke()
            send.assert_called_once()

    def test_reply_rejects_invalid_handoff_and_preexisting_checks(self):
        self.withdrawal()
        for flag in ('verified', 'direct', 'current'):
            with self.subTest(flag=flag), patch.dict(self.r['origins'][-1], {flag: False}), \
                    self.assertRaises(CommandError):
                self.cli.invoke()
        self.r['checks'] = ['签发前已有']
        self.recheck()
        proof = self.sources[-1]['recheck']
        for item in ('签发前已有', ' ok '):
            with patch.dict(self.r, checks=[item]), patch.dict(proof, checks=[item]), self.assertRaises(CommandError):
                self.cli.invoke()
        self.assertEqual(len(self.cli.writes), 1)
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def test_retry_and_rerun_cannot_obtain_or_consume_ticket(self):
        self.withdrawal()
        path = self.cli.journal.with_name('intent.review')
        for stage in ('签发', '交付'):
            if stage == '交付':
                self.recheck()
            before = path.read_bytes()
            for key in ('retry_of_task_id', 'rerun_of_task_id'):
                for section in (self.fx.run['attribution'], self.fx.run):
                    with self.subTest(stage=stage, field=key, nested=section is not self.fx.run), \
                            patch.dict(section, {key: fixtures.uid()}), self.assertRaises(CommandError):
                        self.cli.invoke()
                    self.assertEqual(path.read_bytes(), before)
                    self.assertEqual(len(self.cli.writes), 1)
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def test_initial_retry_can_review_its_own_submission_without_rebinding(self):
        self.fx.run.update(attempt=2, attribution=dict(retry_of_task_id=fixtures.uid()))
        self.member('review', '等我单独确认', question='接受预算')
        self.r.update(binding=self.cli.invoke()['binding'])
        msg = '撤回预算等待'
        self.comments[-1].update(revision=2, content=msg)
        self.sources[-1].update(revision=2, sha256=DECISIONS['digest'](msg), decisions=[])
        with patch.dict(self.fx.run['attribution'], retry_of_task_id=fixtures.uid()), self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def test_same_run_cannot_change_to_a_retry(self):
        self.withdrawal(new_run=False)
        for key in ('retry_of_task_id', 'rerun_of_task_id'):
            with patch.dict(self.fx.run, attribution={key: fixtures.uid()}), self.assertRaises(CommandError):
                self.cli.invoke()
        self.assertEqual(len(self.cli.writes), 1)

    def test_same_retry_rechecks_responsible_member_and_evidence(self):
        attr = dict(source='direct_human', precise=True, retry_of_task_id=fixtures.uid(),
                    initiator=dict(id=self.r['decider']), originator=dict(id=self.r['decider']),
                    evidence=dict(kind='comment', ref_id=self.fx.request))
        self.fx.run.update(attempt=2, attribution=attr)
        self.withdrawal(new_run=False)
        for fields in (dict(precise=False), dict(source='delegation'), dict(initiator=dict(id=fixtures.uid())),
                       dict(originator=dict(id=fixtures.uid())), dict(evidence=dict(kind='comment', ref_id=fixtures.uid()))):
            with self.subTest(fields=fields), patch.dict(attr, fields), self.assertRaises(CommandError):
                self.cli.invoke()
        self.assertEqual(len(self.cli.writes), 1)
        attr['initiator']['name'] = '显示名称变化'
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def reject_run_drift(self, **changes):
        path = self.cli.journal.with_name('intent.review')
        before = path.read_bytes() if path.exists() else None
        writes = list(self.cli.writes)

        def changing(*args):
            response = self.cli(*args)
            if args[1] == 'runs':
                changing.calls += 1
                if changing.calls == changing.drift:
                    return [dict(self.fx.run, **changes)]
            return response

        changing.workspace = self.cli.workspace
        for changing.drift in (2, 3):
            changing.calls = 0
            with self.assertRaises(CommandError):
                delivery.advance(changing, self.cli.checkpoint, 60, lambda c, p: (self.fx.lead, 'v2'),
                                 self.cli.write, self.cli.journal, sources=self.sources)
            self.assertEqual(self.cli.writes, writes)
            self.assertEqual(path.read_bytes() if path.exists() else None, before)

    def test_review_submission_rejects_trigger_drift_before_write(self):
        self.member('review', '等我审核方案', question='方案')
        self.reject_run_drift(attribution=dict(retry_of_task_id=fixtures.uid()))

    def test_reply_rejects_null_instead_of_default_before_ticket_and_delivery(self):
        self.withdrawal()
        attr = dict(self.fx.run['attribution'], originator=dict(id=None))
        for pending in (False, True):
            if pending:
                self.recheck()
            self.reject_run_drift(trigger_comment_revision=None)
            self.reject_run_drift(attribution=attr)
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def test_changed_card_is_not_just_a_reply(self):
        self.withdrawal()
        with patch.dict(self.cli.card, title='已调整范围'), self.assertRaises(CommandError):
            self.cli.invoke()
        self.recheck()
        with patch.dict(self.cli.card, metadata={'stage': '变更'}), self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual(len(self.cli.writes), 1)

    def test_same_run_rejects_edited_withdrawal_reply(self):
        self.withdrawal(new_run=False)
        for row in (self.comments[-1], self.sources[-1], self.r['origins'][-1]):
            row['revision'] = 2
        with self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual(len(self.cli.writes), 1)

    def test_reply_cannot_withdraw_another_question_or_revision(self):
        root, _ = self.withdrawal()
        item = self.sources[-1]['history'][0]
        for attrs in (dict(question='接受正文'), dict(questions=['接受正文']), dict(review_ref=self.fx.request),
                      dict(review_revision=2), dict(review_revision=True)):
            with self.subTest(attrs=attrs), patch.dict(item, attrs), self.assertRaises(CommandError):
                self.cli.invoke()
        item.update(question='接受预算', review_ref=root, review_revision=1)
        self.recheck()
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def test_reply_requires_complete_event_times(self):
        self.withdrawal()
        for row in (self.comments[-1], self.fx.run):
            for value in (None, '未知', '2026-12-17T00:00:01'):
                with patch.dict(row, created_at=value), self.assertRaises(CommandError):
                    self.cli.invoke()
        path = self.cli.journal.with_name('intent.review')
        receipt = json.loads(path.read_text())
        receipt['hold']['submitted'] = None
        path.write_text(json.dumps(receipt))
        with self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual(len(self.cli.writes), 1)

    def test_nested_review_preserves_legacy_same_run_only(self):
        self.member('review', '等待确认', parent=self.fx.request, question='接受预算')
        first = self.cli.invoke()
        self.r.update(binding=first['binding'])
        msg = '撤回等待'
        self.comments[-1].update(revision=2, content=msg)
        self.sources[-1].update(revision=2, sha256=DECISIONS['digest'](msg), decisions=[])
        other = fixtures.uid()
        with patch.dict(self.fx.run, id=other), patch.dict(self.cli.checkpoint, current_run=other), \
                self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def test_extra_card_change_blocks_rebinding(self):
        self.withdrawal(revision_delta=2)
        with self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual(len(self.cli.writes), 1)

    def test_recheck_rejects_replayed_event_and_old_snapshot(self):
        self.withdrawal()
        for instant in ('2026-12-16T23:59:00Z', '2026-12-17T00:02:00Z'):
            with patch.dict(self.comments[-1], created_at=instant), self.assertRaises(CommandError):
                self.cli.invoke()
        path = self.cli.journal.with_name('intent.review')
        original = json.loads(path.read_text())
        path.write_text(json.dumps({k: original[k] for k in ('run', 'binding', 'artifact')}))
        with self.assertRaises(CommandError):
            self.cli.invoke()
        path.write_text(json.dumps(original))
        with patch.dict(self.sources[-1], recheck=dict(ticket='预填')), self.assertRaises(CommandError):
            self.cli.invoke()
        self.recheck()
        other = fixtures.uid()
        with patch.dict(self.fx.run, id=other), patch.dict(self.cli.checkpoint, current_run=other), \
                self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual(len(self.cli.writes), 1)
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def test_parallel_advance_is_refused_before_read_or_write(self):
        from lib.maintenance import advance_lock
        args = SimpleNamespace(operation='advance', checkpoint=self.cli.journal, sources=None)
        args.checkpoint.write_text('{}')
        args.checkpoint.chmod(0o600)
        with advance_lock(args.checkpoint), patch('lib.maintenance.Reader') as reader:
            with self.assertRaisesRegex(CommandError, '禁止并发'):
                _run(args)
            reader.assert_not_called()

    def test_thread_growing_at_page_boundary_requires_refresh(self):
        for i in range(30):
            self.comments.append(dict(self.cli.comment, id=fixtures.uid(), parent_id=self.fx.request,
                                      created_at=f'{i:02d}', author_type='agent'))
        def changing(*args):
            result = self.cli(*args)
            if '--roots-only' in args and len(self.comments) == 31:
                self.comments.append(dict(self.comments[-1], id=fixtures.uid(), created_at='30'))
            return result
        changing.workspace = self.cli.workspace
        with self.assertRaisesRegex(CommandError, '回查期间'):
            delivery.advance(changing, self.cli.checkpoint, 60, lambda c, p: (self.fx.lead, 'v2'),
                             self.cli.write, self.cli.journal, sources=self.sources)
        self.assertEqual(self.cli.writes, [])

    def test_relay_classification_is_not_private_evidence(self):
        forged = self.cli.checkpoint['sources']
        forged[0]['decisions'].append(dict(action='review', scope='proposal', version='v3'))
        with self.assertRaisesRegex(ValueError, '对应'):
            DECISIONS['verify_intake'](self.r, forged, self.draft())
        self.assertFalse(DECISIONS['authority'](self.r, forged)['human_stop'])
        for stage in ('decision', 'delivered'):
            with self.assertRaisesRegex(ValueError, '重核'):
                DECISIONS['report'](self.screen(stage), forged)
        with patch.object(self.fx, 'sources', forged), self.assertRaises(CommandError):
            self.cli.invoke()
        with patch.object(self.fx, 'sources', []), self.assertRaises(CommandError):
            self.cli.invoke()
        self.assertEqual(self.cli.writes, [])
        first = self.cli.invoke()
        self.assertEqual(first['review_for'], 'local')
        self.r.update(binding=first['binding'], review_for='acceptance')
        self.assertEqual(self.cli.invoke()['target'], 'done')

    def test_refresh_new_reply_older_page_and_correction(self):
        first = self.cli.invoke()
        self.r.update(binding=first['binding'])
        root = dict(self.cli.comment, id=fixtures.uid(), author_type='agent', content='回执')
        self.comments.append(root)
        ref = self.member('review', '预算须等我单独验收', parent=root['id'], question='接受预算')
        reply = self.comments[-1]
        for i in range(31):
            self.comments.append(dict(root, id=fixtures.uid(), parent_id=root['id'], created_at=f'{i:02d}'))
        with patch.object(self.fx, 'sources', self.sources[:1]), self.assertRaisesRegex(CommandError, ref):
            self.cli.invoke()
        with self.assertRaisesRegex(CommandError, '没有可自动'):
            self.cli.invoke()
        reply.update(content='更正，撤回等待', revision=2)
        with self.assertRaisesRegex(CommandError, ref):
            self.cli.invoke()
        self.sources[-1].update(sha256=DECISIONS['digest'](reply['content']), revision=2, decisions=[])
        self.assertEqual(self.cli.invoke()['target'], 'done')
        self.assertEqual([w[2] for w in self.cli.writes], ['in_review', 'done'])

    def test_missing_root_and_current_private_manifest_through_command(self):
        ref = self.member('review', '预算等我单独确认', question='接受预算')
        self.cli.card.update(creator_type='member', creator_id=self.r['decider'], description_revision=0)
        relay = dict(self.sources[0], ref=self.cli.card['id'], revision=0, decisions=[],
                     sha256=DECISIONS['digest'](self.cli.card['description']))
        checkpoint = self.cli.journal.with_name('input.json')
        sources = self.cli.journal.with_name('sources.json')
        args = SimpleNamespace(operation='advance', checkpoint=checkpoint, sources=sources)
        checkpoint.write_text(json.dumps(self.cli.checkpoint))
        checkpoint.chmod(0o600)
        def call(*a, **kwargs):
            return delivery.advance(*a, write=self.cli.write, **kwargs)
        with patch('lib.maintenance.Reader', return_value=self.cli), patch('lib.maintenance.advance', call), \
                patch('lib.maintenance.scope', return_value=(self.fx.lead, 'v2')):
            sources.write_text(json.dumps([relay, self.sources[0]]))
            sources.chmod(0o600)
            with self.assertRaisesRegex(CommandError, ref):
                _run(args)
            sources.write_text(json.dumps([relay, *self.sources]))
            self.assertEqual(_run(args)['review_for'], 'acceptance')
            self.assertEqual([w[2] for w in self.cli.writes], ['in_review'])

    def test_history_preserves_both_messages_without_reactivating_them(self):
        self.member('review', '预算先等我确认', question='接受预算')
        self.member('withdraw', '撤回预算确认要求')
        hold, withdrawal = self.sources[-2:]
        old = [row.pop('decisions') for row in (hold, withdrawal)]
        for row in (hold, withdrawal):
            row['decisions'] = []
        draft = self.draft()
        DECISIONS['verify_intake'](self.r, self.sources, draft)
        hold['history'], withdrawal['history'] = old
        with patch.dict(self.r, origins=self.r['origins'][:-2]), self.assertRaisesRegex(ValueError, '漏交'):
            DECISIONS['verify_intake'](self.r, self.sources, self.draft())
        with self.assertRaises(ValueError):
            DECISIONS['verify_intake'](self.r, self.sources, draft.replace('撤回预算确认要求', '执行迁移'))
        self.sources.append(self.fx.original('authorize', ref=fixtures.uid()))
        self.comments.append(dict(self.cli.comment, id=self.sources[-1]['ref'], content='合成请求'))
        DECISIONS['verify_intake'](self.r, self.sources, draft)
        self.assertFalse(DECISIONS['authority'](self.r, self.sources)['human_stop'])
        with patch.dict(self.sources[0], decisions=[], history=self.sources[0]['decisions']):
            self.assertFalse(DECISIONS['authority'](self.r, self.sources)['authorized'])
        first = self.cli.invoke()
        self.assertEqual(first['review_for'], 'local')
        self.r.update(binding=first['binding'])
        self.assertEqual(self.cli.invoke()['target'], 'done')
