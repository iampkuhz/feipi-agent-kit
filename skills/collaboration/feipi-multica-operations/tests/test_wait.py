from copy import deepcopy
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import wait


class Wait(unittest.TestCase):
    def setUp(self):
        self.stage, self.run = 'in_review', 'first'
        self.value, self.rules = {}, []
        self.args = SimpleNamespace(action='block', issue='issue', reason='缺权限', source='thread',
                                    verified=True, evidence='thread', at=None, reply='reply')
        self.enterContext(patch.object(wait, 'identity', side_effect=lambda: ('ws', 'owner', self.run)))
        self.enterContext(patch.object(wait, 'client', side_effect=self.call))

    def call(self, *args, **kwargs):
        if args[:2] == ('issue', 'get'):
            return dict(id='issue', workspace_id='ws', project_id='project', status=self.stage,
                        revision=2 if self.stage == 'blocked' else 1 if self.run == 'first' else 3,
                        assignee_type='agent', assignee_id='owner', blocked_count=0)
        if args[:2] == ('issue', 'runs'):
            return [dict(id=self.run, status='running', issue_id='issue', workspace_id='ws',
                         agent_id='owner', wakeup_id='wake')]
        if args[:3] == ('project', 'workflow', 'get'):
            return dict(workflow=dict(id='flow', workspace_id='ws', is_default=False, steps=[
                dict(status_key='in_review', handler=dict(type='agent', id='owner')),
                dict(status_key='blocked', handler=dict(type='none'))]))
        if args[:3] == ('issue', 'metadata', 'list'):
            return self.value.copy()
        if args[:3] == ('issue', 'metadata', 'set'):
            self.value[wait.KEY] = args[-1]
            return
        if args[:3] == ('issue', 'wakeup', 'list'):
            return deepcopy(self.rules)
        if args[:3] == ('issue', 'wakeup', 'create'):
            self.rules.append(dict(id='wake', instruction=args[-1], agent_id='owner', enabled=True))
            raise TimeoutError()
        if args[:3] == ('issue', 'comment', 'list'):
            return [dict(id='thread', issue_id='issue', author_type='agent', author_id='owner'),
                    dict(id='reply', issue_id='issue', author_type='member', parent_id='thread',
                         created_at=datetime.now(timezone.utc).isoformat())]
        if args[:2] == ('issue', 'status'):
            self.assertEqual(args[-1], '--no-start')
            self.stage = args[3]
            return
        raise AssertionError(args)

    def test_reply(self):
        self.assertEqual(wait.handle(self.args)['resume'], 'in_review')
        self.assertFalse(self.rules)
        self.args.action, self.run = 'resume', 'second'
        with patch.object(self.args, 'reply', 'other'), self.assertRaises(ValueError):
            wait.handle(self.args)
        self.assertEqual(wait.handle(self.args)['status'], 'in_review')
        with self.assertRaises(ValueError):
            wait.handle(self.args)

        self.run, self.stage = 'third', 'blocked'
        with self.assertRaises(ValueError):
            wait.handle(self.args)

    def test_timer(self):
        self.args.at = datetime.now(timezone.utc) + timedelta(days=1)
        self.assertEqual(wait.handle(self.args)['status'], 'blocked')
        self.assertEqual(len(self.rules), 1)
        self.args.action, self.run = 'resume', 'second'
        with self.assertRaises(ValueError):
            wait.handle(self.args)
        self.rules[0]['enabled'] = False
        self.assertEqual(wait.handle(self.args)['status'], 'in_review')
