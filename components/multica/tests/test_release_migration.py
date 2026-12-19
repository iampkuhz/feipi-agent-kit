"""通过原生命令边界核对全量升级顺序和失败后的原卡保护。"""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib import release_apply as app, release_display as display, release_restart as restart
from lib.cli import CommandError
from lib.config import CONFIG, load_json
from lib.release_migration import OLD, delivery_change, normalized, switch_engineering
from lib.release_plan import STATES, check_statuses
from lib.release_state import Window
from lib.release_verify import effective_flow
from lib.workflow import workflow_description, workflow_steps


class Migration(unittest.TestCase):
    def setUp(self):
        self.spec = load_json(CONFIG / 'workflows/engineering.json')
        ids = {s['handler']['id']: str(i) for i, s in enumerate(self.spec['steps']) if s.get('handler')}
        self.target = workflow_steps(self.spec, ids)
        self.ids = ids
        old_steps = json.loads(json.dumps(normalized(self.target)).replace('"delivery"', json.dumps(OLD)))
        self.flow = dict(id='f', workspace_id='w', is_default=False, project_ids=['p'],
                         description=workflow_description(dict(self.spec, version=3)),
                         name=self.spec['name'], steps=old_steps)
        self.rows = [dict(key=k, category=k, name=k) for k in STATES - {'delivery'}]
        self.rows.extend([dict(key=OLD, name='待合入', category='started'),
                          dict(key='custom', category='started', name='自定义')])

    def test_legacy_route_and_extra_keys(self):
        check_statuses(self.rows)
        self.assertEqual(delivery_change(self.flow, self.spec, self.ids, self.rows), self.target)
        self.rows.append(dict(key='delivery', name='Delivery', category='started'))
        check_statuses(self.rows)
        self.assertEqual(delivery_change(self.flow, self.spec, self.ids, self.rows), normalized(self.target))
        self.flow['steps'][1]['handler']['id'] = 'another'
        with self.assertRaisesRegex(CommandError, '席位'):
            delivery_change(self.flow, self.spec, self.ids, self.rows)

    def test_native_migration_checks_dry_run_and_reads_original_ids(self):
        card = dict(id='issue', project_id='p', status=OLD, revision=1, metadata={'note': 'old'})
        saved = deepcopy(self.flow)
        new = dict(saved, steps=normalized(self.target), description=workflow_description(self.spec))
        calls = []
        def read(*args, **kw):
            if args[:2] == ('workflow', 'update'):
                self.assertIn(OLD + '=delivery', args)
                self.assertEqual(json.loads(Path(args[args.index('--steps-file')+1]).read_text()), self.target)
                if '--dry-run' in args:
                    return dict(dry_run=True, plan=dict(affected_issues=count))
                calls.append(args)
                saved.update(new)
                return
            if args[:2] == ('workflow', 'list'):
                return [saved]
            if args[:2] == ('issue', 'get'):
                return dict(card, status='delivery', revision=2)
            self.assertEqual(args, ('workflow', 'get', 'f'))
            return deepcopy(saved)
        job = Mock(client=Mock(workspace='w', side_effect=read), flows={'f': self.flow},
                   before=Window({'issue': card}, {'issue': ({}, {})}, {}, ''))
        count = 2
        with self.assertRaisesRegex(CommandError, '数量'):
            switch_engineering(job, self.flow, self.spec, self.target)
        self.assertFalse(calls)
        count = 1
        switch_engineering(job, self.flow, self.spec, self.target)
        self.assertEqual(len(calls), 1)
        self.assertEqual(card['status'], 'delivery')
        job.check.assert_called_once_with(full=True)

    def test_manual_default_is_checked_without_binding(self):
        default = dict(id='d', is_default=True, steps=[dict(status_key='todo')])
        binding = dict(workflow=default, project_id='p', uses_default=True)
        self.assertEqual(effective_flow(dict(id='p', workflow_id=None), binding, {'d': default}), default)
        default['steps'][0]['handler'] = dict(type='agent', id='unknown')
        with self.assertRaises(CommandError):
            effective_flow(dict(id='p'), binding, {'d': default})

    def test_first_stage_reports_issues_once_outside_progress(self):
        stream = StringIO()
        stream.isatty = lambda: True
        with patch.dict(os.environ, {'TERM': 'xterm', 'NO_COLOR': '1'}), display.Progress(stream=stream) as p:
            with p.stage('盘点'):
                p.message('核对失败')
        self.assertIn('\r\033[K核对失败\n', stream.getvalue())
        with redirect_stdout(StringIO()) as out:
            display.findings(SimpleNamespace(facts={}, issues=[('甲','设备离线'),('乙','设备离线')]))
        self.assertEqual(out.getvalue().count('设备离线'), 1)
        self.assertIn('乙', out.getvalue())

    def test_restart_after_verification_only(self):
        for fail in (True, False):
            job = Mock(steps=[], errors=[], facts={'restarts': {'u': 'T-1'}}, changed=0)
            events = []
            def verify(*args):
                events.append('verify')
                if fail:
                    raise CommandError('验收失败')
            job.verify.side_effect = verify
            with patch.object(app, 'release_lock'), patch.object(app, 'Journal'), \
                    patch.object(app, 'inspect_plan', return_value=(job, 'sha', 'key')), \
                    patch.object(app, 'local_revision', return_value='sha'), patch.object(display, 'save_record'), \
                    patch.object(app, 'read_selection', return_value='y'), \
                    patch.object(app, 'restart_tasks', side_effect=lambda task: events.append('restart')):
                if fail:
                    with self.assertRaisesRegex(CommandError, '验收失败'):
                        app.rollout(*([None] * 6))
                    self.assertEqual(events, ['verify'])
                else:
                    self.assertEqual(app.rollout(*([None] * 6)), 0)
                    self.assertEqual(events, ['verify','restart'])

    def test_restart_lost_response_is_not_sent_twice(self):
        row = dict(id='u', workspace_id='w', project_id='p', revision=4, status='blocked',
                   metadata={restart.KEY:'old'}, blocked_count=0)
        card = deepcopy(row)
        runs, writes = [dict(id='prior')], []
        def read(*args, **kwargs):
            if args[0] == 'project':
                return dict(project_id='p', uses_default=False, workflow=self.flow)
            if args[1] == 'get':
                return deepcopy(card)
            if args[1] == 'runs':
                return [] if '--active' in args else deepcopy(runs)
            if args[1] == 'wakeup':
                return []
            writes.append(args)
            if args[1] == 'metadata':
                key = args[args.index('--key')+1]
                if args[2] == 'set':
                    card['metadata'][key] = args[-1]
                else:
                    del card['metadata'][key]
                card['revision'] += 1
                return
            self.assertEqual(args, ('issue','status','u','todo'))
            card['status'] = 'todo'
            runs.append(dict(id='next', workspace_id='w', issue_id='u', agent_id='1', status='queued'))
            raise CommandError('回执丢失')
        job = Mock(client=Mock(workspace='w', side_effect=read), projects={'p': dict(workflow_id='f')},
                   flows={'f': self.flow}, live_agents={'1': {}}, before=Mock(cards={'u':row}))
        proof = ('restart',restart.KEY,'T-1',['prior'])
        restart.restart_one(job,'u',proof)
        with self.assertRaises(CommandError):
            restart.restart_one(job,'u',proof)
        self.assertEqual([r[1] for r in writes], ['metadata','metadata','status'])
        self.assertEqual(list(card['metadata'].values()), ['old'])
