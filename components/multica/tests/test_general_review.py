"""以原生 CLI 的评论、Run、角色和修订结构重放 General。无网络或真实资料。"""
from copy import deepcopy
import json
import os
import subprocess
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
                          attribution=dict(source='direct_human', precise=True,
                                           evidence=dict(kind='issue_assignment', ref_id=key)),
                          status='running', attempt=1, started_at=self.now, delivered_comment_ids=[], kind='direct')]
        flow = self.flow['workflow']
        self.workflow = fingerprint([self.workspace, pid, flow['id'], flow['description'], self.steps, self.owner,
                                     self.agents[0]['instructions'], [], self.project['description']])
        self.record = dict(issue=key, project=pid, revision=6, reviewer=self.reviewer, version='v2',
                           artifact='a' * 40, scope='implement', independent=True, operator=self.owner,
                           workflow=self.workflow, automatic=True, risk='low', verified=True, checks=['隔离验证'],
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
            if len(args) == 4:
                return deepcopy(self.comments)  # local_delivery.gate 查当前 Run 的结果
            if '--roots-only' in args:
                return [dict(c, reply_count=len(self.thread(c['id'])) - 1)
                        for c in self.comments if not c.get('parent_id')]
            self.assertEqual(args[-2:], ('--tail', '30'))
            return self.thread(args[5])
        if args[0] == 'issue':
            self.assertIn(self.card['id'], args)
        for prefix, result in [(('issue', 'get'), self.card), (('issue', 'wakeup', 'list'), self.wakes),
                               (('issue', 'timeline'), [self.event]), (('project', 'get'), self.project),
                               (('issue', 'runs'), self.runs[:1] if '--active' in args else self.runs),
                               (('project', 'workflow'), self.flow), (('agent', 'list'), self.agents),
                               (('agent', 'get'), self.agents[0]),
                               (('runtime', 'list'), [self.runtime]), (('project', 'resource'), getattr(self, 'resources', []))]:
            if args[:len(prefix)] == prefix:
                return deepcopy(result)
        self.fail(args)

    def thread(self, ref):
        index = {c['id']: c for c in self.comments}

        def root(key):
            while key in index and index[key].get('parent_id'):
                key = index[key]['parent_id']
            return key

        return deepcopy([c for c in self.comments if root(c['id']) == root(ref)])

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
                                attribution=dict(source='delegation', precise=True, delegated_from_task_id=task,
                                                 evidence=dict(kind='comment', ref_id=cid)),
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

    def advance(self, during_write=None):
        def write(client, *args):
            self.assertEqual(args[-1], '--no-start')
            self.writes.append(args)
            if during_write:
                during_write()
            self.card.update(status=args[2], revision=self.card['revision'] + 1)

        self.record['binding'] = binding(self.card, self.owner)
        run = self.identity()[2]
        with patch.dict(os.environ, MULTICA_AGENT_ID=self.owner), patch.object(checks, 'current_task', return_value=run), \
                patch.object(checks, 'in_task_context', return_value=True):
            return checks.advance(self, dict(record=self.record, current_run=run), 1,
                                  lambda c, p: (self.owner, self.workflow), write, sources=self.sources)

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

    def local_result(self, *, isolated, reply):
        """仅模拟平台查询。复用操作包的临时 Git 仓，实际执行 apply、verify 和换列前的两项检查。"""
        with patch.object(sys, 'path', sys.path.copy()):
            fixture = run_path(str(SKILL / 'tests/test_local_delivery.py'))
        delivery = fixture['local']
        local = fixture['LocalDelivery']()
        self.addCleanup(local.doCleanups)
        local.setUp()
        if isolated:
            project = local.root / '.local/share/multica/projects/alpha'
            project.parent.mkdir(parents=True)
            local.repo.parent.rename(project)
            local.repo = project / 'repo'
        work = local.repo.with_name('run') if isolated else local.repo
        if isolated:
            work.mkdir(mode=0o700)
        rid = local.card['delivery_resource']
        resource = dict(id=rid, project_id=self.project['id'], workspace_id=self.workspace,
                        resource_type='local_directory', resource_ref=dict(
                            daemon_id='local', execution_mode='in_place', local_path=str(work)))
        self.resources = [resource]
        identity = dict(delivery.project_identity(local.repo), workspace=self.workspace, project=self.project['id'])
        if isolated:
            identity['launch'] = checks.launch_id(local.repo, resource)
        local.install(identity, 'v2' if isolated else 'v1')
        local.config.update(project=self.project['id'], workspace=self.workspace, source=str(local.repo))
        local.bind()
        self.record.update(artifact=local.head, delivery='local')
        self.sources[1]['decisions'][0]['artifact'] = self.record['origins'][1]['artifact'] = local.head
        self.returned()
        self.assertEqual(self.card['revision'], 8)
        self.runs[0]['work_dir'] = str(work)
        # 入口对有 description_revision 的卡按正文修订绑定提交归属。
        local.authorize(dict(self.card, revision=self.card['description_revision']))
        cli, turn = local.root / 'query', local.root / 'turn'
        cli.write_text("""#!/usr/bin/env python3
import json, sys
from pathlib import Path
state = json.loads(Path(__file__).with_name('state').read_text())
print(json.dumps(state[' '.join(sys.argv[1:3])]))
""")
        cli.chmod(0o700)
        state = {'issue get': self.card, 'issue runs': [self.runs[0]], 'project resource': self.resources}
        (local.root / 'state').write_text(json.dumps(state))
        turn.write_text(json.dumps(dict(active=True, env=dict(MULTICA_TASK_ID=self.runs[0]['id']))))
        turn.chmod(0o600)

        def invoke(action, *args):
            env = dict(PATH=os.environ['PATH'], MULTICA_CLI_PATH=str(cli), MULTICA_TASK_ENV_FILE=str(turn),
                       MULTICA_AGENT_ID=self.owner, MULTICA_WORKSPACE_ID=self.workspace,
                       FEIPI_PROJECT_REPO=str(local.repo), GIT_ALLOW_PROTOCOL='file', TMPDIR=str(local.root))
            cmd = [sys.executable, '-I', delivery.__file__, action, self.card['id'], *args]
            result = subprocess.run(cmd, cwd=local.repo, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        proof = invoke('apply', local.base, local.head)
        self.assertEqual(proof, invoke('verify'))
        self.assertEqual(fixture['git'](local.target, 'rev-parse', 'HEAD'), local.head)
        self.assertEqual(proof['revision'], 8)
        with self.assertRaises(ValueError):
            self.advance()  # 还没回写，不能结卡
        self.comments.append(dict(id=uid(), issue_id=self.card['id'], author_type='agent', author_id=self.owner,
                                  source_task_id=self.runs[0]['id'], revision=1,
                                  parent_id=self.comments[-1]['id'] if reply else None,
                                  content=f"/note\n\n交付 {local.head}，回执 {proof['receipt']}"))
        self.card['revision'] += 1
        self.record['revision'] = self.card['revision']
        return proof

    def test_direct_delivery_result_root_after_pass(self):
        self.local_result(isolated=False, reply=False)
        self.assertEqual(self.advance()['target'], 'done')
        self.assertEqual((len(self.writes), self.card['revision']), (3, 10))

    def test_isolated_delivery_result_reply_after_pass(self):
        self.local_result(isolated=True, reply=True)
        self.assertEqual(self.advance()['target'], 'done')
        self.assertEqual((len(self.writes), self.card['revision']), (3, 10))

    def test_local_result_cannot_cover_another_change(self):
        proof = self.local_result(isolated=False, reply=True)
        request, verdict, result = self.comments[-3:]
        # 回执只能从现场读回，普通接回不能使用检查点里的修订偏移。
        with patch.dict(self.record, delivery_proof=proof, delivery='non_code'), self.assertRaises(ValueError):
            self.advance()
        with patch.dict(self.card, revision=10), patch.dict(self.record, revision=10), \
                patch.object(self, 'comments', self.comments + [dict(result, id=uid(), source_task_id=uid())]), \
                self.assertRaisesRegex(ValueError, '修订'):
            self.advance()
        with patch.object(self, 'comments', self.comments + [dict(result, id=uid())]), \
                self.assertRaisesRegex(ValueError, '唯一的本地交付结果'):
            self.advance()
        for row, change in ((result, dict(revision=2)), (result, dict(source_task_id=uid())),
                            (result, dict(author_id=uid())), (result, dict(content=proof['head'])),
                            (result, dict(content=proof['receipt'])), (result, dict(parent_id=self.comments[0]['id'])),
                            (request, dict(revision=2)), (verdict, dict(revision=2)),
                            (self.runs[1], dict(agent_id=uid())), (self.project, dict(lead_id=uid())),
                            (self.resources[0], dict(id=uid())), (self.record['review'], dict(evidence=uid()))):
            with self.subTest(change=change), patch.dict(row, change), self.assertRaises(ValueError):
                self.advance()
        self.assertEqual((self.card['status'], len(self.writes)), ('in_review', 2))

    def test_recheck_resource_after_independent_return(self):
        self.local_result(isolated=True, reply=False)
        verify = checks.independent_return

        def changed(*args, **kwargs):
            receipt = verify(*args, **kwargs)
            self.resources[0]['id'] = uid()
            return receipt

        with patch.object(checks, 'independent_return', changed), self.assertRaisesRegex(ValueError, '交付副本'):
            self.advance()
        self.assertEqual((self.card['status'], len(self.writes)), ('in_review', 2))

    def test_live_return_precedes_completion(self):
        self.returned()
        self.assertEqual(self.advance()['target'], 'done')
        self.assertEqual(len(self.writes), 3)
        self.assertEqual(self.card['assignee_id'], self.owner)

    def check_return_delivery(self, action, target):
        old = uid()
        self.comments.append(dict(id=old, issue_id=self.card['id'], author_type='agent', author_id=uid(),
                                  revision=1, content='此前的跨项目重审'))
        self.card['revision'] = self.record['revision'] = 20
        self.returned(action)
        anchor = self.record['review']['evidence']
        # 只改变 --active 的回读，完整历史始终干净。末次变化发生在读完结论后。
        original = General.__call__
        for when in ('always', 'last'):
            for change in (dict(delivered_comment_ids=[anchor, old]), dict(delivered_comment_ids=[]),
                           dict(delivered_comment_ids=[old]), dict(supplement_comment_ids=[old]),
                           dict(coalesced_comment_ids=[old])):
                received = False

                def read(client, *args, **kwargs):
                    nonlocal received
                    rows = original(client, *args, **kwargs)
                    if '--thread' in args and anchor in args:
                        received = True
                    if '--active' in args and (received or when == 'always'):
                        rows[0].update(change)
                    return rows

                with self.subTest(when=when, change=change), patch.object(General, '__call__', read):
                    with self.assertRaises(ValueError):
                        self.advance()
                    self.assertEqual((self.card['status'], self.card['revision'], len(self.writes)), ('in_review', 22, 2))
        self.runs[0]['supplement_comment_ids'] = []
        self.assertEqual(self.advance()['target'], target)
        self.assertEqual(len(self.writes), 3)

    def test_pass_rechecks_single_delivery_before_done(self):
        self.check_return_delivery('pass', 'done')

    def test_revise_rechecks_single_delivery_before_return(self):
        self.check_return_delivery('revise', 'in_progress')

    def test_supplement_rejected_at_request_receive_and_reply(self):
        request = self.plan()
        extra = dict(supplement_comment_ids=[uid()])
        with patch.dict(self.runs[0], extra):
            with self.assertRaises(ValueError):
                self.plan()
            with self.assertRaises(ValueError):
                self.send(plan=request)
        self.assertFalse(self.writes)
        self.send()
        self.arrival()
        reply = self.plan('pass')
        for run in self.runs:
            with patch.dict(run, extra):
                with self.assertRaises(ValueError):
                    gate['receive'](self, gate['context'](self, self.identity(), self.record, self.reviewer))
                with self.assertRaises(ValueError):
                    self.send('pass', reply)
        self.assertEqual(len(self.writes), 1)

    def test_other_run_cannot_take_a_supplement_of_either_post(self):
        self.returned()
        for post in self.comments[-2:]:
            other = dict(self.runs[-1], id=uid(), supplement_comment_ids=[post['id']])
            with patch.object(self, 'runs', self.runs + [other]), self.assertRaises(ValueError):
                self.advance()
        self.assertEqual(len(self.writes), 2)

    def test_mixed_or_replayed_run_never_submits(self):
        self.returned()
        for idx in range(3):
            for change in (dict(wakeup_joined=True), dict(wakeup_id=uid()), dict(wakeup_system_rule=True),
                           dict(autopilot_id=uid()), dict(autopilot_run_id=uid()), dict(trigger='wakeup'),
                           dict(attribution=dict(rerun_of_task_id=uid())), dict(attribution=dict(retry_of_task_id=uid())),
                           dict(retry_of_task_id=uid()), dict(rerun_of_task_id=uid()), dict(attempt=2),
                           dict(supplement_comment_ids=[uid()]), dict(attribution=dict(supplement_comment_ids=[uid()]))):
                if 'attribution' in change:
                    change['attribution'] = dict(self.runs[idx]['attribution'], **change['attribution'])
                with self.subTest(run=idx, change=change), patch.dict(self.runs[idx], change), self.assertRaises(ValueError):
                    self.advance()
        self.assertEqual(len(self.writes), 2)

    def test_edited_description_cannot_authorize_delegation(self):
        self.comments.pop(0)
        self.card.update(creator_id=self.record['decider'], creator_type='member', description_revision=2)
        self.sources[0].update(ref=self.card['id'], revision=2, sha256=DECISIONS['digest'](self.card['description']))
        self.record['origins'][0].update(ref=self.card['id'], revision=2, quote=self.card['description'])
        self.record['authority'] = self.card['id']
        with self.assertRaisesRegex(ValueError, '编辑'):
            gate['check_inputs'](self, DECISIONS, self.record, self.sources)
        self.assertFalse(self.writes)

    def policy(self):
        self.comments.pop()
        self.sources[1].update(author_type='policy', document_sha256=DECISIONS['digest']('项目完整规则'))
        self.record['origins'][1].update(kind='rule')

    def test_policy_can_be_returned(self):
        self.policy()
        gate['authorize'](DECISIONS, self.record, self.sources, self.reviewer)
        gate['check_inputs'](self, DECISIONS, self.record, self.sources)
        self.returned()
        self.assertEqual(self.advance()['target'], 'done')

    def test_policy_revision_can_be_returned(self):
        self.policy()
        self.returned('revise')
        self.assertEqual(self.advance()['target'], 'in_progress')

    def test_workflow_or_document_only_cannot_authorize(self):
        self.policy()
        row = self.sources[1]
        text = '独立验证的受限摘要'
        self.record['origins'][1].pop('quote')
        self.record['origins'][1]['summary'] = text
        row.update(mode='summary', summary_sha256=DECISIONS['digest'](text))
        self.record['workflow'] = DECISIONS['digest']('整体工作流')
        for bad in (dict(document_sha256=None), dict(document_sha256='伪造'),
                    dict(document_sha256=row['sha256']), dict(document_sha256=self.record['workflow']),
                    dict(sha256=self.record['workflow'])):
            with self.subTest(bad=bad), patch.dict(row, bad), self.assertRaises(ValueError):
                gate['authorize'](DECISIONS, self.record, self.sources, self.reviewer)
        self.assertFalse(self.writes)

    def test_omitted_workflow_cannot_hide_policy_substitution(self):
        self.policy()
        self.record.pop('workflow')
        self.sources[1].update(sha256=self.workflow)
        with self.assertRaisesRegex(ValueError, '条文'):
            gate['check_inputs'](self, DECISIONS, self.record, self.sources)
        self.assertFalse(self.writes)

    def test_new_revocation_without_revision_bump_is_a_conflict(self):
        self.returned()
        with self.assertRaisesRegex(ValueError, '冲突'):
            self.advance(lambda: self.member('deny', '撤回'))
        self.assertEqual(len(self.writes), 3)

    def test_new_revocation_at_write_is_a_conflict(self):
        self.returned()

        def revoke():
            self.member('deny', '现在撤权')
            self.card['revision'] += 1

        with self.assertRaisesRegex(ValueError, '冲突'):
            self.advance(revoke)
        self.assertEqual(self.card['status'], 'done')
        self.assertEqual(len(self.writes), 3)

    def next_candidate(self):
        self.card.update(status='in_review', revision=self.card['revision'] + 1)
        self.record.update(revision=self.card['revision'], artifact=uid(), version=uid(), returns=0)
        self.record.pop('review', None)
        for row in self.sources:
            for item in row['decisions']:
                item.update(version=self.record['version'], artifact=self.record['artifact'])
        for item in self.record['origins']:
            item.update(version=self.record['version'], artifact=self.record['artifact'])
        self.event = dict(id=uid(), action='status_changed', actor_type='agent', actor_id=self.owner,
                          created_at=self.now, details={'from': 'in_progress', 'to': 'in_review'})

    def test_count_from_originals_across_runs_and_candidates(self):
        # 五次自查换列，另有成员退修计数。两者均不能充作独立退修。
        self.card['revision'] += 10
        self.record.update(revision=self.card['revision'], returns=5)
        self.returned('revise')
        first = self.advance()
        self.assertEqual(first['independent_returns'], 1)
        self.assertNotIn('returns', first)
        with self.assertRaises(ValueError):
            self.advance()
        self.next_candidate()
        self.returned('revise')
        self.assertEqual(self.advance()['independent_returns'], 2)
        self.next_candidate()
        self.returned('revise')
        with self.assertRaisesRegex(ValueError, '上限.*原席'):
            self.advance()
        self.assertEqual(self.card['status'], 'in_review')
        self.assertEqual(len(self.writes), 8)

    def test_renaming_both_posts_cannot_reset_the_limit(self):
        self.returned('revise')
        request, reply = self.comments[-2:]
        self.advance()
        self.next_candidate()
        self.returned('revise')
        self.assertEqual(self.advance()['independent_returns'], 2)
        for post in (request, reply):
            post.update(revision=2, content=post['content'].replace('**General · ', '**复核 · ', 1))
        self.card['revision'] += 2
        self.next_candidate()
        # 同一故障在新进程里也必须能从平台重新定位，不能依赖内存里的计数。
        with self.assertRaisesRegex(ValueError, request['id']):
            self.returned('revise')
            self.advance()
        self.assertEqual(self.card['status'], 'in_review')
        self.assertEqual(len(self.writes), 6)  # 第三轮预览即停止，没有多发评论或换列。

    def test_history_is_rechecked_after_preview_and_on_fresh_receive(self):
        self.returned('revise')
        request, reply = self.comments[-2:]
        self.advance()
        self.next_candidate()
        plan = self.plan()
        with patch.dict(request, revision=2, content='改写'), patch.dict(reply, revision=2, content='改写'):
            with self.assertRaisesRegex(ValueError, request['id']):
                self.send(plan=plan)
        self.assertEqual(len(self.writes), 3)
        self.returned('revise')
        for post in (request, reply):
            post.update(revision=2, content='替换标题及正文')
        fresh = run_path(str(SKILL / 'scripts/general_review.py'))
        with self.assertRaisesRegex(ValueError, request['id']):
            fresh['verify_return'](self, self.identity(), self.record, self.reviewer)
        self.assertEqual(len(self.writes), 5)

    def test_native_runs_reveal_missing_posts_and_old_reviewer(self):
        self.returned('revise')
        request, reply = self.comments[-2:]
        self.advance()
        self.next_candidate()
        with patch.object(self, 'comments', self.comments[:-2]), self.assertRaisesRegex(ValueError, request['id']):
            self.plan()
        old = uid()
        with patch.dict(self.runs[1], agent_id=old), patch.dict(reply, author_id=old), \
                self.assertRaisesRegex(ValueError, request['id']):
            self.plan()
        self.assertEqual(len(self.writes), 3)

    def change_roles(self, *, owner=True, reviewer=False):
        """仅更换夹具当前席位。历史评论和各轮 Run 的身份保持不变。"""
        self.runs[0].update(status='completed', completed_at=self.now)
        if owner:
            self.owner = uid()
            self.project.update(lead_id=self.owner)
            self.card.update(assignee_id=self.owner, revision=self.card['revision'] + 1)
            self.agents[0] = dict(self.agents[0], id=self.owner, name='新原席', instructions='新负责人')
        if reviewer:
            self.reviewer = uid()
            self.agents[1] = dict(self.agents[1], id=self.reviewer, name='新验证席')
            self.sources[1]['decisions'][0].update(reviewer=self.reviewer)
            self.record['origins'][1].update(reviewer=self.reviewer)
        flow = self.flow['workflow']
        self.workflow = fingerprint([self.workspace, self.project['id'], flow['id'], flow['description'], self.steps,
                                     self.owner, self.agents[0]['instructions'], [], self.project['description']])
        self.record.update(operator=self.owner, reviewer=self.reviewer, workflow=self.workflow)
        current = deepcopy(self.runs[-1])
        current.update(id=uid(), agent_id=self.owner, status='running', completed_at=None)
        self.runs.insert(0, current)
        self.next_candidate()
        gate['authorize'](DECISIONS, self.record, self.sources, self.reviewer)
        gate['check_inputs'](self, DECISIONS, self.record, self.sources)

    def two_revisions(self):
        self.returned('revise')
        first = self.comments[-2]['id']
        self.assertEqual(self.advance()['independent_returns'], 1)
        self.next_candidate()
        self.returned('revise')
        second = self.comments[-2]['id']
        self.assertEqual(self.advance()['independent_returns'], 2)
        return first + '|' + second

    def self_check_posts(self):
        first = self.runs[0]
        first.update(status='completed', completed_at=self.now)
        second = deepcopy(first)
        second.update(id=uid(), status='running', completed_at=None)
        self.runs.insert(0, second)
        root = dict(id=uid(), author_type='agent', author_id=self.owner, issue_id=self.card['id'],
                    source_task_id=first['id'], content='同席自查', revision=1)
        reply = dict(root, id=uid(), parent_id=root['id'], source_task_id=second['id'], content='更正自查说明')
        self.comments.extend([root, reply])
        self.card['revision'] += 2
        self.change_roles()
        return root, reply, first, second

    def test_edited_self_check_is_not_an_independent_review(self):
        root, reply, _, _ = self.self_check_posts()
        for left, right in ((2, 1), (1, 2), (2, 2)):
            with self.subTest(revisions=(left, right)):
                root['revision'], reply['revision'] = left, right
                self.card['revision'] += 1
                self.record['revision'] = self.card['revision']
                self.assertEqual(self.plan()['receiver'], self.reviewer)
                self.assertFalse(self.writes)
        self.returned('revise')
        self.assertEqual(self.advance()['independent_returns'], 1)

    def test_edited_self_check_requires_direct_unambiguous_sources(self):
        root, reply, first, second = self.self_check_posts()
        root['revision'] = 2
        for post, run in ((root, first), (reply, second)):
            for row, change in ((post, dict(author_id=uid())), (post, dict(source_task_id=None)),
                                (post, dict(content='[@独立席](mention://agent/' + self.reviewer + ')')),
                                (post, dict(content='')), (run, dict(delivered_comment_ids=None)),
                                (run, dict(status='failed')), (run, dict(completed_at=None)),
                                (run, dict(workspace_id=uid())), (run, dict(issue_id=uid())),
                                (run, dict(agent_id=uid())), (run, dict(wakeup_joined=True)),
                                (run, dict(delivered_comment_ids=[uid()])),
                                (run['attribution'], dict(precise=False)),
                                (run['attribution'], dict(source='delegation')),
                                (run['attribution'], dict(delegated_from_task_id=uid()))):
                with self.subTest(change=change), patch.dict(row, change), self.assertRaisesRegex(ValueError, root['id']):
                    self.plan()
            with patch.object(self, 'runs', self.runs + [deepcopy(run)]), self.assertRaises(ValueError):
                self.plan()
        self.assertFalse(self.writes)

    def test_edited_self_check_never_masks_delivery_elsewhere(self):
        root, reply, first, _ = self.self_check_posts()
        reply['revision'] = 2
        for post in (root, reply):
            for field in ('delivered_comment_ids', 'coalesced_comment_ids', 'supplement_comment_ids'):
                other = dict(first, id=uid(), **{field: [post['id']]})
                with patch.object(self, 'runs', self.runs + [other]), self.assertRaisesRegex(ValueError, root['id']):
                    self.plan()
        self.assertFalse(self.writes)

    def test_edited_self_check_does_not_hide_a_real_prior_review(self):
        root, _, _, _ = self.self_check_posts()
        root['revision'] = 2
        self.returned('revise')
        ref = self.comments[-2]['id']
        self.advance()
        self.change_roles()
        with self.assertRaisesRegex(ValueError, ref):
            self.plan()
        self.assertEqual(len(self.writes), 3)

    def test_new_owner_without_prior_delegations_can_get_review(self):
        self.comments.append(dict(id=uid(), issue_id=self.card['id'], author_type='agent', author_id=self.owner,
                                  revision=1, content='自查说明中引用 `General/revise/示例`，没有派发'))
        self.change_roles()
        self.returned('pass')
        self.assertEqual(self.advance()['target'], 'done')

    def test_new_owner_cannot_restart_review_history(self):
        refs = self.two_revisions()
        self.change_roles()
        self.runs.reverse()  # 不能依赖列表的时间顺序。
        with self.assertRaisesRegex(ValueError, refs):
            gate['prepare'](self, (self.workspace, self.owner, self.runs[-1]['id']),
                            self.record, self.reviewer, 'request', '新候选')
        self.assertEqual(self.card['status'], 'in_review')
        self.assertEqual(len(self.writes), 6)

    def test_both_roles_changed_with_edited_or_missing_posts(self):
        refs = self.two_revisions()
        self.change_roles(reviewer=True)
        with self.assertRaisesRegex(ValueError, refs):
            self.plan()
        for row in self.comments[2:]:
            row.update(revision=2, content='改写两帖')
        with self.assertRaisesRegex(ValueError, refs):
            self.plan()
        with patch.object(self, 'comments', self.comments[:2]), self.assertRaisesRegex(ValueError, refs):
            self.plan()
        self.assertEqual(len(self.writes), 6)

    def check_return_after_reassignment(self, verdict):
        refs = self.two_revisions()
        self.change_roles()
        # 模拟旧版已送验。接回时须从完整历史独立判断，不能信任旧版生成的单轮回执。
        earlier_posts, earlier_runs = self.comments[2:], self.runs[1:]
        self.comments, self.runs = self.comments[:2], self.runs[:1]
        self.returned(verdict)
        self.comments[2:2] = earlier_posts
        self.runs.extend(earlier_runs)
        fresh = run_path(str(SKILL / 'scripts/general_review.py'))
        with self.assertRaisesRegex(ValueError, refs):
            fresh['verify_return'](self, self.identity(), self.record, self.reviewer)
        with self.assertRaisesRegex(ValueError, refs):
            self.advance()
        self.assertEqual(self.card['status'], 'in_review')
        self.assertEqual(len(self.writes), 8)

    def test_new_owner_cannot_consume_partial_revision_history(self):
        self.check_return_after_reassignment('revise')

    def test_new_owner_cannot_accept_with_partial_history(self):
        self.check_return_after_reassignment('pass')

    def test_unrecoverable_history_never_approves_another_candidate(self):
        self.returned('revise')
        request, reply = self.comments[-2:]
        self.advance()
        self.next_candidate()
        self.returned('pass')
        for row in (request, reply):
            row.update(revision=2, content='改写全文')
        with self.assertRaisesRegex(ValueError, request['id']):
            self.advance()
        self.assertEqual(self.card['status'], 'in_review')
        self.assertEqual(len(self.writes), 5)

    def test_native_history_links_must_match_the_direct_reply(self):
        self.returned('revise')
        request, reply = self.comments[-2:]
        self.advance()
        self.next_candidate()
        self.returned('revise')
        for row, change in ((self.runs[3]['attribution'], dict(delegated_from_task_id=uid())),
                            (self.runs[2]['attribution'], dict(delegated_from_task_id=uid())),
                            (self.runs[3], dict(trigger_comment_id=uid())),
                            (reply, dict(parent_id=None)), (reply, dict(source_task_id=uid()))):
            with self.subTest(change=change), patch.dict(row, change), self.assertRaisesRegex(ValueError, request['id']):
                self.advance()
        self.assertEqual(self.card['status'], 'in_review')
        self.assertEqual(len(self.writes), 5)

    def test_ordinary_comments_and_non_revision_verdicts_do_not_count(self):
        self.comments.append(dict(id=uid(), issue_id=self.card['id'], author_type='agent',
                                  author_id=self.owner, revision=2, content='同席自查说明'))
        self.returned('unverified')
        self.next_candidate()
        self.returned('revise')
        self.assertEqual(self.advance()['independent_returns'], 1)

    def test_replayed_or_changed_historical_reply_is_not_another_return(self):
        self.returned('revise')
        self.advance()
        request, old = self.comments[-2:]
        self.next_candidate()
        self.returned('revise')
        for item, change in ((request, dict(revision=2, content='抹去原委派')),
                             (old, dict(revision=2)), (old, dict(content=old['content'] + '改动')),
                             (self.runs[3], dict(wakeup_joined=True)),
                             (self.record['review'], dict(independent_evidence={}))):
            with self.subTest(change=change), patch.dict(item, change), self.assertRaises(ValueError):
                self.advance()
        self.comments.append(dict(old, id=uid()))
        with self.assertRaisesRegex(ValueError, '重复'):
            self.advance()
        self.assertEqual(len(self.writes), 5)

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
