from copy import deepcopy
from pathlib import Path
import json
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.cli import CommandError
from lib.maintenance_delivery import AdminJournal
from lib.maintenance_recovery import fingerprint
from lib.routes import ROUTES, automation, route
from lib.config import CONFIG, agent_configs, load_json, workflow_config
from lib.workflow import check_projects, plan_statuses, resolve_statuses, resolve_workflow


def existing_flow(steps, key):
    old = deepcopy(steps)
    old[4].pop('new_status')
    old[3]['next_status_key'] = old[4]['status_key'] = key
    return dict(id='engineering', steps=old, project_ids=[])


class StatusClient:
    def __init__(self, catalog, flows):
        self.catalog = catalog
        self.flows = flows
        self.writes = []

    def __call__(self, *args, **kwargs):
        if args[:2] == ('issue-status', 'list'):
            return deepcopy(self.catalog)
        if args == ('workflow', 'list'):
            return self.flows
        self.writes.append(args)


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

    def test_canonical_status_preserves_both_edges_without_writes(self):
        steps = workflow_config(agent_configs('codex'))['steps']
        current = existing_flow(steps, 'delivery')
        catalog = [dict(key='delivery', category='started', name='Delivery')]
        client = StatusClient(catalog, [current])
        resolve_statuses(client, steps, current)
        self.assertEqual(steps, current['steps'])
        self.assertEqual(client.writes, [])

    def test_catalog_conflicts_stop_before_writes(self):
        steps = workflow_config(agent_configs('codex'))['steps']
        key = 'delivery'
        row = dict(key=key, category='in_progress', name='Delivery')
        current = existing_flow(steps, key)
        for catalog in ([], [dict(row, key='unknown')], [dict(row, key='obsolete')],
                        [dict(row, category='done')], [dict(row, archived_at='old')],
                        [row, row], [row, dict(row, key='other', name=key)],
                        [row, dict(row, key='delivery', name='Delivery')],
                        [row, dict(row, key='other', name='delivery')],
                        [dict(row, key='delivery', name='其他')], [dict(row, is_system=True)]):
            with self.subTest(catalog=catalog):
                client = StatusClient(catalog, [current])
                with self.assertRaises(CommandError):
                    resolve_statuses(client, deepcopy(steps), current)
                self.assertEqual(client.writes, [])

    def test_project_membership_checks_list_and_detail_in_any_order(self):
        before = dict(id='engineering', project_ids=['a', 'b'])
        reordered = dict(before, project_ids=['b', 'a'])
        check_projects(before, [reordered], reordered)
        empty = dict(before, project_ids=[])
        check_projects(empty, [empty], empty)
        for projects in (None, [], ['a'], ['a', 'c'], ['a', 'b', 'c'], ['a', 'a'], ['a', None], 'ab'):
            changed = dict(before, project_ids=projects)
            for rows, saved in (([changed], before), ([before], changed)):
                with self.subTest(projects=projects), self.assertRaisesRegex(CommandError, '项目关联'):
                    check_projects(before, rows, saved)
        missing = dict(id='engineering')
        for first, rows, saved in ((missing, [empty], empty), (empty, [], empty),
                                   (empty, [empty], missing), (empty, [empty], None)):
            with self.assertRaisesRegex(CommandError, '项目关联'):
                check_projects(first, rows, saved)

    def test_intermediate_list_drift_even_while_resolving_general(self):
        before = dict(id='engineering', name='工程审查与交付', project_ids=['a', 'b'])
        for key in ('kit-engineering', 'kit-general'):
            def client(*args):
                self.assertEqual(args, ('workflow', 'list'))
                return [dict(before, project_ids=['a', 'b', 'c'])]
            with self.subTest(key=key), self.assertRaisesRegex(CommandError, '项目关联'):
                resolve_workflow(client, dict(key=key, name=key), project_baseline=before)

    def test_existing_delivery_never_replaces_an_unrelated_column(self):
        steps = workflow_config(agent_configs('codex'))['steps']
        current = existing_flow(steps, 'different')
        other = dict(key='different', name='其他', category='started')
        for key in ('foreign', 'delivery', None):
            catalog = [other]
            if key:
                catalog.append(dict(key=key, name='Delivery', category='started'))
            client = StatusClient(catalog, [current])
            with self.subTest(key=key), self.assertRaises(CommandError):
                resolve_statuses(client, deepcopy(steps), current)
            self.assertEqual(client.writes, [])

    def test_unverified_route_stops_before_writes(self):
        steps = workflow_config(agent_configs('codex'))['steps']
        for key in ('foreign', 'delivery'):
            current = existing_flow(steps, key)
            client = StatusClient([dict(key=key, category='started', name='Delivery')], [current])
            if key != 'delivery':
                with self.assertRaises(CommandError):
                    resolve_statuses(client, deepcopy(steps))
            for index, field, value in ((1, 'handler', current['steps'][2]['handler']),
                                        (2, 'handler', current['steps'][1]['handler']),
                                        (2, 'next_status_key', 'done'), (2, 'back_status_key', 'backlog'),
                                        (3, 'next_status_key', 'done'), (4, 'next_status_key', 'todo'),
                                        (3, 'back_status_key', 'todo'), (4, 'back_status_key', 'todo'),
                                        (4, 'route_by_instructions', True), (3, 'handler', None),
                                        (4, 'handler', dict(type='agent', id='other')),
                                        (2, 'status_key', key), (6, 'status_key', 'other'),
                                        (1, 'next_status_key', key)):
                with self.subTest(key=key, field=field, index=index), \
                        patch.dict(current['steps'][index], {field: value}), self.assertRaises(CommandError):
                    resolve_statuses(client, deepcopy(steps), current)
            self.assertEqual(client.writes, [])

    def test_status_plan_detects_drift(self):
        steps = workflow_config(agent_configs('codex'))['steps']
        key = 'delivery'
        current = existing_flow(steps, key)
        row = dict(id='old', key=key, category='in_progress', name='Delivery')
        client = StatusClient([row], [current])
        plan = plan_statuses(client, steps, current)
        client.catalog = [dict(row, id='different')]
        with self.assertRaisesRegex(CommandError, '确认后发生变化'):
            resolve_statuses(client, deepcopy(steps), current, plan)
        self.assertEqual(client.writes, [])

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
        with patch.dict(task, status='active'):
            self.assertTrue(automation(call, 'p', 'x', 'news'))
        for item, field, value in [(task, 'status', 'archived'), (task, 'assignee_id', 'y'),
                                    (trigger, 'timezone', 'UTC')]:
            with patch.dict(item, {field: value}), self.assertRaises(CommandError):
                automation(call, 'p', 'x', 'news')

    def test_legacy_confirmation_only_reads_the_original_result(self):
        before = dict(kind='daily', project='p', agent='a', owner=None, instructions=False,
                      source=None, target='general', current=None)
        after = dict(before, owner='a', current='general')
        result = dict(before=before, after=after)
        expected = fingerprint([before, 'general', False])
        req = dict(project='p', candidate='sha', operator='me', expected=expected,
                   review=dict(reviewer='other', head='sha', passed=True, evidence='ok'),
                   ci=dict(head='sha', passed=True, evidence='ok'))
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, expected TEXT, result TEXT)')
        db.execute('CREATE TABLE admin_intents (binding TEXT PRIMARY KEY, operation TEXT, checkpoint TEXT)')
        checkpoint = json.dumps(dict(before=before, wanted=fingerprint(after)))
        db.execute("INSERT INTO admin_intents VALUES('old','old',?)", (checkpoint,))
        db.execute("INSERT INTO jobs VALUES('old',?,?)", (expected, fingerprint(result)))
        db.commit()
        writes = db.total_changes
        with patch('lib.routes.snapshot', return_value=after), patch('lib.routes.verify_checkout'):
            journal = AdminJournal(db, 'old', expected)
            self.assertEqual(route(self.fail, req, 'apply', journal=journal), result)
            with patch.dict(after, owner=None), self.assertRaisesRegex(CommandError, '旧版'):
                route(self.fail, req, 'apply', journal=journal)
        self.assertEqual(db.total_changes, writes)

    def test_enroll_and_repeat(self):
        state = dict(kind='daily', project='p', agent='a', name='agent', instructions=False, owner=None,
                     source=None, target='general', current=None, count=2)
        req = dict(project='p', candidate='sha', operator='me',
                   review=dict(reviewer='other', head='sha', passed=True, evidence='ok'),
                   ci=dict(head='sha', passed=True, evidence='ok'))
        writes = []
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, expected TEXT, result TEXT)')

        def execute(mode):
            journal = AdminJournal(db, fingerprint([mode, req]), req['expected'])
            return route(call, req, mode, journal=journal)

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
            req['expected'] = route(call, req, 'plan')['expected']
            with self.assertRaisesRegex(CommandError, '原账本'):
                route(call, req, 'apply')
            self.assertFalse(writes)
            receipt = execute('apply')
            self.assertEqual(len(writes), 2)
            self.assertEqual(route(call, req, 'verify'), state)
            self.assertEqual(execute('apply'), receipt)
            with patch.dict(req['review'], evidence='different'), self.assertRaises(CommandError):
                execute('apply')
            self.assertEqual(len(writes), 2)
            req.update(rollback=True, receipt=receipt, side_effects_checked=True)
            req['expected'] = route(call, req, 'plan')['expected']
            with self.assertRaisesRegex(CommandError, '原账本'):
                route(call, req, 'rollback')
            self.assertEqual(execute('rollback')['after'], receipt['before'])
