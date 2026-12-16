from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.cli import CommandError
from lib.routes import ROUTES, automation, route
from lib.config import CONFIG, agent_configs, load_json, workflow_config
from lib.workflow import resolve_statuses


class Routes(unittest.TestCase):
    def test_policy_coverage(self):
        self.assertEqual({p.name for p in (CONFIG / 'workflows').glob('*.json')},
                         {'general.json', 'engineering.json'})
        steps = workflow_config(agent_configs('codex'))['steps']
        self.assertEqual([s['handler']['id'] for s in steps if s.get('handler')],
                         ROUTES['engineering']['handlers'])
        self.assertEqual(steps[3]['next_status_key'], 'delivery')
        self.assertEqual(steps[4]['new_status']['name'], 'Delivery')
        self.assertEqual(steps[4]['next_status_key'], 'done')
        self.assertEqual(ROUTES['daily']['role'], ROUTES['news']['role'])
        self.assertNotEqual(ROUTES['operations']['role'], ROUTES['news']['role'])

    def test_legacy_status_preserves_key(self):
        status = dict(key='started_2', category='in_progress', name='待合入')
        def call(*args, **kwargs):
            if args[1] == 'list':
                return [status]
            self.assertEqual(args, ('issue-status', 'update', 'started_2', '--name', 'Delivery'))
            status['name'] = 'Delivery'
        steps = workflow_config(agent_configs('codex'))['steps']
        current = dict(steps=[dict(status_key='in_review', next_status_key='started_2'),
                              dict(status_key='started_2', next_status_key='done', handler=steps[4]['handler'])])
        with self.assertRaises(CommandError):
            resolve_statuses(call, deepcopy(steps))
        with patch.dict(status, key='unrelated'), self.assertRaises(CommandError):
            resolve_statuses(call, deepcopy(steps), current)
        resolve_statuses(call, steps, current)
        self.assertEqual(steps[3]['next_status_key'], steps[4]['status_key'])
        self.assertEqual(steps[4]['status_key'], 'started_2')

    def test_schedule_drift_never_resumes(self):
        task = dict(id='a', workspace_id='w', project_id='p', assignee_id='x',
                    assignee_type='agent', status='paused', execution_mode='create_issue')
        trigger = load_json(CONFIG / 'automations.json')['news']['trigger']
        def call(*args):
            if args == ('autopilot', 'list'):
                return dict(autopilots=[task], total=1)
            self.assertEqual(args, ('autopilot', 'get', 'a'))
            return dict(autopilot=task, triggers=[trigger])
        call.workspace = 'w'
        self.assertTrue(automation(call, 'p', 'x', 'news'))
        for item, field, value in [(task, 'status', 'active'), (task, 'assignee_id', 'y'),
                                    (trigger, 'timezone', 'UTC')]:
            with patch.dict(item, {field: value}), self.assertRaises(CommandError):
                automation(call, 'p', 'x', 'news')

    def test_enroll_and_repeat(self):
        state = dict(kind='daily', project='p', agent='a', name='agent', instructions=False, owner=None,
                     source=None, target='general', current=None, count=2)
        req = dict(project='p', candidate='sha', operator='me',
                   review=dict(reviewer='other', head='sha', passed=True, evidence='ok'),
                   ci=dict(head='sha', passed=True, evidence='ok'))
        writes = []
        def call(*args, **kwargs):
            if '--dry-run' in args:
                return dict(dry_run=True, plan=dict(affected_issues=0, required=[], total_issues=2,
                            unchanged=[dict(issue_count=2)]))
            writes.append(args)
            if args[1] == 'update':
                state['owner'] = 'a' if args[-1] else None
            else:
                state['current'] = None if args[-1] == 'default' else args[-1]
        with patch('lib.routes.snapshot', side_effect=lambda *a: deepcopy(state)), patch('lib.routes.verify_checkout'):
            plan = route(call, req, 'plan')
            self.assertEqual(plan['general_drift'], ['workflow', 'lead'])
            self.assertFalse(writes)
            req['expected'] = plan['expected']
            receipt = route(call, req, 'apply')
            self.assertEqual(len(writes), 2)
            self.assertEqual(route(call, req, 'plan')['general_drift'], [])
            with patch.dict(state, instructions=True):
                self.assertEqual(route(call, req, 'plan')['general_drift'], ['instructions'])
                with self.assertRaises(CommandError):
                    route(call, req, 'verify')
            self.assertEqual(route(call, req, 'verify'), state)
            with self.assertRaises(CommandError):
                route(call, req, 'apply')
            self.assertEqual(len(writes), 2)
            req.update(rollback=True, receipt=receipt, side_effects_checked=True)
            plan = route(call, req, 'plan')
            self.assertIsNone(plan['destination'])
            self.assertEqual(plan['general_drift'], [])
            req['expected'] = plan['expected']
            self.assertEqual(route(call, req, 'rollback')['after'], receipt['before'])
            self.assertEqual(route(call, req, 'plan')['general_drift'], ['workflow', 'lead'])
