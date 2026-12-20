"""发布验收的只读反例与 General 原帖兼容。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.bindings import declarations
from lib.cli import CommandError
from lib.config import agent_configs
from lib.maintenance_recovery import SKILL
from lib.maintenance_release import pinned, validate_flow
from lib.release_verify import agent_differences, verify_packages, verify_release, verify_wait
from lib.workflow import workflow_description
sys.path[:0] = [str(SKILL / 'scripts'), str(SKILL / 'tests')]
import general_wait
import test_wait
import wait


class Verification(unittest.TestCase):
    def test_shared_package_even_if_unbound(self):
        checks = SimpleNamespace(sources={'bound': 0, 'unbound': 1}, packages={'a': ''})
        rows = [dict(id='a', name='bound', updated_at='a'), dict(id='b', name='unbound', updated_at='b')]
        checks.package = lambda key, row: '内容变化' if key == 'unbound' else ''
        for sample in (rows, rows[:1], rows + rows):
            with self.assertRaises(CommandError):
                verify_packages(checks, sample)
        checks.packages['b'] = ''
        self.assertEqual(verify_packages(checks, rows)['unbound'], ('b', 'b'))

    def test_role_pins_and_runtime_limit(self):
        for key, role in agent_configs('codex').items():
            online = dict(role)
            online['description'] = (role.get('description', '') + '\n\n' +
                                     f'[workbench agent key: {key} version: {role["version"]}]').strip()
            if 'conversation_starters' in online:
                online['conversation_starters'] = [dict(i, prompt=i['prompt'].rstrip('\n'))
                                                   for i in role['conversation_starters']]
            self.assertEqual(agent_differences(online, key, role), [])
            for field in ['instructions', 'description', 'max_concurrent_tasks']:
                if field in online:
                    self.assertTrue(agent_differences(dict(online, **{field: None}), key, role))

    def test_final_scope_and_binding_readback(self):
        project = dict(id='p', workspace_id='ws', title='测试', workflow_id='f', lead_id='a',
                       lead_type='agent', visibility='private', resource_count=0)
        flow = dict(id='f', workspace_id='ws', project_ids=['p'], steps=[])
        detail = dict(project_id='p', workflow=flow, uses_default=False)
        responses = {('project', 'workflow', 'get', 'p'): detail, ('project', 'list'): [project],
                     ('workflow', 'list'): [flow], ('agent', 'list'): [], ('skill', 'list'): []}

        def read(*args):
            return deepcopy(responses[args])
        read.workspace = 'ws'
        checks = SimpleNamespace(client=read, roles={}, inventory=({}, {}, {}), sources={}, packages={})
        with patch('lib.release_verify.verify_squad'):
            args = (checks, {'p': project}, {}, {'f': flow}, [('一致',)], {})
            verify_release(*args)
            with patch.dict(detail, uses_default=True), self.assertRaises(CommandError):
                verify_release(*args)
            responses['project', 'list'] = [dict(project, lead_id='b')]
            with self.assertRaisesRegex(CommandError, '核对期间'):
                verify_release(*args)

    def test_no_partial_approval(self):
        for items, rows in [({}, []), ({'a': {}}, []), ({'a': {}}, [('仅展示',)]),
                            ({'a': {}}, [('待核对',)]), ({'a': {}, 'b': {}}, [('一致',)])]:
            with self.assertRaises(CommandError):
                verify_release(SimpleNamespace(client=None), items, {}, {}, rows, {})


class GeneralBridge(unittest.TestCase):
    def setUp(self):
        self.w = w = test_wait.Wait()
        self.addCleanup(w.doCleanups)
        w.setUp()
        self.spec = pinned(declarations()[1], 'a' * 64)
        self.steps = deepcopy(self.spec['steps'])
        for s in self.steps:
            s.setdefault('handler', dict(type='none'))
            s.setdefault('instructions', '')
        self.flow = dict(id='general', project_ids=['project'], name='General', workspace_id='ws',
                         is_default=False, description=workflow_description(dict(self.spec, version=1)),
                         steps=deepcopy(self.steps))
        self.flow['steps'][1]['instructions'] = self.steps[1]['instructions'].removesuffix(general_wait.ADDITION)
        self.project = dict(id='project', workspace_id='ws', workflow_id='general', lead_id='owner',
                            lead_type='agent', archived_at=None)
        self.parent = dict(w.reply, id='request', parent_id=None, content='原始请求')
        self.enterContext(patch.object(wait, 'client', side_effect=self.read))

    def read(self, *args, **kw):
        if args[:2] == ('project', 'get'):
            return deepcopy(self.project)
        if args[:2] == ('project', 'workflow'):
            return dict(workflow=deepcopy(self.flow))
        if args[:2] == ('issue', 'comment'):
            return deepcopy([self.parent, self.w.root, self.w.reply])
        result = self.w.call(*args, **kw)
        if args[:2] == ('issue', 'get'):
            result['metadata'] = self.w.value.copy()
        return result

    def transfer(self, nested):
        w = self.w
        w.root.update(source_task_id='first')
        if nested:
            w.trigger.update(kind='comment', trigger_comment_id='request')
            w.root.update(parent_id='request')
        w.start()
        w.prior_format()
        w.trigger.update(kind='comment', attempt=1, trigger_comment_id='reply', delivered_comment_ids=['reply'])
        card = self.read('issue', 'get', 'issue')
        key, = w.value
        marker = general_wait.marker(card, self.flow, key)
        self.flow.update(steps=self.steps, description=workflow_description(self.spec, [marker]))
        self.assertEqual(general_wait.marker(card, self.flow, key), marker)
        return marker

    def test_nested_reply_and_replay(self):
        marker = self.transfer(True)
        w = self.w
        other = '[g1:' + 'B' * 43 + ']'
        self.flow['description'] = workflow_description(self.spec, sorted([marker, other]))
        self.assertLessEqual(len(self.flow['description'].encode()), 256)
        validate_flow(self.flow, declarations()[1])
        with patch.dict(self.parent, content='已编辑'):
            w.reject()
        with patch.dict(w.trigger, delivered_comment_ids=['reply', 'another']):
            w.reject()
        with patch.dict(self.project, lead_id='new'):
            w.reject()
        with patch.dict(self.flow, description=self.flow['description'].replace(marker, '')):
            w.reject()
        with patch.dict(self.flow['steps'][1], instructions='更改指令'):
            w.reject()
        self.assertFalse(wait.handle(w.args)['read_only'])
        self.assertTrue(wait.handle(w.args)['read_only'])
        self.assertEqual(w.writes.count('in_review'), 1)

    def test_live_wait_marker_and_origin(self):
        marker = self.transfer(False)
        def read(*args):
            if args[:2] == ('issue', 'list'):
                return dict(issues=[self.read('issue', 'get', 'issue')], total=1, offset=0, has_more=False)
            if args[:2] == ('issue', 'runs'):
                return []
            return self.read(*args)
        read.workspace = 'ws'
        key, = self.w.value
        row = json.loads(self.w.value[key])
        card = self.read('issue', 'get', 'issue')
        with patch.dict('lib.release_verify.WAIT_HISTORY', pending=lambda *_: (key, row)):
            verify_wait(read, card, self.flow)
            for invalid in ['', '[g1:' + 'C' * 43 + ']']:
                with patch.dict(self.flow, description=self.flow['description'].replace(marker, invalid)):
                    with self.assertRaises(CommandError):
                        verify_wait(read, card, self.flow)
            with patch.dict(self.w.root, source_task_id='wrong'), self.assertRaises(CommandError):
                verify_wait(read, card, self.flow)

    def test_direct_reply_and_duplicate_marker(self):
        marker = self.transfer(False)
        for origin in ('wrong', None):
            with patch.dict(self.w.root, source_task_id=origin):
                self.w.reject()
        with patch.dict(self.flow, description=marker + '\n' + self.flow['description']):
            with self.assertRaises(CommandError):
                validate_flow(self.flow, declarations()[1])
            self.w.reject()
        with patch.dict(self.w.value, {next(iter(self.w.value)): json.dumps({})}):
            with self.assertRaises((ValueError, KeyError)):
                general_wait.marker(self.read('issue', 'get', 'issue'), self.flow, next(iter(self.w.value)))
        self.assertFalse(wait.handle(self.w.args)['read_only'])
        with patch.dict(self.w.root, source_task_id='wrong'):
            self.w.reject()
