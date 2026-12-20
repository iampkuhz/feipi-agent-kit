"""隔离的工程版本回放，用真实声明验证路由和两席的收尾。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import release
import delivery
sys.path.pop(0)

WS, PID, P, S, A, B, RUN = [str(UUID(int=i)) for i in range(1, 8)]
TAG = 'v3.1.0'


def card(uid, parent=None, status='backlog', **metadata):
    return dict(id=uid, identifier='TEST-' + uid[-1], workspace_id=WS, project_id=PID,
                parent_issue_id=parent, status=status, title='测试', revision=2, description_revision=1,
                description='原始目标', assignee_id=None, stage=None, metadata=metadata, blocked_by=[],
                blocked_count=0)


class Release(unittest.TestCase):
    def setUp(self):
        path = ROOT.parents[2] / 'components/multica/runtime/config/workflows/engineering.json'
        steps = json.loads(path.read_text())['steps']
        for s in steps:
            if 'new_status' in s:
                s['status_key'] = s.pop('new_status')['key']
            s.setdefault('handler', {'type': 'none'})
        self.flow = dict(id='engineering', is_default=False, project_ids=[PID], workspace_id=WS,
                         description='[workbench workflow key: kit-engineering]', steps=steps)
        self.project = dict(id=PID, workspace_id=WS, workflow_id='engineering', archived_at=None,
                            title='研发 · 演示', status='in_progress')
        self.verifier, self.coord = [steps[i]['handler']['id'] for i in (3, 4)]
        self.cards = {P: card(P, kit_release=TAG), S: card(S, P, 'done', kit_release_ship=TAG),
                      A: card(A, P, 'done'), B: card(B, P, 'blocked', kit_release_optional=TAG)}
        self.cards[S].update(assignee_id=self.coord, blocked_by=[dict(id=A, status='done')])
        self.runs = {S: [dict(id=RUN, agent_id=self.coord, workspace_id=WS, status='running', issue_id=S)]}
        self.writes = []
        self.scope = self.read, WS, PID, TAG
        self.identity = patch.object(release.project, 'task_identity', return_value=(WS, self.coord, RUN))
        self.identity.start()
        self.addCleanup(self.identity.stop)
        self.posts = []
        self.links, self.properties = [], []
        digest = release.snapshot(*self.scope)[0]['scope']
        for i, agent in enumerate((self.verifier, self.coord)):
            proof = dict(result=['accepted', 'released'][i], version=TAG, scope=digest, candidate='a'*40,
                         evidence=f'https://evidence.example/{i}', review='post-0')
            self.posts.append(dict(author_id=agent, author_type='agent', issue_id=S, revision=1,
                                   source_task_id=f'run-{i}', id=f'post-{i}', created_at=str(i),
                                   content='/note\n\nKit release v1 '+json.dumps(proof)))

    def read(self, *args, **kwargs):
        return deepcopy(self.request(*args, **kwargs))

    def request(self, *args, **kwargs):
        def value(k):
            return args[args.index(k)+1]
        if args[:2] == ('project', 'get'):
            return self.project
        if args[:3] == ('project', 'workflow', 'get'):
            return dict(workflow=self.flow, project_id=PID, uses_default=False)
        if args[:2] == ('issue', 'list'):
            self.assertIn('--include-closed', args)
            self.assertNotIn('description_revision', value('--fields'))
            i = int(value('--offset'))
            return dict(issues=list(self.cards.values())[i:i+2], offset=i, total=len(self.cards),
                        has_more=i+2 < len(self.cards))
        if args[:2] == ('issue', 'runs'):
            return self.runs.get(args[2], [])
        if args[:3] == ('issue', 'wakeup', 'list'):
            return []
        if args[:3] == ('issue', 'comment', 'list'):
            return self.posts
        if args[:2] == ('issue', 'get'):
            return self.cards[args[2]]
        if args[:2] == ('issue', 'pull-requests'):
            return {'auto_complete': {'issue_disabled': True}, 'pull_requests': self.links}
        if args[:3] == ('issue', 'property', 'list'):
            return self.properties
        if args[:2] == ('issue', 'create'):
            self.assertEqual(value('--status'), 'backlog')
            self.assertEqual(value('--pr-auto-complete'), 'off')
            uid = P if '--parent' not in args else S
            self.assertNotIn(uid, self.cards)
            self.writes.append(args)
            self.cards[uid] = dict(card(uid, value('--parent') if uid == S else None),
                                   title=value('--title'), description=value('--description'))
            return self.cards[uid]
        if args[:3] == ('issue', 'metadata', 'set'):
            self.writes.append(args)
            self.cards[args[3]]['metadata'][value('--key')] = value('--value')
            return {}
        if args[:2] in (('issue', 'update'), ('issue', 'status')):
            self.assertIn('--no-start', args)
            self.writes.append(args)
            item = self.cards[args[2]]
            if args[1] == 'status':
                item['status'] = args[3]
            elif '--parent' in args:
                item['parent_issue_id'] = value('--parent')
            else:
                self.assertEqual(value('--description-base-revision'), str(item['description_revision']))
                item.update(description=value('--description'), status=value('--status'))
            item['revision'] += 1
            return item
        self.fail(args)

    def test_provision_and_replay(self):
        self.cards.clear()
        self.runs.clear()
        for _ in range(2):
            plan = release.provision(*self.scope, TAG+' 版本目标', TAG+' 交付验收')
            self.assertEqual((plan['parent'], plan['ship']), (P, S))
        self.assertEqual(len(self.writes), 4)
        self.assertEqual(set(self.cards), {P, S})

    def test_unmarked_legacy(self):
        self.cards = {P: dict(card(P), title=TAG+'｜研发与交付汇总')}
        with self.assertRaises(ValueError):
            release.provision(*self.scope, TAG, TAG)
        self.assertFalse(self.writes)

    def test_attach_and_replay(self):
        self.runs.clear()
        self.cards[S].update(status='backlog', assignee_id=None)
        self.cards[A] = card(A)
        for _ in range(2):
            release.attach(*self.scope, A, P)
        self.assertEqual(self.cards[A]['parent_issue_id'], P)
        self.assertEqual(len(self.writes), 1)
        self.cards[A].update(parent_issue_id=B)
        with self.assertRaises(ValueError):
            release.attach(*self.scope, A, P)

    def test_plan_requires_an_active_release(self):
        self.cards = {A: card(A)}
        with self.assertRaisesRegex(ValueError, '当前版本未确定'):
            release.snapshot(self.read, WS, PID)
        self.assertFalse(self.writes)

    def test_no_guess(self):
        self.assertEqual(release.snapshot(self.read, WS, PID)[0]['parent'], P)
        self.cards[A] = card(A, kit_release='v3.2.0')
        with self.assertRaises(ValueError):
            release.snapshot(self.read, WS, PID)
        self.cards[A]['metadata']['kit_release'] = TAG
        with self.assertRaises(ValueError):
            release.snapshot(*self.scope)

    def test_engineering_only(self):
        for delta in [dict(description='[workbench workflow key: kit-general]'), dict(is_default=True),
                      dict(project_ids=[]), dict(workspace_id='other'), dict(id='different')]:
            with patch.dict(self.flow, delta):
                with self.assertRaises(ValueError):
                    release.finish(*self.scope, S)
                with self.assertRaises(ValueError):
                    release.provision(*self.scope, TAG, TAG)
                with self.assertRaises(ValueError):
                    release.attach(*self.scope, A, P)
        self.flow['steps'][1]['handler'] = {'type':'project_lead'}
        with self.assertRaises(ValueError):
            release.snapshot(*self.scope)
        self.assertFalse(self.writes)

    def test_close_and_replay(self):
        self.assertTrue(release.finish(*self.scope, S)['changed'])
        self.assertFalse(release.finish(*self.scope, S)['changed'])
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(self.cards[P]['status'], 'done')
        self.assertTrue(self.cards[P]['description'].startswith('原始目标\n\n'))
        self.assertEqual(self.cards[B]['status'], 'blocked')
        self.assertIn('mention://issue/'+S, self.cards[P]['description'])

    def test_reject_changes(self):
        for uid, change in [(A, dict(status='cancelled')), (A, dict(revision=4)),
                            (A, dict(project_id='foreign')), (S, dict(status='delivery')),
                            (S, dict(blocked_by=[])), (P, dict(assignee_id='other')),
                            (S, dict(description_revision=2)), (P, dict(status='cancelled'))]:
            with patch.dict(self.cards[uid], change), self.assertRaises(ValueError):
                release.finish(*self.scope, S)
        for update in [dict(author_id=self.coord), dict(revision=2), dict(issue_id=P),
                       dict(content=self.posts[0]['content'].replace('a'*40, 'b'*40)),
                       dict(content=self.posts[0]['content'].replace('accepted', 'failed'))]:
            with patch.dict(self.posts[0], update), self.assertRaises(ValueError):
                release.finish(*self.scope, S)
        with patch.dict(self.runs, {S: []}), self.assertRaises(ValueError):
            release.finish(*self.scope, S)
        self.assertFalse(self.writes)

    def test_concurrent_edit_and_incomplete_release(self):
        self.cards[P]['description'] += '新增必需范围'
        with self.assertRaises(ValueError):
            release.finish(*self.scope, S)
        self.cards[P]['description'] = '原始目标'
        with self.assertRaises(ValueError):
            release.finish(*self.scope, S, head='b'*40)
        self.cards[S]['status'] = 'blocked'
        with self.assertRaises(ValueError):
            release.finish(*self.scope, S, preflight=True)
        self.assertFalse(self.writes)

    def test_only_current_analyst_can_attach_active_requirement(self):
        self.cards[S]['status'] = 'backlog'
        self.cards[A] = card(A, status='todo')
        self.cards[A]['assignee_id'] = 'feitato-analyst'
        self.runs = {A: [dict(id=RUN, workspace_id=WS, issue_id=A, agent_id='feitato-analyst',
                              status='running')]}
        with self.assertRaises(ValueError):
            release.attach(*self.scope, A, P)
        self.assertFalse(self.writes)
        with patch.object(release.project, 'task_identity', return_value=(WS, 'feitato-analyst', RUN)):
            release.attach(*self.scope, A, P)
        self.assertEqual(len(self.writes), 1)

    def declare_head(self, index, head):
        post = self.posts[index]
        prefix, raw = post['content'].split('Kit release v1 ')
        post['content'] = prefix + 'Kit release v1 ' + json.dumps(dict(json.loads(raw), head=head))

    def test_resume_cannot_skip_merge_checks(self):
        for preflight in (True, False):
            self.cards[S]['status'] = 'delivery' if preflight else 'done'
            with patch.object(self, 'posts', deepcopy(self.posts)):
                for index, value in ((0, 'a'), (1, 'b'), (1, 'a')):
                    self.declare_head(index, value*40)
                    with self.assertRaises(ValueError):
                        release.finish(*self.scope, S, preflight=preflight)
            for field, row in [('links', {'number': 1}), ('properties', {'name': '工程独立验收回执', 'value': '{}'})]:
                with patch.object(self, field, [row]), self.assertRaises(ValueError):
                    release.finish(*self.scope, S, preflight=preflight)
        self.assertFalse(self.writes)

    def test_delivery_path(self):
        self.declare_head(0, 'a'*40)
        self.declare_head(1, 'a'*40)
        self.cards[S]['status'] = 'delivery'
        fields = dict(repository='o/r', base='main', review=json.dumps(dict(repo='o/r', base='main',
                                                                          head='a'*40, pr=1)))
        with patch.object(delivery, 'client', self.read), patch.object(delivery, 'delivery_context',
             return_value=(self.cards[S], fields, 'delivery')), patch.object(delivery, 'context_fields',
             return_value=fields), patch.object(delivery, 'merge_evidence', return_value={}):
            with patch.dict(self.posts[0], dict(revision=2)), self.assertRaises(ValueError):
                delivery.close(type('Args', (), dict(issue=S)))
            self.assertFalse(self.writes)
            delivery.close(type('Args', (), dict(issue=S)))
        self.assertEqual([w[2] for w in self.writes], [S, P])
