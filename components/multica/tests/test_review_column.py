"""共享工程流程新增人工列时的作用域与读回测试。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

RUNTIME = Path(__file__).resolve().parents[1] / 'runtime'
with patch.object(sys, 'path', [str(RUNTIME), *sys.path]):
    from lib.cli import CommandError
    from lib.workflow import apply_workflow, resolve_statuses


class ReviewColumnTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((RUNTIME / 'config/workflows/engineering.json').read_text())
        self.entry = next(s for s in self.config['steps']
                          if s.get('new_status', {}).get('key') == 'engineering_human_review')
        self.roles = {s['handler']['id']: str(i) for i, s in enumerate(self.config['steps']) if s.get('handler')}
        self.workspace = 'test-workspace'
        self.catalog = [dict(key='merge', name='待合入', category='started')]
        self.saved = dict(id='workflow', workspace_id=self.workspace, name=self.config['name'],
                          description='prior', steps=[])
        self.writes = 0
        self.client = Mock(side_effect=self.dispatch, workspace=self.workspace)

    def dispatch(self, resource, action, *args, **kwargs):
        if (resource, action) == ('issue-status', 'list'):
            return deepcopy(self.catalog)
        if (resource, action) == ('workflow', 'get'):
            return deepcopy(self.saved)
        self.assertEqual((resource, action), ('workflow', 'update'))
        self.writes += 1
        steps = json.loads(Path(args[args.index('--steps-file') + 1]).read_text())
        cols = [s for s in steps if 'new_status' in s]
        self.assertEqual(len(cols), 1)
        self.assertEqual(set(cols[0]), {'new_status'})
        status = cols[0].pop('new_status')
        self.assertNotIn('key', status)
        self.assertEqual(status['name'], '待人工审核')
        self.catalog.append(dict(status, key='started_17'))
        cols[0]['status_key'] = 'started_17'
        self.saved.update(steps=steps, description=args[args.index('--description')+1])

    def test_upgrade_then_idempotent_reapply(self):
        for _ in range(2):
            apply_workflow(self.client, self.roles, deepcopy(self.config), deepcopy(self.saved))
        self.assertEqual(self.writes, 1)
        self.assertEqual(len(self.catalog), 2)
        self.assertFalse(any(s.get('next_status_key') == 'started_17' for s in self.saved['steps']))
        self.assertEqual([s for s in self.saved['steps'] if s['status_key'] == 'started_17'],
                         [{'status_key': 'started_17'}])

    def test_missing_readback_never_recreates(self):
        with self.assertRaises(CommandError):
            resolve_statuses(self.client, [deepcopy(self.entry)], readback=True)
        self.assertEqual(self.writes, 0)

    def test_conflicting_name_or_key_stops_before_write(self):
        for conflict in [dict(name='待人工审核', key='other', category='done'),
                         dict(name='other', key='engineering_human_review', category='started')]:
            with self.subTest(conflict=conflict):
                self.catalog[1:] = [conflict]
                with self.assertRaises(CommandError):
                    apply_workflow(self.client, self.roles, deepcopy(self.config), self.saved)
                self.assertEqual(self.writes, 0)
