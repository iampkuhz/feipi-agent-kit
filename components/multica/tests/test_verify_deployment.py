"""从原系统的合成 GET 应答到真实通知客户端。所有外部调用都封锁。"""
from copy import deepcopy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / 'notifications/verify-deployment.py'
SPEC = importlib.util.spec_from_file_location('verify_deployment', SCRIPT)
verify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify)
SHA = 'a1' * 20
REPO = 'sample/demo'
RUN = '/repos/sample/demo/actions/runs/47'
PENDING = RUN + '/pending_deployments'
ENTRY = 'https://github.com/sample/demo/actions/runs/47/attempts/2'


class Deployment(unittest.TestCase):
    def setUp(self):
        self.link = dict(workspace_id='ws', issue_id='card', project_id='project', member_id='owner',
                         github_user_id=73, description_revision=3, repository=REPO, repository_id=89,
                         run_id=47, run_attempt=2, candidate=SHA, environment='release', environment_id=17,
                         expires_at='2099-01-01T00:00:00Z', comment_id='summary', comment_revision=2,
                         author_id='coordinator')
        self.pin = dict(id='binding', revision=2, author_id='owner', author_type='member', issue_id='card',
                        pinned_by_type='member', pinned_by_id='owner', pinned_at='2026-10-01T01:00:00Z')
        self.summary = dict(id='summary', revision=2, author_id='coordinator', author_type='agent',
                            content='### 待你决策\n功能｜发布\n情况｜等待本人\n请你｜核对候选')
        self.card = dict(id='card', workspace_id='ws', project_id='project', revision=5,
                         description_revision=3, status='blocked', blocked_count=0, blocked_by=[],
                         last_activity_at='2026-10-01T02:00:00Z', pinned_comments=[self.pin],
                         description='候选 ' + SHA, title='合成部署', identifier='TEST-7')
        self.view = dict(workspace_id='ws', owner_id='owner', id='view', visibility='private',
                         query=dict(projectFilters=['project']))
        self.profile = dict(id='owner', github_login='Demo')
        self.resource = dict(workspace_id='ws', project_id='project', resource_type='github_repo',
                             resource_ref=dict(url='https://github.com/' + REPO))
        self.run = dict(id=47, run_attempt=2, status='waiting', conclusion=None, head_sha=SHA,
                        repository=dict(id=89, full_name=REPO), head_repository=dict(id=89, full_name=REPO))
        self.pending = dict(environment=dict(id=17, name='release'), current_user_can_approve=True,
                            reviewers=[dict(type='User', reviewer=dict(id=73, login='demo'))])
        self.responses = {'/user': dict(id=73, type='User', login='demo'), RUN: self.run, PENDING: [self.pending]}
        self.queries = []
        for name in ('subprocess.run', 'socket.socket.connect', 'urllib.request.build_opener'):
            guard = patch(name, side_effect=AssertionError('禁止真实外部调用'))
            guard.start()
            self.addCleanup(guard.stop)

    def read(self, *args):
        self.pin['content'] = 'kit-deployment-v1\n' + json.dumps(self.link)
        results = {
            ('user', 'profile', 'get'): self.profile,
            ('view', 'get', 'view'): self.view,
            ('issue', 'get', 'card'): self.card,
            ('project', 'resource', 'list', 'project'): [self.resource],
            ('project', 'list'): [dict(id='project', title='合成项目')],
            ('issue', 'comment', 'list', 'card', '--thread', 'binding', '--tail', '1'): [self.pin],
            ('issue', 'comment', 'list', 'card', '--thread', 'summary', '--tail', '1', '--compact'): [self.summary],
        }
        return deepcopy(results[args])

    def get(self, endpoint):
        self.queries.append(endpoint)
        return deepcopy(self.responses[endpoint])

    def preview(self):
        with tempfile.TemporaryDirectory() as directory:
            return verify.preview(self.read, self.get, 'ws', 'view', 'card', Path(directory))

    def test_named_pending_deployment_reaches_only_the_bound_action_once(self):
        self.assertEqual(self.preview(), dict(preview=True, entry=ENTRY, candidate=SHA, count=1))
        self.assertEqual(self.queries, ['/user', RUN, PENDING] * 2)

    def test_member_and_card_must_be_bound_before_any_external_lookup(self):
        for obj, change in (
                (self.view, dict(owner_id='other')), (self.view, dict(visibility='workspace')),
                (self.profile, dict(github_login=None)), (self.card, dict(pinned_comments=[], labels=['review'])),
                (self.pin, dict(author_type='agent')), (self.pin, dict(pinned_by_id='other')),
                (self.pin, dict(resolved_at='2026-11-01')), (self.link, dict(issue_id='other')),
                (self.link, dict(project_id='other')), (self.link, dict(expires_at='2020-01-01T00:00:00Z')),
                (self.card, dict(description_revision=4)), (self.card, dict(status='in_review')),
                (self.card, dict(status='done')), (self.card, dict(blocked_count=1)),
                (self.resource, dict(resource_ref={'url': 'https://github.com/sample/other'})),
                (self.card, dict(metadata={'git.release.authorization': {'issue_id': 'other'}}))):
            with self.subTest(change=change), patch.dict(obj, change), self.assertRaises(verify.Unverified):
                self.preview()
        self.assertEqual(self.queries, [])

    def test_live_checks_are_required_even_with_a_valid_member_binding(self):
        for obj, change in (
                (self.responses['/user'], dict(login='other')), (self.responses['/user'], dict(id=74)),
                (self.run, dict(run_attempt=3)), (self.run, dict(head_sha='b2' * 20)),
                (self.run, dict(status='in_progress')), (self.run, dict(status='completed', conclusion='success')),
                (self.run, dict(head_repository=dict(id=23, full_name='fork/demo'))),
                (self.responses, {PENDING: []}), (self.responses, {PENDING: [self.pending, self.pending]}),
                (self.pending, dict(current_user_can_approve=False)), (self.pending, dict(current_user_can_approve=1)),
                (self.pending, dict(environment=dict(id=18, name='release'))),
                (self.pending, dict(environment=dict(id=17, name='staging'))),
                (self.pending, dict(reviewers=[dict(type='Team', reviewer=dict(id=73))])),
                (self.pending, dict(reviewers=[dict(type='User', reviewer=dict(id=74))])),
                (self.summary, dict(revision=3)), (self.summary, dict(author_id='other')),
                (self.card, dict(description='候选已替换'))):
            with self.subTest(change=change), patch.dict(obj, change), self.assertRaises(verify.Unverified):
                self.preview()

    def test_withdrawal_during_preview_invalidates_the_earlier_response(self):
        original = self.get

        def withdraw(endpoint):
            data = original(endpoint)
            if endpoint == PENDING:
                self.responses[PENDING] = []
            return data

        self.get = withdraw
        with self.assertRaisesRegex(verify.Unverified, '撤回'):
            self.preview()

    def test_missing_isolated_identity_never_falls_back_to_personal_login(self):
        with patch.dict(verify.os.environ, {}, clear=True), self.assertRaises(verify.Unverified):
            verify.github('/user')

    def test_cli_uses_only_get_and_private_scratch_with_no_live_destination(self):
        import sys
        from uuid import UUID

        view, issue = str(UUID(int=1)), str(UUID(int=2))
        self.view['id'] = view
        self.card['id'] = self.pin['issue_id'] = self.link['issue_id'] = issue
        requested = []

        def platform(command, **kwargs):
            self.assertNotIn('FEIPI_GITHUB_PREVIEW_TOKEN', kwargs['env'])
            self.assertEqual(command[0], '/isolated/client')
            self.assertEqual(command[-2:], ['--output', 'json'])
            args = ['view' if word == view else 'card' if word == issue else word for word in command[1:-2]]
            return Mock(returncode=0, stdout=json.dumps(self.read(*args)))

        def connection(host, timeout):
            self.assertEqual(host, 'api.github.com')
            conn = Mock()

            def request(method, endpoint, headers):
                self.assertEqual(method, 'GET')
                self.assertIn('Authorization', headers)
                requested.append(endpoint)
                reply = io.BytesIO(json.dumps(self.responses[endpoint]).encode())
                reply.status = 200
                conn.getresponse.return_value = reply

            conn.request.side_effect = request
            return conn

        with tempfile.TemporaryDirectory() as root:
            env = dict(FEIPI_TMP_ROOT=root, MULTICA_WORKSPACE_ID='ws', MULTICA_AGENT_ID='agent',
                       MULTICA_CLI_PATH='/isolated/client', MULTICA_TASK_ID='test',
                       FEIPI_GITHUB_PREVIEW_TOKEN='fixture')
            with (patch.dict(verify.os.environ, env, clear=True),
                  patch.object(sys, 'argv', ['preview', '--view', view, '--issue', issue]),
                  patch.object(verify.subprocess, 'run', side_effect=platform),
                  patch.object(verify.http.client, 'HTTPSConnection', side_effect=connection),
                  patch('builtins.print') as output):
                self.assertEqual(verify.main(), 0)
                self.assertEqual(json.loads(output.call_args.args[0]),
                                 dict(preview=True, entry=ENTRY, candidate=SHA, count=1))
                self.assertNotIn('fixture', str(output.call_args))
            self.assertEqual(requested, ['/user', RUN, PENDING] * 2)
            self.assertEqual(list(Path(root).iterdir()), [])


if __name__ == '__main__':
    unittest.main()
