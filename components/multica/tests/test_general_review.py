"""以原生 CLI 的评论、Run、角色和修订结构重放 General。无网络或真实资料。"""
from copy import deepcopy
import json
import os
from pathlib import Path
from runpy import run_path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib import maintenance_checks as checks
from lib.maintenance_recovery import DECISIONS, SKILL, binding, fingerprint

gate = run_path(str(SKILL / 'scripts/general_review.py'))


def uid():
    return str(uuid4())


class General(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder)
        self.workspace, self.owner, self.reviewer, pid, key, rid = (uid() for _ in range(6))
        self.card = dict(id=key, project_id=pid, workspace_id=self.workspace, revision=6, description_revision=1,
                         status='in_review', assignee_type='agent', assignee_id=self.owner, blocked_count=0,
                         description='合成验收', blocked_by=[])
        self.project = dict(id=pid, workspace_id=self.workspace, lead_id=self.owner, lead_type='agent',
                            description='项目范围', workflow_id=uid())
        self.steps = [dict(status_key=k, handler=dict(type='project_lead' if k == 'todo' else 'none'))
                      for k in 'backlog todo in_progress in_review blocked done cancelled'.split()]
        self.flow = dict(project_id=pid, uses_default=False, workflow=dict(id=self.project['workflow_id'],
                         workspace_id=self.workspace, is_default=False, steps=self.steps,
                         description='[workbench workflow key: kit-general]', name='General'))
        self.agents = [dict(id=k, workspace_id=self.workspace, name=n, runtime_id=rid, runtime_bound=True,
                            permission_mode='private', visibility='private', instructions=n,
                            skills=[dict(name=gate['OPERATIONS'], enabled=True)]) for k, n in
                       ((self.owner, '原席'), (self.reviewer, '独立席'))]
        self.agents[1]['skills'].append(dict(name='feitato-mode-verifier', enabled=True))
        self.runtime = dict(workspace_id=self.workspace, status='online', id=rid)
        self.now = '2026-01-01T12:00:00Z'
        self.event = dict(id=uid(), action='status_changed', actor_type='agent', actor_id=self.owner,
                          created_at=self.now, details={'from': 'in_progress', 'to': 'in_review'})
        self.runs = [dict(id=uid(), issue_id=key, workspace_id=self.workspace, agent_id=self.owner,
                          status='running', attempt=1, started_at=self.now, delivered_comment_ids=[], kind='direct')]
        self.record = dict(issue=key, project=pid, revision=6, reviewer=self.reviewer, version='v2',
                           artifact='a' * 40, scope='implement', independent=True, operator=self.owner,
                           workflow='flow', automatic=True, risk='low', verified=True, checks=['隔离验证'],
                           authorized=True, retry_pending=False, gates_passed=True, returns=0,
                           description=fingerprint(self.card['description']), decider=uid())
        self.comments, self.wakes, self.writes = [], [], []
        self.sources, self.record['origins'] = [], []
        self.record['authority'] = self.member('authorize', '授权本版合成实现')
        self.member('independent', '按项目门禁独立验证', reviewer=self.reviewer, artifact=self.record['artifact'])
        self.blocked = self.lost = False

    def member(self, action, content, **extra):
        cid = uid()
        self.comments.append(dict(id=cid, revision=1, author_type='member', author_id=self.record['decider'],
                                  issue_id=self.card['id'], content=content))
        decision = dict(action=action, scope=self.record['scope'], version=self.record['version'], **extra)
        self.sources.append(dict(ref=cid, revision=1, author_type='member', mode='quote',
                                 author_id=self.record['decider'], sha256=DECISIONS['digest'](content),
                                 decisions=[decision]))
        self.record['origins'].append(dict(kind='user', ref=cid, revision=1, quote=content, **decision))
        return cid

    def identity(self):
        return self.workspace, self.runs[0]['agent_id'], self.runs[0]['id']

    def __call__(self, *args, **kwargs):
        if not args or not isinstance(args[0], str):
            return super().__call__(*args, **kwargs)
        if args[:3] == ('issue', 'comment', 'add'):
            return self.post(args)
        if args[:3] == ('issue', 'comment', 'list'):
            if '--roots-only' in args:
                return [dict(c, reply_count=sum(r.get('parent_id') == c['id'] for r in self.comments))
                        for c in self.comments if not c.get('parent_id')]
            self.assertEqual(args[-2:], ('--tail', '30'))
            ref = args[5]
            index = {c['id']: c for c in self.comments}
            while ref in index and index[ref].get('parent_id'):
                ref = index[ref]['parent_id']
            return deepcopy([c for c in self.comments if c['id'] == ref or c.get('parent_id') == ref])
        if args[0] == 'issue':
            self.assertIn(self.card['id'], args)
        for prefix, result in [(('issue', 'get'), self.card), (('issue', 'wakeup', 'list'), self.wakes),
                               (('issue', 'timeline'), [self.event]), (('project', 'get'), self.project),
                               (('issue', 'runs'), self.runs[:1] if '--active' in args else self.runs),
                               (('project', 'workflow'), self.flow), (('agent', 'list'), self.agents),
                               (('runtime', 'list'), [self.runtime]), (('project', 'resource'), [])]:
            if args[:len(prefix)] == prefix:
                return deepcopy(result)
        self.fail(args)

    def post(self, args):
        self.assertNotIn('--content', args)
        self.assertEqual(args[3], self.card['id'])
        path = Path(args[args.index('--content-file') + 1])
        self.assertEqual(path.parent.resolve(), Path.cwd())
        parent = args[args.index('--parent') + 1] if '--parent' in args else None
        _, actor, task = self.identity()
        receiver = self.reviewer if actor == self.owner else self.owner
        body = path.read_text(encoding='utf-8')
        self.assertEqual(body.count('mention://'), 1)
        self.assertIn('mention://agent/' + receiver, body)
        self.writes.append(args)
        cid = uid()
        self.comments.append(dict(id=cid, issue_id=self.card['id'], author_id=actor, author_type='agent',
                                  content=body, parent_id=parent, revision=1, source_task_id=task))
        self.card['revision'] += 1
        self.event = dict(type='comment', id=cid)
        if self.blocked:
            return dict(id=cid, trigger_outcomes=[dict(status='blocked', reason_code='invocation_not_allowed')])
        self.runs.insert(0, dict(id=uid(), agent_id=receiver, workspace_id=self.workspace, issue_id=self.card['id'],
                                status='queued', kind='comment', attempt=1, trigger_comment_id=cid,
                                delivered_comment_ids=[]))
        if self.lost:
            raise TimeoutError('已投递但丢响应')
        return dict(id=cid, trigger_outcomes=[dict(target_type='agent', target_id=receiver,
                                                  status='queued', reason_code='success')])

    def arrival(self, complete=True):
        if complete:
            self.runs[1].update(status='completed', completed_at=self.now)
        r = self.runs[0]
        r.update(status='running', started_at=self.now, delivered_comment_ids=[r['trigger_comment_id']])
        self.record['revision'] = self.card['revision']

    def plan(self, action='request', text='合成说明'):
        return gate['prepare'](self, self.identity(), self.record, self.reviewer, action, text)

    def send(self, action='request', plan=None):
        plan = plan or self.plan(action)
        who = self.identity()
        return gate['send'](self, lambda: who, self.record, self.reviewer, action, '合成说明', plan)

    def returned(self, action='pass'):
        request = self.send()
        self.assertEqual(request['state'], 'queued')
        self.arrival()
        self.send(action)
        self.assertEqual(self.comments[-1]['parent_id'], request['comment'])
        self.arrival()
        self.record['review'] = gate['verify_return'](self, self.identity(), self.record, self.reviewer)
        self.assertEqual(self.record['review']['action'], action)

    def advance(self):
        def write(client, *args):
            self.assertEqual(args[-1], '--no-start')
            self.writes.append(args)
            self.card.update(status=args[2], revision=self.card['revision'] + 1)

        self.record['binding'] = binding(self.card, self.owner)
        run = self.identity()[2]
        with patch.dict(os.environ, MULTICA_AGENT_ID=self.owner), patch.object(checks, 'current_task', return_value=run), \
                patch.object(checks, 'in_task_context', return_value=True):
            return checks.advance(self, dict(record=self.record, current_run=run), 1,
                                  lambda c, p: (self.owner, 'flow'), write, sources=self.sources)

    def test_cli_preview_and_return(self):
        with patch.object(sys, 'path', [str(SKILL / 'scripts'), *sys.path]), patch.dict(sys.modules):
            import delivery
            import wait

            def invoke(action, *extra):
                Path('record').write_text(json.dumps(self.record))
                who = self.identity()
                with patch.object(sys, 'argv', ['general_review.py', action, 'record', *extra]), \
                        patch.object(wait, 'identity', return_value=who):
                    return gate['main']()

            Path('sources').write_text(json.dumps(self.sources))
            Path('message').write_text('合成结果', encoding='utf-8')
            with patch.object(delivery, 'client', self), \
                    patch.object(wait, 'task_lock', lambda: TemporaryDirectory()):
                args = ('request', '--sources', 'sources', '--message', 'message')
                preview = invoke(*args)['preview']
                with self.assertRaises(ValueError):
                    invoke(*args, '--send', '过期')
                self.assertFalse(self.writes)
                invoke(*args, '--send', preview)
                self.arrival()
                self.assertEqual(invoke('receive')['action'], 'review')
                args = ('pass', '--message', 'message')
                invoke(*args, '--send', invoke(*args)['preview'])
                self.arrival()
                self.assertTrue(invoke('receive')['passed'])
                self.assertEqual(len(self.writes), 2)

    def test_live_return_precedes_completion(self):
        self.returned()
        self.assertEqual(self.advance()['target'], 'done')
        self.assertEqual(len(self.writes), 3)
        self.assertEqual(self.card['assignee_id'], self.owner)

    def test_revision_only_by_original_owner(self):
        self.returned('revise')
        with patch.dict(self.record, returns=checks.MAX_RETURNS), self.assertRaises(ValueError):
            self.advance()
        self.assertEqual(self.advance()['target'], 'in_progress')

    def test_unverified_and_invented_pass(self):
        self.returned('unverified')
        self.record['review'].update(action='pass', passed=True)
        with self.assertRaises(ValueError):
            self.advance()
        self.assertEqual(len(self.writes), 2)

    def test_drift_and_forgery(self):
        self.returned()
        request, reply = self.comments[-2:]
        for row, updates in [(request, dict(deleted_at=self.now)), (request, dict(author_id=self.reviewer)),
                             (reply, dict(revision=2)), (reply, dict(parent_id=uid())),
                             (reply, dict(author_type='member')), (reply, dict(source_task_id=uid())),
                             (reply, dict(content=reply['content'].replace('合成说明', '替换正文'))),
                             (self.record, dict(operator=self.reviewer)), (self.record, dict(artifact='z')),
                             (self.record, dict(independent=False)), (self.record, dict(version='v1')),
                             (self.runs[1], dict(status='failed')), (self.runs[0], dict(delivered_comment_ids=[])),
                             (self.runs[0], dict(trigger_comment_id=uid())), (self.card, dict(description_revision=2)),
                             (self.agents[1], dict(instructions='变更')),
                             (self.project, dict(lead_id=uid())), (self.record['review'], dict(evidence=uid()))]:
            with self.subTest(change=updates), patch.dict(row, updates), self.assertRaises(ValueError):
                self.advance()
        self.assertEqual(len(self.writes), 2)

    def test_no_second_route_or_implicit_role(self):
        for row, change in [(self.record, dict(reviewer=self.owner)), (self.runtime, dict(status='offline')),
                            (self.agents[1], dict(skills=[])), (self.agents[1], dict(archived_at=self.now)),
                            (self.agents[1], dict(runtime_bound=False)), (self.card, dict(project_id=uid())),
                            (self.card, dict(status='backlog')), (self.card, dict(status='done')),
                            (self.card, dict(blocked_count=1)), (self.steps[3], dict(handler=dict(type='agent'))),
                            (self.runs[0], dict(coalesced_comment_ids=[uid()]))]:
            with self.subTest(change=change), patch.dict(row, change), self.assertRaises(ValueError):
                gate['prepare'](self, self.identity(), self.record, self.record['reviewer'], 'request', '说明')
        with self.assertRaises(ValueError):
            self.plan(text='[重复](mention://agent/' + self.reviewer + ')')
        self.wakes.append(dict(enabled=True))
        with self.assertRaises(ValueError):
            self.send()
        self.assertFalse(self.writes)

    def test_overlap_and_repeated_mention(self):
        self.send()
        self.arrival(complete=False)
        with self.assertRaisesRegex(ValueError, '前席'):
            self.plan('pass')
        self.runs[1].update(status='completed', completed_at=self.now)
        self.send('pass')
        self.arrival()
        with self.assertRaises(ValueError):
            self.send()
        self.assertEqual(len(self.writes), 2)

    def test_drift_after_preview(self):
        plan = self.plan()
        self.card['revision'] += 1
        with self.assertRaises(ValueError):
            self.send(plan=plan)
        self.assertFalse(self.writes)

    def test_blocked_no_retry(self):
        self.blocked = True
        with self.assertRaisesRegex(ValueError, 'invocation_not_allowed'):
            self.send()
        self.record['revision'] += 1
        with self.assertRaises(ValueError):
            self.send()
        self.assertEqual(len(self.writes), 1)

    def test_permission_and_current_member_sources(self):
        gate['check_inputs'](self, DECISIONS, self.record, self.sources)
        self.comments[0]['content'] = '等待新的用户决定'
        with self.assertRaises(ValueError):
            gate['check_inputs'](self, DECISIONS, self.record, self.sources)
        self.assertEqual(self.writes, [])

    def test_race_at_send_is_detected_without_replay(self):
        real = self.post

        def race(args):
            saved = real(args)
            self.agents[1]['instructions'] = '并发修改'
            return saved

        with patch.object(self, 'post', side_effect=race), self.assertRaises(ValueError):
            self.send()
        self.assertEqual(len(self.writes), 1)

    def test_duplicate_delivery_cannot_authorize_completion(self):
        self.returned()
        self.runs.append(dict(self.runs[1], id=uid()))
        with self.assertRaisesRegex(ValueError, '其他派发'):
            self.advance()
        self.assertEqual(len(self.writes), 2)

    def test_lost_receipt_no_retry(self):
        self.lost = True
        with self.assertRaises(TimeoutError):
            self.send()
        with self.assertRaises(ValueError):
            self.send()
        self.assertEqual(len(self.writes), 1)

    def test_human_gate_withdrawal_keeps_other_limits(self):
        def authorize():
            gate['authorize'](DECISIONS, self.record, self.sources, self.reviewer)

        self.member('review', '逐句等我确认', question='逐句')
        with self.assertRaises(ValueError):
            authorize()
        self.member('withdraw', '撤回逐句确认')
        old = self.sources[-2]
        old['history'], old['decisions'] = old['decisions'], []
        for scope in ['cleanup', 'other-repo']:
            self.member('authorize', '此前可在此范围操作')
            self.sources[-1]['decisions'][0]['scope'] = scope
            self.record['origins'][-1]['scope'] = scope
            changed = dict(self.record, scope=scope, authority=self.sources[-1]['ref'])
            self.assertTrue(DECISIONS['authority'](changed, self.sources)['authorized'])
            self.member('deny', '禁止超出原范围')
            self.sources[-1]['decisions'][0]['scope'] = scope
            self.assertFalse(DECISIONS['authority'](changed, self.sources)['authorized'])
        authorize()
        with patch.dict(self.sources[1]['decisions'][0], reviewer=uid()), self.assertRaises(ValueError):
            authorize()
        self.member('deny', '不得继续实施')
        with self.assertRaises(ValueError):
            authorize()
        self.assertFalse(self.writes)
