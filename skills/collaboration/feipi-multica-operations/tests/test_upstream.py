"""合成的跨项目交付、原帖与原生运行，不读取真实项目资料。"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch
from pathlib import Path
import test_wait

import decision
import producer
import upstream
import wait


class Upstream(unittest.TestCase):
    def setUp(self):
        self.base = test_wait.Wait()
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.base.general = True
        self.base.stage = 'in_progress'
        self.base.root.update(source_task_id='first', created_at=self.time(-2))
        self.posts = [self.base.root]
        self.rows = []
        self.children = []
        self.runs = []
        self.meta = {}
        self.read_denied = self.drop = self.drop_before = False
        self.paths = {'project': '/first', 'tools': '/second'}
        self.body = 'v2 修复工具，返回校验值'
        self.src = dict(ref='issue', revision=0, author_type='member', author_id='member', mode='quote',
                        sha256=decision.digest(self.base.description), decisions=[])
        self.sources = [self.src]
        self.gap = dict(key='tool', kind='implementation', version='v2', artifact='sha256-abcdef',
                        project='tools', owner='owner', title='修复工具', condition='返回校验值',
                        basis='issue', decider='member', origins=[])
        self.record = dict(issue='issue', project='project', reviewer='other', gaps=[self.gap])
        self.add_decision(self.gap, 'authorize')
        self.add_decision(self.gap, 'dispatch', owner='owner', artifact=self.gap['artifact'],
                          sha256=decision.digest(self.body))
        self.base.trigger = dict(attempt=1, kind='direct', attribution=dict(
            source='direct_human', precise=True, evidence=dict(kind='issue_assignment', ref_id='issue')))
        self.review_trigger = {}
        self.skills = [dict(name=name, enabled=True) for name in
                       ('feipi-multica-operations', 'feipi-multica-manage-requirements')]
        wait.identity.side_effect = lambda: ('ws', 'other' if self.base.run == 'assess' else 'owner', self.base.run)
        wait.client.side_effect = self.call

    @staticmethod
    def time(n):
        return (datetime.now(timezone.utc) + timedelta(seconds=n)).isoformat()

    def add_decision(self, gap, action, src=None, **kwargs):
        src = src or self.src
        d = dict(action=action, scope=gap['project'] + '/' + gap['key'], version=gap['version'], **kwargs)
        src['decisions'].append(d)
        gap['origins'].append(dict(kind='user', ref=src['ref'], revision=src['revision'],
                                   quote=self.base.description if src == self.src else self.base.reply['content'], **d))

    def call(self, *args, **kw):
        if args[:2] == ('agent', 'get'):
            return dict(id=args[2], workspace_id='ws', skills=deepcopy(self.skills), runtime_bound=True, instructions='仅受托',
                        invocation_targets=[], permission_mode='private', runtime_id='local')
        if args[:2] == ('project', 'get'):
            return dict(id=args[2], workspace_id='ws', lead_id='owner', lead_type='agent',
                        description='限定工具', workflow_id='general', status='in_progress')
        if args[:3] == ('project', 'workflow', 'get'):
            return dict(self.base.call(*args, **kw), project_id=args[3])
        if args[:3] == ('project', 'resource', 'list'):
            return [dict(resource_type='local_directory', resource_ref=dict(local_path=self.paths[args[3]]),
                         workspace_id='ws', project_id=args[3])]
        if args[:2] == ('issue', 'list'):
            if self.read_denied:
                raise wait.CommandError('无权限')
            return dict(issues=deepcopy(self.rows), total=len(self.rows), has_more=False)
        if args[:2] == ('issue', 'create'):
            self.children.append(args)
            if self.drop_before:
                raise TimeoutError()
            self.assertEqual(args[2:6], ('--project', 'tools', '--status', 'todo'))
            self.assertEqual(Path(args[-1]).read_text(), self.body)
            self.rows.append(dict(id='child', project_id='tools', status='todo', title=args[7], revision=1,
                                  workspace_id='ws', creator_type='agent', creator_id='owner', description=self.body,
                                  assignee_id='owner', assignee_type='agent', blocked_count=0, status_category='todo'))
            self.runs = [dict(id='queued', status='waiting_local_directory', workspace_id='ws',
                              issue_id='child', agent_id='owner')]
            if self.drop:
                raise TimeoutError()
            return self.rows[0]
        if args[:2] == ('issue', 'get'):
            if args[2] == 'child':
                if self.read_denied:
                    raise wait.CommandError('无权限')
                return deepcopy(self.rows[0])
            return dict(self.base.call(*args), creator_type='member', creator_id='member',
                        description_revision=0, metadata=self.meta.copy())
        if args[:3] == ('issue', 'metadata', 'set') and args[5].startswith('kit_order.'):
            self.meta[args[5]] = args[-1]
            self.base.revision += 1
            return
        if args[:3] == ('issue', 'metadata', 'list'):
            return {**self.meta, **self.base.value}
        if args[:3] == ('issue', 'comment', 'list'):
            if args[3] == 'child':
                return [deepcopy(self.delivery)]
            if '--roots-only' in args:
                return [dict(id='thread', reply_count=len(self.posts)-1)]
            return deepcopy(self.posts)
        if args[:2] == ('issue', 'runs'):
            if '--active' in args:
                if args[2] == 'child':
                    return deepcopy(self.runs)
                return self.base.call(*args)
            rows = [dict(id=k, issue_id=args[2], agent_id=owner, workspace_id='ws', attempt=1,
                         status='completed', started_at=self.time(-20), completed_at=self.time(10))
                    for k, owner in [('first', 'owner'), ('result', 'owner'), ('assess', 'other')]]
            rows[-1].update(deepcopy(self.review_trigger))
            return rows
        return self.base.call(*args, **kw)

    def order(self, send=None):
        return producer.order(self.record, self.sources, 'tool', self.body, send)

    def plan(self, action='plan'):
        return upstream.handle(action, self.record, self.sources)

    def delivered(self):
        self.rows = [dict(id='child', workspace_id='ws', project_id='tools', assignee_type='agent',
                          assignee_id='owner', status='done', status_category='done', blocked_count=0, revision=9)]
        self.gap['issue'] = 'child'
        self.delivery = dict(id='proof', author_type='agent', author_id='owner', issue_id='child',
                             revision=1, source_task_id='result', created_at=self.time(-3),
                             content=upstream.delivery_line(self.gap, 'result-index'))
        self.bind(self.gap)

    def bind(self, gap, evidence='result-index', retest='同一用例通过'):
        proof = dict(comment='proof', revision=9, retest=retest, evidence=evidence,
                     sha256=decision.digest(self.delivery['content']))
        proof['binding'] = upstream.receipt_binding(gap, proof)
        gap['receipt'] = proof

    def human(self, accepted):
        g = dict(key='budget', kind='human', project='project', owner='member', basis='issue', version='v2',
                 condition='预算确认', artifact='budget-v2', decider='member', origins=[])
        self.record['gaps'].append(g)
        self.add_decision(g, 'authorize')
        self.add_decision(g, 'review', question='budget')
        if accepted:
            self.base.reply.update(content='同意本版预算', created_at=self.time(0))
            self.posts.append(self.base.reply)
            src = dict(ref='reply', revision=1, author_type='member', author_id='member', mode='quote',
                       sha256=decision.digest(self.base.reply['content']), decisions=[])
            self.sources.append(src)
            self.add_decision(g, 'accept', src, review_ref='issue', review_revision=0, artifact=g['artifact'],
                              questions=['budget'])
            g.update(decision=dict(comment_id='reply', member='member', version='v2', artifact=g['artifact'],
                                   action='accept', current=True, actor_type='member'))

    def block(self):
        wait.handle(self.base.args)
        self.base.run = 'second'
        self.base.writes.clear()

    @staticmethod
    def delegation(cid, sender):
        return dict(attempt=1, kind='comment', trigger_comment_id=cid, delivered_comment_ids=[cid],
                    attribution=dict(source='delegation', precise=True, delegated_from_task_id=sender,
                                     evidence=dict(kind='comment', ref_id=cid)))

    def start_review(self):
        self.posts.append(dict(id='ask', parent_id='thread', issue_id='issue', author_id='owner',
                               author_type='agent', content='核对', revision=1, source_task_id='first',
                               created_at=self.time(0)))
        self.base.revision += 1
        self.base.run = 'assess'
        self.review_trigger = self.delegation('ask', 'first')
        self.base.trigger = dict(self.review_trigger, agent_id='other')

    def certify(self):
        self.start_review()
        audit = self.plan('audit')
        self.receive(audit.get('review', upstream.MARK + 'invalid'))

    def receive(self, marker):
        self.posts.append(dict(id='audit', issue_id='issue', author_id='other', author_type='agent',
                               parent_id='ask', revision=1, content=marker, created_at=self.time(2),
                               source_task_id='assess'))
        self.base.revision += 1
        self.base.run = 'receive'
        self.base.trigger = self.delegation('audit', 'assess')

    def refuse(self):
        before = self.base.writes.copy()
        with self.assertRaises(wait.CommandError):
            self.plan('restore')
        self.assertEqual(before, self.base.writes)

    def test_one_ready_one_missing(self):
        self.human(False)
        self.assertEqual(self.plan(), dict(tool='locate_producer', budget='original_reply'))
        self.drop = True
        preview = self.order()['preview']
        self.assertEqual(self.order(preview)['runs'], ['waiting_local_directory'])
        self.assertEqual(self.order(preview)['issues'], ['child'])
        self.gap['issue'] = 'child'
        self.assertEqual(self.plan()['tool'], 'reuse')
        self.assertEqual(len(self.children), 1)
        self.assertEqual(self.base.writes, [])

    def test_lost_receipt_no_repeat(self):
        self.drop_before = True
        preview = self.order()['preview']
        with self.assertRaises(wait.CommandError):
            self.order(preview)
        self.assertEqual(self.order(preview)['state'], 'reconcile')
        self.assertEqual(len(self.children), 1)

    def test_repeat_failure_and_next_version_have_distinct_requests(self):
        self.base.stage = 'in_review'
        first = self.order()
        self.assertEqual(self.order(first['preview'])['state'], 'created')
        # 只剩原请求时仍不得重派。换 Run 后同版失败也只查回。
        self.base.run = 'repeat'
        self.rows.clear()
        self.assertEqual(self.order(first['preview']), dict(state='reconcile', issues=[]))
        self.gap['version'] = 'v3'
        self.body = 'v3 修复工具，返回校验值'
        self.add_decision(self.gap, 'authorize')
        with self.assertRaises(wait.CommandError):
            self.order()
        self.add_decision(self.gap, 'dispatch', owner='owner', artifact=self.gap['artifact'],
                          sha256=decision.digest(self.body))
        later = self.order()
        self.assertNotEqual(first['request'], later['request'])
        with self.assertRaises(wait.CommandError):
            self.order(first['preview'])
        self.rows.append(dict(id='manual', project_id='tools', title='修复工具'))
        self.assertEqual(self.order(later['preview']), dict(state='reconcile', issues=['manual']))
        self.assertEqual(len(self.children), 1)
        self.assertEqual(list(self.meta), [first['request']])

    def test_new_version_cannot_reuse_previous_success(self):
        self.delivered()
        self.assertEqual(self.plan()['tool'], 'verified')
        self.gap['version'] = 'v3'
        self.assertEqual(self.plan()['tool'], 'check_authority')
        self.add_decision(self.gap, 'authorize')
        self.assertEqual(self.plan()['tool'], 'unverified')
        self.bind(self.gap)
        self.assertEqual(self.plan()['tool'], 'unverified')
        self.assertFalse(self.children or self.meta or self.base.writes)

    def test_manual_repair_does_not_consume_directory_reply_again(self):
        b = self.base
        b.stage = 'in_review'
        self.block()
        b.reply.update(content='目录已恢复', created_at=self.time(0))
        self.posts.append(b.reply)
        self.sources.append(dict(ref='reply', revision=1, author_type='member', author_id='member',
                                 mode='quote', sha256=decision.digest(b.reply['content']), decisions=[]))
        b.trigger = dict(kind='comment', attempt=1, trigger_comment_id='reply', delivered_comment_ids=['reply'])
        b.args.action = 'resume'
        self.assertEqual(wait.handle(b.args)['status'], 'in_review')
        before = b.value.copy()
        b.writes.clear()
        b.run = 'recheck'
        b.trigger = dict(attempt=1, kind='direct', attribution=dict(
            source='direct_human', precise=True, evidence=dict(kind='issue_assignment', ref_id='issue')))
        self.gap['issue'] = 'child'
        self.rows.append(dict(id='child', workspace_id='ws', project_id='tools', assignee_type='agent',
                              assignee_id='owner', status='in_progress', status_category='started', blocked_count=0))
        self.runs.append(dict(id='manual', workspace_id='ws', issue_id='child', agent_id='owner', status='running'))
        self.assertEqual(self.plan()['tool'], 'reuse')
        with self.assertRaises(wait.CommandError):
            self.order()
        self.assertTrue(wait.handle(b.args)['read_only'])
        self.assertEqual(b.value, before)
        self.assertFalse(self.children or self.meta or b.writes)

    def test_directory_conflict(self):
        self.paths['tools'] = '/first/folder'
        with self.assertRaises(wait.CommandError):
            self.order()
        self.assertFalse(self.children or self.meta)

    def test_no_access_or_drift(self):
        before = self.order()['preview']
        self.read_denied = True
        with self.assertRaises(wait.CommandError):
            self.order(before)
        self.read_denied = False
        self.paths['tools'] = '/moved'
        with self.assertRaises(wait.CommandError):
            self.order(before)
        self.add_decision(self.gap, 'deny')
        self.assertEqual(self.plan()['tool'], 'check_authority')
        with self.assertRaises(wait.CommandError):
            self.order()
        self.assertFalse(self.children or self.meta)

    def test_existing_card_before_send(self):
        before = self.order()['preview']
        self.rows.append(dict(id='existing', title='修复工具', project_id='tools'))
        self.assertEqual(self.order(before)['issues'], ['existing'])
        self.assertFalse(self.children or self.meta)

    def test_machine_only(self):
        self.block()
        self.delivered()
        self.certify()
        old = self.base.value.copy()
        self.base.faults['after_status'] = TimeoutError()
        self.assertEqual(self.plan('restore')['status'], 'in_progress')
        self.base.run = 'third'
        self.assertTrue(self.plan('restore')['read_only'])
        self.assertEqual(self.base.writes, ['consume', 'dispatch', 'seal', 'in_progress'])
        self.assertLessEqual(old.items(), self.base.value.items())

    def test_no_proof_no_restore(self):
        self.block()
        self.delivered()
        self.certify()
        for change in [dict(status_category='closed'), dict(revision=10), dict(status_category='started'),
                       dict(blocked_count=1), dict(project_id='unrelated')]:
            old = self.rows[0]
            self.rows[0] = dict(old, **change)
            self.refuse()
            self.rows[0] = old
        self.delivery['content'] = '旧版'
        self.refuse()
        self.gap.pop('receipt')
        self.assertEqual(self.plan()['tool'], 'missing_receipt')
        self.refuse()

    def test_mixed_wait(self):
        self.block()
        self.delivered()
        self.human(False)
        self.certify()
        self.assertEqual(self.plan(), dict(tool='verified', budget='original_reply'))
        self.refuse()
        self.record['gaps'].pop()
        self.refuse()

    def test_only_original_member(self):
        self.block()
        self.delivered()
        self.human(True)
        self.certify()
        for change in [dict(parent_id='other'), dict(author_id='other'), dict(revision=2),
                       dict(author_type='agent'), dict(content='再看看'), dict(deleted_at=self.time(3))]:
            old = self.posts[1]
            self.posts[1] = dict(old, **change)
            self.refuse()
            self.posts[1] = old
        self.assertEqual(self.plan('restore')['status'], 'in_progress')

    def test_old_reply_cannot_skip_split(self):
        self.block()
        self.delivered()
        self.human(True)
        self.certify()
        self.base.trigger = dict(kind='comment', trigger_comment_id='reply')
        self.base.args.action = 'resume'
        self.base.reject()

    def test_double_event_or_reentry(self):
        self.block()
        self.delivered()
        self.refuse()
        self.certify()
        for change in [dict(wakeup_joined=True), dict(attribution=dict(rerun_of_task_id='old')),
                       dict(attempt=2), dict(delivered_comment_ids=['audit', 'extra'])]:
            old = self.base.trigger
            self.base.trigger = dict(old, **change)
            self.refuse()
            self.base.trigger = old
        self.base.rules = [dict(enabled=True)]
        self.refuse()
        self.base.rules.clear()
        self.base.blockers = 1
        self.refuse()
        self.base.blockers = 0
        self.base.events.append(dict(id='other', action='status_changed'))
        self.refuse()

    def test_originals_and_independence(self):
        self.block()
        self.delivered()
        self.certify()
        self.posts[-1]['author_id'] = 'owner'
        self.refuse()
        self.posts[-1]['author_id'] = 'other'
        self.base.root['content'] = '已修改'
        self.refuse()
        self.base.description = '已撤回'
        self.refuse()

    def test_independent_evidence_and_external(self):
        self.delivered()
        self.gap['kind'] = 'evidence'
        external = dict(key='service', kind='external', project='other', owner='provider', basis='issue',
                        version='v2', artifact='service', condition='外部恢复', decider='member', origins=[])
        self.record['gaps'].append(external)
        self.add_decision(external, 'authorize')
        self.block()
        self.assertEqual(self.plan('audit'), dict(results={'tool': 'verified', 'service': 'external'}))
        self.read_denied = True
        self.assertEqual(self.plan(), dict(tool='unverified', service='external'))
        self.refuse()

    def test_version_prefix_does_not_match(self):
        self.delivered()
        self.delivery['content'] = 'v20 sha256-abcdef'
        self.gap['receipt']['sha256'] = decision.digest(self.delivery['content'])
        self.assertEqual(self.plan()['tool'], 'unverified')

    def test_reviewer_read_only(self):
        self.block()
        self.delivered()
        self.assertNotIn('review', self.plan('audit'))
        self.start_review()
        self.assertIn('review', self.plan('audit'))
        self.refuse()

    def test_alias_and_retry(self):
        self.drop_before = True
        with self.assertRaises(wait.CommandError):
            self.order(self.order()['preview'])
        self.gap['title'] = '别名'
        self.assertEqual(self.order()['state'], 'reconcile')
        self.base.trigger['attribution'] = dict(retry_of_task_id='old')
        with self.assertRaises(wait.CommandError):
            self.order()
        self.assertEqual(len(self.children), 1)

    def test_new_member_input(self):
        self.block()
        self.delivered()
        self.certify()
        self.posts.append(dict(self.base.reply, content='撤回实施授权'))
        self.refuse()

    def test_destination_already_waiting(self):
        self.delivered()
        self.rows[0].update(status='in_progress', status_category='started',
                            blocked_count=1, blocked_by=[dict(id='issue')])
        self.assertEqual(self.plan()['tool'], 'check_dependencies')
        with self.assertRaises(wait.CommandError):
            self.order()
        self.assertFalse(self.children or self.base.writes)

    def test_read_only_does_not_clear_other_gates(self):
        # 合成入口核验只证明固定版本的只读结果，不解除共享存储验收或成员决定。
        self.block()
        self.delivered()
        self.gap.update(kind='evidence', condition='入口与固定仓分离，读到同一提交', artifact='read-123')
        self.delivery['content'] = upstream.delivery_line(self.gap, '只读索引')
        self.bind(self.gap, '只读索引', '隔离只读入口复验')
        self.human(False)
        storage = dict(key='storage', kind='external', project='project', owner='operator', basis='issue',
                       version='v2', artifact='storage-123', condition='SMB 验收', decider='member', origins=[])
        self.record['gaps'].append(storage)
        self.add_decision(storage, 'authorize')
        self.assertEqual(self.plan('audit'), dict(results=dict(tool='verified', budget='original_reply',
                                                              storage='external')))
        storage.update(issue='child', owner='owner', receipt=self.gap['receipt'])
        self.assertEqual(self.plan()['storage'], 'unverified')
        self.refuse()

    def interrupt_restore(self, step, *, budget=False):
        if budget:
            self.base.stage = 'in_review'
        self.block()
        self.delivered()
        if budget:
            self.human(True)
        self.certify()
        self.base.faults[step] = test_wait.Crash()
        with self.assertRaises(test_wait.Crash):
            self.plan('restore')
        self.assertEqual(self.base.stage, 'blocked')
        return self.base.value.copy()

    def continue_intent(self, step, stage, *, budget=False):
        original = self.interrupt_restore(step, budget=budget)
        self.assertEqual(self.base.writes, ['consume'])
        self.assertEqual(self.plan('restore')['status'], stage)
        self.assertTrue(self.plan('restore')['read_only'])
        self.assertEqual(self.base.writes, ['consume', 'dispatch', 'seal', stage])
        self.assertLessEqual(original.items(), self.base.value.items())

    def test_same_run_after_technical_consumption(self):
        self.continue_intent('after_consume', 'in_progress')

    def test_same_run_before_dispatch_with_budget_answer(self):
        self.continue_intent('before_dispatch', 'in_review', budget=True)

    def test_pending_split_rechecks_original_evidence(self):
        original = self.interrupt_restore('after_consume', budget=True)
        b = self.base
        for change in (dict(delivered_comment_ids=['audit', 'extra']), dict(supplement_comment_ids=['extra']),
                       dict(attempt=2), dict(trigger_comment_id='ask')):
            with self.subTest(change=change), patch.dict(b.trigger, change):
                self.refuse()
        for row, change in ((self.posts[-1], dict(parent_id='thread')), (self.delivery, dict(revision=2)),
                            (self.skills[-1], dict(enabled=False)), (b.reply, dict(content='改答'))):
            with self.subTest(change=change), patch.dict(row, change):
                self.refuse()
        for field, value in (('run', 'retry'), ('revision', b.revision + 1), ('general', False)):
            with self.subTest(field=field), patch.object(b, field, value):
                self.refuse()
        self.assertEqual(b.value, original)
        self.assertEqual(b.writes, ['consume'])
        self.assertEqual(self.plan('restore')['status'], 'in_review')

    def test_interrupted_split_dispatch_never_replays(self):
        original = self.interrupt_restore('after_dispatch')
        self.refuse()
        self.base.run = 'retry'
        self.refuse()
        self.assertEqual(self.base.value, original)
        self.assertEqual(self.base.writes, ['consume', 'dispatch'])

    def test_order_requires_its_own_scope(self):
        self.src['decisions'].pop()
        with self.assertRaises(wait.CommandError):
            self.order()
        self.assertFalse(self.children or self.meta)

    def test_order_while_member_gate_remains(self):
        self.human(False)
        self.block()
        original = self.base.value.copy()
        result = self.order(self.order()['preview'])
        self.assertEqual(result['state'], 'created')
        self.assertEqual(self.base.value, original)
        self.assertEqual(self.base.stage, 'blocked')
        self.assertEqual(self.order()['state'], 'reconcile')
        self.assertEqual(len(self.children), 1)

    def test_order_delegation(self):
        self.block()
        self.base.trigger = self.delegation('thread', 'first')
        preview = self.order()['preview']
        with patch.dict(self.base.trigger['attribution'], delegated_from_task_id='unrelated'):
            with self.assertRaises(wait.CommandError):
                self.order(preview)
        self.assertFalse(self.meta or self.children)
        self.assertEqual(self.order(preview)['state'], 'created')
        self.assertEqual(len(self.children), 1)

    def test_order_delivery_changes_after_reservation(self):
        self.block()
        self.base.trigger = self.delegation('thread', 'first')

        def drift(*args, **kw):
            result = self.call(*args, **kw)
            if args[:3] == ('issue', 'metadata', 'set'):
                self.base.trigger['delivered_comment_ids'].append('joined')
            return result

        wait.client.side_effect = drift
        with self.assertRaises(wait.CommandError):
            self.order(self.order()['preview'])
        self.assertTrue(self.meta)
        self.assertFalse(self.children)

    def test_review_request_bound_to_thread_sender_and_run(self):
        self.block()
        self.delivered()
        self.start_review()
        for fields in [dict(parent_id='wrong'), dict(author_id='other'), dict(revision=2),
                       dict(source_task_id='result'), dict(created_at=self.time(-60))]:
            with patch.dict(self.posts[-1], fields), self.assertRaises(wait.CommandError):
                self.plan('audit')
        for change in [dict(attempt=2), dict(coalesced_comment_ids=['extra']), dict(trigger_thread_id='other'),
                       dict(delivered_comment_ids=[]), dict(supplement_comment_ids=['extra'])]:
            with patch.dict(self.base.trigger, change), self.assertRaises(wait.CommandError):
                self.plan('audit')
        for fields in [dict(source='direct_human'), dict(precise=False), dict(delegated_from_task_id=None),
                       dict(retry_of_task_id='old'), dict(evidence=dict(kind='comment', ref_id='thread'))]:
            with patch.dict(self.base.trigger['attribution'], fields), self.assertRaises(wait.CommandError):
                self.plan('audit')
        self.assertFalse(self.base.writes)
        marker = self.plan('audit')['review']
        self.receive(marker)
        with patch.dict(self.review_trigger['attribution'], delegated_from_task_id='result'):
            self.refuse()
        for fields in [dict(delegated_from_task_id='first'), dict(precise=False), dict(source='system'),
                       dict(rerun_of_task_id='old'), dict(evidence=dict(kind='comment', ref_id='ask'))]:
            with patch.dict(self.base.trigger['attribution'], fields):
                self.refuse()
        self.assertEqual(self.plan('restore')['status'], 'in_progress')

    def test_active_review_bindings_required_at_both_ends(self):
        self.block()
        self.delivered()
        self.start_review()
        for skill in self.skills:
            for enabled in (False, None):
                with patch.dict(skill), self.assertRaises(wait.CommandError):
                    skill['enabled'] = enabled
                    if enabled is None:
                        skill.pop('enabled')
                    self.plan('audit')
        self.receive(self.plan('audit')['review'])
        for skill in self.skills:
            with patch.dict(skill, enabled=False):
                self.refuse()
        self.skills.append(dict(self.skills[1], enabled=False))
        self.refuse()
        self.assertFalse(self.base.writes)

    def test_omitted_review_before_audit_and_consumption(self):
        self.block()
        self.delivered()
        self.human(False)
        self.record['gaps'].pop()
        self.start_review()
        self.assertEqual(self.plan('audit'), dict(results=dict(tool='verified')))
        # 即便有与漏项清单完全匹配的标记，原席仍须独立从来源反查。
        card = wait.client('issue', 'get', 'issue')
        run = wait.active_run('issue', *wait.identity())
        key = upstream.review_key(card, wait.record('issue'), self.record, self.sources, run, self.posts)
        self.receive(upstream.MARK + key)
        with self.assertRaisesRegex(wait.CommandError, '遗漏'):
            self.plan('restore')
        self.assertFalse(self.base.writes)

    def test_omitted_or_relabelled_item(self):
        self.block()
        self.delivered()
        self.human(True)
        self.start_review()
        budget = self.record['gaps'][-1]
        for change in [dict(version='v3'), dict(kind='implementation'), dict(decider='other')]:
            with patch.dict(budget, change):
                self.assertNotIn('review', self.plan('audit'))
        self.src['decisions'].append(dict(scope='tools/second', version='v2', action='authorize'))
        self.assertNotIn('review', self.plan('audit'))
        self.assertFalse(self.base.writes)

    def test_nested_ambiguous_or_drifted_delivery(self):
        self.block()
        self.delivered()
        self.certify()
        with patch.dict(self.delivery, parent_id='discussion'):
            self.refuse()
        with patch.dict(self.gap['receipt'], retest='别项复验'):
            self.refuse()
        line = self.delivery['content']
        for body in ['v2 sha256-abcdef', line + '\n' + line, line.replace('v2', 'v20'),
                     line.replace('passed', 'failed'), line.replace('返回校验值', '旧验收'),
                     line.replace('tools/tool', 'other/tool'), line.replace('result-index', 'unrelated')]:
            self.delivery['content'] = body
            self.bind(self.gap)
            self.assertEqual(self.plan()['tool'], 'unverified')
        self.assertFalse(self.base.writes)

    def test_one_post_two_scopes(self):
        self.block()
        self.delivered()
        self.gap.update(kind='evidence', condition='只读入口一致', artifact='read-123')
        storage = dict(self.gap, key='storage', kind='external', artifact='storage-123',
                       condition='SMB 验收', origins=[])
        self.record['gaps'].append(storage)
        self.add_decision(storage, 'authorize')
        self.start_review()
        read = upstream.delivery_line(self.gap, 'read-result')
        for other in ['旧版 v1 storage-123 已过期。', upstream.delivery_line(dict(storage, version='v1'), 'smb')]:
            self.delivery['content'] = read + '\n' + other
            self.bind(self.gap, 'read-result')
            self.bind(storage, 'smb')
            self.assertEqual(self.plan('audit'), dict(results=dict(tool='verified', storage='unverified')))
        self.delivery['content'] = read + '\n' + upstream.delivery_line(storage, 'smb')
        self.bind(self.gap, 'read-result')
        self.bind(storage, 'smb')
        self.assertEqual(self.plan('audit'), dict(results=dict(tool='shared_retest', storage='shared_retest')))
        self.bind(storage, 'smb', '独立存储实测')
        self.receive(self.plan('audit')['review'])
        self.assertEqual(self.plan('restore')['status'], 'in_progress')

    def test_same_general_flow_before_migration(self):
        self.base.stage = 'in_review'
        self.block()
        self.delivered()
        old = self.base.value.copy()
        self.human(True)
        self.start_review()
        self.base.general = False
        with self.assertRaises(wait.CommandError):
            self.plan('audit')
        self.base.general = True
        self.receive(self.plan('audit')['review'])
        self.base.general = False
        self.refuse()
        self.assertEqual(self.base.value, old)
        self.base.general = True
        self.assertEqual(self.plan('restore')['status'], 'in_review')
        self.assertTrue(self.plan('restore')['read_only'])
        self.assertEqual(self.base.writes, ['consume', 'dispatch', 'seal', 'in_review'])
        self.assertLessEqual(old.items(), self.base.value.items())

    def test_certificate_must_reply_to_its_own_delegation(self):
        self.block()
        self.delivered()
        self.certify()
        ask, certificate = self.posts[-2:]
        self.posts.append(dict(ask, id='parallel', content='另一分支'))
        for parent in ('thread', 'parallel', 'missing', None):
            with patch.dict(certificate, parent_id=parent):
                self.refuse()
        with patch.dict(self.base.trigger, trigger_thread_id='wrong'):
            self.refuse()
        with patch.dict(self.base.trigger, trigger_thread_id='thread'):
            self.assertEqual(self.plan('restore')['status'], 'in_progress')

    def test_multiple_delegations_to_reviewer(self):
        self.block()
        self.delivered()
        self.start_review()
        self.posts.append(dict(self.posts[-1], id='parallel'))
        marker = self.plan('audit')['review']

        def repeated(*args, **kw):
            rows = self.call(*args, **kw)
            if args == ('issue', 'runs', 'issue'):
                rows.append(dict(rows[-1], id='another', **self.delegation('parallel', 'first')))
            return rows

        wait.client.side_effect = repeated
        with self.assertRaisesRegex(wait.CommandError, '多次复核委派'):
            self.plan('audit')
        self.receive(marker)
        self.refuse()
        self.assertFalse(self.base.writes)

    def test_nested_marker_blocks_second_audit_and_ordinary_reply(self):
        self.block()
        self.delivered()
        self.human(True)
        self.certify()
        self.rows[0]['revision'] += 1
        self.assertEqual(self.plan()['tool'], 'unverified')
        self.base.run = 'assess'
        self.base.trigger = dict(self.review_trigger, agent_id='other')
        with self.assertRaisesRegex(wait.CommandError, '已有重审结论'):
            self.plan('audit')
        self.base.run = 'member-event'
        self.base.trigger = dict(kind='comment', attempt=1, trigger_comment_id='reply',
                                 delivered_comment_ids=['reply'], attribution=dict(
                                     source='direct_human', precise=True, evidence=dict(kind='comment', ref_id='reply')))
        self.base.args.action = 'resume'
        for parent in ('ask', 'thread', 'reply'):
            with patch.dict(self.posts[-1], parent_id=parent), self.assertRaisesRegex(wait.CommandError, '已有拆分重审'):
                wait.handle(self.base.args)
        self.assertFalse(self.base.writes)

    def test_conflicting_markers_and_foreign_threads(self):
        self.block()
        self.delivered()
        self.certify()
        extra = dict(self.posts[-1], id='another', parent_id='thread')
        self.posts.append(extra)
        self.refuse()
        self.posts.pop()
        # 另一根帖的历史标记不属于本次等待。
        def separate(*args, **kw):
            data = self.call(*args, **kw)
            if args[:4] == ('issue', 'comment', 'list', 'issue'):
                if '--roots-only' in args:
                    data.append(dict(id='outside', reply_count=1))
                elif 'outside' in args:
                    return [dict(self.base.root, id='outside'), dict(extra, parent_id='outside')]
            return data

        wait.client.side_effect = separate
        self.assertEqual(self.plan('restore')['status'], 'in_progress')

    def check_late_delivery(self, change):
        self.block()
        original = self.base.value.copy()
        self.delivered()
        self.certify()
        self.posts.append(dict(self.posts[-1], id='extra', parent_id='thread', content='补充'))
        self.base.revision += 1
        seen = []

        def late(*args, **kw):
            data = self.call(*args, **kw)
            if 'seal' in self.base.writes and args == ('issue', 'runs', 'child'):
                self.base.trigger.update(change)
            if args == ('issue', 'runs', 'issue', '--active'):
                seen.append(all(data[0].get(k) == v for k, v in change.items()))
            return data

        wait.client.side_effect = late
        with self.assertRaisesRegex(wait.CommandError, '触发来源已变化'):
            self.plan('restore')
        self.assertTrue(seen[-1])
        self.assertEqual(self.base.stage, 'blocked')
        self.assertEqual(self.base.writes, ['consume', 'dispatch', 'seal'])
        self.assertLessEqual(original.items(), self.base.value.items())
        self.base.trigger = self.delegation('audit', 'assess')
        self.base.run = 'next'
        self.refuse()

    def test_final_delivery_list_changed(self):
        self.check_late_delivery(dict(delivered_comment_ids=['audit', 'extra']))

    def test_final_supplement_changed(self):
        self.check_late_delivery(dict(supplement_comment_ids=['extra']))

    def test_ordinary_reply_late_delivery(self):
        self.block()
        self.human(True)
        self.base.args.action = 'resume'
        self.base.trigger = dict(kind='comment', attempt=1, trigger_comment_id='reply',
                                 delivered_comment_ids=['reply'], attribution=dict(
                                     source='direct_human', precise=True, evidence=dict(kind='comment', ref_id='reply')))
        self.base.run_change('seal', lambda: self.base.trigger.update(delivered_comment_ids=['reply', 'extra']))
        self.assertEqual(self.base.writes, ['consume', 'dispatch', 'seal'])
        self.assertEqual(self.base.stage, 'blocked')
        self.base.run = 'another'
        self.base.reject()
