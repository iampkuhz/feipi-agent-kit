"""只使用合成平台响应。"""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import consult
import model_runner


def uid():
    return str(uuid4())


class Consult(unittest.TestCase):
    def setUp(self):
        self.ws, self.owner, self.task, self.daemon = uid(), uid(), uid(), uid()
        self.runtimes, self.agents = [], []
        self.skill_id = uid()
        self.add_device(self.daemon)
        self.add_device(uid())
        self.me, self.peer = self.agents[:2]
        self.body = dict(question='两种方案如何取舍？', evidence='缺测量', decision='成本翻倍')
        self.env = dict(MULTICA_TASK_ID=self.task, MULTICA_WORKSPACE_ID=self.ws, MULTICA_AGENT_ID=self.me['id'])
        self.run = dict(id=self.task, workspace_id=self.ws, agent_id=self.me['id'], runtime_id=self.me['runtime_id'],
                        status='running', chat_session_id=uid(), kind='chat', attribution=dict(
                            source='direct_human', evidence=dict(kind='chat'), initiator=dict(id=self.owner)))

    def add_device(self, daemon):
        for provider, model in [('codex', 'gpt-test'), ('qoder', 'bailian/deepseek-test-tp')]:
            rt = dict(provider=provider, id=uid(), workspace_id=self.ws, owner_id=self.owner, daemon_id=daemon,
                      status='online', runtime_mode='local')
            self.runtimes.append(rt)
            self.agents.append(dict(id=uid(), runtime_id=rt['id'], runtime_bound=True, permission_mode='private',
                                    visibility='private', name='custom-' + uid(), workspace_id=self.ws,
                                    owner_id=self.owner, model=model, skills=[
                                        dict(id=self.skill_id, name=consult.SKILL, enabled=True)]))

    def resolve(self, caller):
        return consult.resolve(self.ws, caller['id'], self.agents, self.runtimes)

    def test_two_devices_and_custom_names(self):
        for first in (0, 2):
            for delta in (0, 1):
                self.assertEqual(self.resolve(self.agents[first + delta])[0], self.agents[first + 1 - delta])

    def test_rejects_bad_pair_and_ambiguity(self):
        for obj, changes in [(self.peer, [dict(model='auto'), dict(owner_id=uid()), dict(has_custom_env=True),
                                         dict(permission_mode='public_to'), dict(skills=[]), dict(enabled=False),
                                         dict(runtime_bound=False), dict(archived_at='date'), dict(workspace_id=uid())]),
                             (self.runtimes[1], [dict(status='offline'), dict(daemon_id=uid()), dict(owner_id=uid())])]:
            for change in changes:
                with self.subTest(change=change), patch.dict(obj, change), self.assertRaises(consult.Declined):
                    self.resolve(self.me)
        self.agents.append(dict(self.peer, id=uid()))
        with self.assertRaises(consult.Declined):
            self.resolve(self.me)

    def test_rejects_non_owner_non_chat_or_expired(self):
        for kw in (dict(id=uid()), dict(status='done'), dict(issue_id=uid()), dict(kind='issue'),
                   dict(attribution={}), dict(agent_id=uid()), dict(runtime_id=uid()),
                   dict(attribution=dict(self.run['attribution'], initiator=dict(id=uid()))),
                   dict(attribution=dict(self.run['attribution'], source='automation'))):
            with self.subTest(kw=kw), self.assertRaises(consult.Declined):
                consult.chat_only([dict(self.run, **kw)], self.task, self.me, self.ws)

    def test_no_lease_no_queries(self):
        with patch.dict(os.environ, self.env, clear=True), patch.object(consult, 'query') as query:
            del os.environ['MULTICA_TASK_ID']
            with self.assertRaises(KeyError):
                consult.main('pair')
            query.assert_not_called()

    def test_missing_permissions_rejected(self):
        with patch.object(consult, 'query', return_value=self.me):
            with self.assertRaises(consult.Declined):
                consult.details(self.me)

    def test_sparse_list_enriches_only_local_pair(self):
        rows = [{k: v for k, v in entry.items() if k not in ('skills', 'runtime_bound')} for entry in self.agents]
        with patch.object(consult, 'query', return_value=self.me['skills']) as query:
            result = consult.candidates(self.ws, self.me['id'], rows, self.runtimes)
        self.assertEqual([v['id'] for v in result], [self.me['id'], self.peer['id']])
        self.assertEqual(query.call_count, 2)

    def test_minimal_input(self):
        for text in ('', 'Z' * consult.MAX_BYTES, 'Bearer EXAMPLE', 'http://a:b@internal', 'api_key=EXAMPLE',
                     'test@example.org', str(Path('/') / 'home' / 'example' / 'private'), 'mention://agent/example',
                     '1' * 18):
            with self.assertRaises(consult.Declined):
                consult.brief(json.dumps(dict(self.body, question=text)).encode())
        with self.assertRaises(consult.Declined):
            consult.brief(json.dumps(dict(self.body, history='extra')).encode())

    def invoke(self, action='ask', report=None):
        def query(*args):
            if args[:2] == ('agent', 'list'):
                return self.agents
            if args[:2] == ('runtime', 'list'):
                return self.runtimes
            if args[:2] == ('agent', 'get'):
                row = next(a for a in self.agents if a['id'] == args[2])
                return dict(row, mcp_config={}, runtime_config={}, mcp_config_redacted=False, has_custom_env=False,
                            status='idle', disabled_runtime_skills=[], invocation_targets=[], instructions='same')
            self.assertEqual(args, ('agent', 'tasks', self.me['id'], '--limit', '50'))
            return [self.run]

        source = SimpleNamespace(buffer=BytesIO(json.dumps(self.body).encode()))
        with patch.dict(os.environ, self.env, clear=True), patch.object(sys, 'stdin', source), \
                patch.object(consult, 'query', query), patch.object(model_runner, 'last_observed_model',
                                                                    return_value=report), redirect_stdout(StringIO()) as out:
            consult.main(action)
        return json.loads(out.getvalue())

    @patch.object(model_runner, 'run_model', return_value='最小验证')
    def test_gate_limits_calls_and_checks_model(self, runner):
        self.assertNotIn('opinion', self.invoke('pair'))
        with patch.dict(self.run, kind='issue'), self.assertRaises(consult.Declined):
            self.invoke()
        runner.assert_not_called()
        with self.assertRaises(consult.Declined):
            self.invoke(report='other')
        result = self.invoke(report=self.peer['model'])
        self.assertEqual(result['opinion'], '最小验证')
        self.assertEqual(runner.call_count, 2)
        self.assertEqual(runner.call_args.args[:2], ('qoder', self.peer['model']))
        for key in (self.ws, self.owner, self.task, self.daemon):
            self.assertNotIn(key, runner.call_args.args[2])

    @patch.object(model_runner, 'run_model', return_value='最小验证')
    def test_lease_changes_before_delivery(self, runner):
        with patch.object(consult, 'job_id', side_effect=[self.task, self.task, uid()]), self.assertRaises(consult.Declined):
            self.invoke(report=self.peer['model'])
        runner.assert_called_once()
