"""合成的跨项目交付、原帖与原生运行，不读取真实项目资料。"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import unittest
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
        self.base.trigger = dict(attempt=1, kind='direct')
        wait.client.side_effect = self.call

    @staticmethod
    def time(n):
        return (datetime.now(timezone.utc) + timedelta(seconds=n)).isoformat()

    def add_decision(self, gap, action, src=None, **kwargs):
        src = src or self.src
        d = dict(action=action, scope=gap['project'] + '/' + gap['key'], version='v2', **kwargs)
        src['decisions'].append(d)
        gap['origins'].append(dict(kind='user', ref=src['ref'], revision=src['revision'],
                                   quote=self.base.description if src == self.src else self.base.reply['content'], **d))

    def call(self, *args, **kw):
        if args[:2] == ('agent', 'get'):
            return dict(id=args[2], workspace_id='ws', skills=[dict(name='feipi-multica-operations'),
                        dict(name='feipi-multica-manage-requirements')], runtime_bound=True, instructions='仅受托',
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
            return [dict(id=k, issue_id=args[2], agent_id=owner, workspace_id='ws', attempt=1,
                         status='completed', started_at=self.time(-20), completed_at=self.time(10))
                    for k, owner in [('first', 'owner'), ('result', 'owner'), ('assess', 'other')]]
        return self.base.call(*args, **kw)

    def order(self, send=None):
        return producer.order(self.record, self.sources, 'tool', self.body, send)

    def plan(self, action='plan'):
        return upstream.handle(action, self.record, self.sources)

    def delivered(self):
        self.rows = [dict(id='child', workspace_id='ws', project_id='tools', assignee_type='agent',
                          assignee_id='owner', status='done', status_category='done', blocked_count=0, revision=9)]
        self.delivery = dict(id='proof', author_type='agent', author_id='owner', issue_id='child',
                             content='v2 sha256-abcdef', revision=1, source_task_id='result', created_at=self.time(-3))
        self.gap.update(issue='child', receipt=dict(comment='proof', revision=9, retest='同一用例通过',
                                                    sha256=decision.digest(self.delivery['content'])))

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

    def certify(self):
        audit = self.plan('audit')
        self.posts.append(dict(id='audit', issue_id='issue', author_id='other', author_type='agent',
                               parent_id='thread', revision=1, content=audit.get('review', upstream.MARK + 'invalid'), created_at=self.time(2),
                               source_task_id='assess'))
        self.base.revision += 1
        self.base.trigger = dict(kind='comment', attempt=1, trigger_comment_id='audit',
                                 delivered_comment_ids=['audit'])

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
        self.base.owner = 'owner'
        original = self.call

        def review(*args, **kw):
            if args[:3] == ('issue', 'runs', 'issue') and '--active' in args:
                return [dict(original(*args, **kw)[0], agent_id='other')]
            return original(*args, **kw)

        wait.identity.side_effect = lambda: ('ws', 'other', self.base.run)
        wait.client.side_effect = review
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
        self.delivery['content'] = 'v2 read-123 两次只读相同，退出后目录干净'
        self.gap['receipt'].update(sha256=decision.digest(self.delivery['content']), retest='隔离只读入口复验')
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

    def test_lost_consumption_and_missing_authority(self):
        self.block()
        self.delivered()
        self.certify()
        self.base.faults['after_consume'] = test_wait.Crash()
        with self.assertRaises(test_wait.Crash):
            self.plan('restore')
        self.base.run = 'retry'
        self.refuse()
        self.assertEqual(self.base.writes, ['consume'])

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
