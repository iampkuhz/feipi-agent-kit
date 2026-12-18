"""用合成数据验证重评、单次接回与发布边界。"""
from copy import deepcopy
from itertools import product
from pathlib import Path
import json
import sqlite3
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.agents import prepare_agents
from lib.cli import CommandError
from lib.config import CONFIG, agent_configs, load_json
from lib.maintenance_recovery import RECOVERY, SKILL, reassessment
from lib.routes import review_plan
from lib.workflow import check_release_window

sys.path.insert(0, str(SKILL / 'scripts'))
engine = reassessment()
START = '2026-01-01T00:00:00Z'
DAY = 86400
NOW = engine['epoch'](START) + DAY


class Sample:
    workspace = 'w'

    def __init__(self):
        self.project = dict(id='p', workspace_id='w', status='in_progress', workflow_id='f',
                            lead_type='agent', lead_id='lead')
        self.flow = dict(id='f', workspace_id='w', project_ids=['p'], is_default=False,
                         description='[workbench workflow key: kit-general]',
                         steps=load_json(CONFIG / 'workflows/general.json')['steps'])
        self.card = dict(workspace_id='w', project_id='p', id='i', title='sample', status='in_review',
                         revision=7, description_revision=2, blocked_count=0, assignee_id='lead',
                         assignee_type='agent', properties={}, labels=[], metadata={})
        self.history = [dict(action='created', id='entry', created_at=START)]
        self.runs, self.wakes, self.comments = [], [], []
        self.count = 1
        self.agent = dict(id='lead', status='idle', runtime_bound=True, workspace_id='w',
                          skills=[dict(name='feipi-multica-operations', enabled=True)])
        self.calls = []

    def __call__(self, *a):
        self.calls.append(a)
        if a[:2] == ('issue', 'list'):
            return dict(total=self.count, issues=[self.card], offset=0, has_more=False)
        return {('project', 'list'): [self.project], ('workflow', 'list'): [self.flow],
                ('issue', 'get'): self.card, ('issue', 'comment'): self.comments,
                ('issue', 'timeline'): self.history, ('issue', 'runs'): self.runs,
                ('issue', 'wakeup'): self.wakes, ('agent', 'get'): self.agent}[a[:2]]


class Reassessment(unittest.TestCase):
    def setUp(self):
        self.api = Sample()
        self.scope = dict(workspace='w', excluded=['except'], only=None, manager='manager',
                          policy=RECOVERY['reassessment'])
        self.db = engine['initialize'](sqlite3.connect(':memory:'))
        self.addCleanup(self.db.close)

    def scan(self, now=NOW, event=None):
        batch = engine['scan'](self.api, self.scope, self.db, now, 'event' if event else 'schedule',
                               event, task='self')
        self.assertEqual(batch['conflicts'], [])
        self.assertFalse(batch['dispatch'])
        return batch

    def save(self, batch, result='hold', sources=True, pending=False):
        obs, = batch['candidates']
        decision = dict(action='authorize', scope='proposal', version=obs['snapshot'])
        origin = dict(kind='user', ref='member', revision=1, quote='a', **decision)
        evidence = dict(ref='member', author_id='user', author_type='member', revision=1, mode='quote',
                        sha256='ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb',
                        decisions=[decision])
        review = dict(batch=batch['batch'], issue='i', result=result, evidence='e', difference='d',
                      decision=dict(issue='i', decider='user', origins=[origin], **decision),
                      exclusive_evidence='single', pending_effects=pending)
        return engine['record'](self.api, self.scope, self.db, batch['observed'], batch, review,
                                [evidence] if sources else [])

    def test_separate_clocks_and_change(self):
        self.assertFalse(self.scan(NOW - 1)['candidates'])
        self.save(self.scan())
        self.api.comments.append(dict(id='c', author_type='agent', revision=1, created_at=START, reply_count=0))
        self.api.card['revision'] += 1
        self.assertFalse(self.scan(NOW + 1, 'i')['candidates'])
        repeat = self.scan(NOW + DAY)
        self.assertEqual(repeat['candidates'][0]['reason'], 'periodic')
        self.save(repeat)
        self.api.comments[0]['author_type'] = 'member'
        self.assertEqual(self.scan(NOW + DAY, 'i')['candidates'][0]['reason'], 'changed')

    def test_blocked_and_description_progress(self):
        self.api.card['status'] = 'blocked'
        self.assertFalse(self.scan()['candidates'])
        self.assertTrue(self.scan(NOW + DAY)['candidates'])
        self.api.history.append(dict(action='description_updated', created_at='2026-01-02T00:00:00Z'))
        self.assertFalse(self.scan(NOW + DAY)['candidates'])
        self.assertEqual(self.scan(NOW, 'i')['candidates'][0]['reason'], 'new_evidence')

    def test_exhaustion_is_diagnostic(self):
        self.api.runs = [dict(id='r', issue_id='i', workspace_id='w', created_at=START, status='failed',
                              agent_id='lead', started_at=START, completed_at=START, attempt=2, max_attempts=2)]
        batch = self.scan(NOW - 1)
        self.assertEqual(batch['candidates'][0]['reason'], 'retry_exhausted')
        with self.assertRaises(ValueError):
            self.save(batch, 'reserved')

    def crossed_stage(self, engineering=False):
        if engineering:
            steps = load_json(CONFIG / 'workflows/engineering.json')['steps']
            for step in steps:
                if 'new_status' in step:
                    step['status_key'] = step.pop('new_status')['key']
                if step.get('status_key') == 'in_progress':
                    step['handler']['id'] = 'lead'
            self.api.flow.update(steps=steps, description='[workbench workflow key: kit-engineering]')
        self.api.card['status'] = 'in_progress'
        move = dict(id='move', action='status_changed', actor_type='agent', actor_id='lead',
                    created_at='2026-01-01T00:01:30.500Z', details={'from': 'in_review', 'to': 'in_progress'})
        run = dict(id='r', issue_id='i', workspace_id='w', agent_id='lead', status='failed',
                   created_at='2026-01-01T00:00:10Z', started_at='2026-01-01T00:00:11Z',
                   completed_at='2026-01-01T00:02:05Z', attempt=2, max_attempts=2)
        self.api.history[1:] = [move]
        self.api.runs = [run]
        return move, run

    def test_cross_stage_exhaustion_is_diagnostic_in_both_workflows(self):
        now = NOW - DAY + 200
        for engineering in (False, True):
            with self.subTest(engineering=engineering):
                _, run = self.crossed_stage(engineering)
                batch = self.scan(now)
                self.assertEqual([c['reason'] for c in batch['candidates']], ['retry_exhausted'])
                with self.assertRaises(ValueError):
                    self.save(batch, 'reserved')
                for change in (dict(attempt=1), dict(completed_at='2026-01-01T00:01:30.499Z')):
                    with patch.dict(run, change):
                        self.assertFalse(self.scan(now)['candidates'])

    def test_prior_runs_cannot_mask_exhaustion_or_allow_reservation(self):
        now = NOW - DAY + 200
        self.api.comments = [dict(id='msg', author_type='member', revision=1,
                                  created_at='2026-01-01T00:03:00Z', reply_count=0)]
        for engineering in (False, True):
            _, failed = self.crossed_stage(engineering)
            for agent in ('helper', 'lead'):
                for second in ('09', '10', '20'):
                    old = dict(failed, id='old', agent_id=agent, status='completed', attempt=1,
                               created_at=f'2026-01-01T00:00:{second}Z',
                               started_at='2026-01-01T00:00:21Z', completed_at='2026-01-01T00:00:30Z')
                    for runs in ([old, failed], [failed, old]):
                        self.api.runs = runs
                        for clock, event in ((now, None), (now + DAY, None), (now, 'i')):
                            with self.subTest(engineering=engineering, agent=agent, second=second,
                                              first=runs[0]['id'], clock=clock, event=event):
                                batch = self.scan(clock, event)
                                obs, = batch['candidates']
                                self.assertEqual(obs['reason'], 'new_evidence' if event else 'retry_exhausted')
                                self.assertTrue(obs['exhausted'])
                                with self.assertRaises(ValueError):
                                    self.save(batch, 'reserved')
        self.assertEqual(self.db.execute('SELECT count(*) FROM reviews').fetchone()[0], 0)

    def test_only_completed_owner_takeover_clears_exhaustion(self):
        now = NOW - DAY + 200
        for engineering in (False, True):
            _, failed = self.crossed_stage(engineering)
            later = dict(failed, id='later', status='completed', attempt=1, created_at='2026-01-01T08:02:06+08:00',
                         started_at='2026-01-01T00:02:07Z', completed_at='2026-01-01T00:02:30Z')
            for runs in ([later, failed], [failed, later]):
                self.api.runs = runs
                for change in (dict(agent_id='helper'), dict(status='cancelled'), dict(status='failed')):
                    with self.subTest(change=change, engineering=engineering), patch.dict(later, change):
                        batch = self.scan(now)
                        self.assertTrue(batch['candidates'][0]['exhausted'])
                        with self.assertRaises(ValueError):
                            self.save(batch, 'reserved')
                self.assertFalse(self.scan(now)['candidates'])
                self.assertFalse(self.scan(now + DAY)['candidates'][0]['exhausted'])
        self.assertEqual(self.save(self.scan(now + DAY), 'reserved')['result'], 'reserved')

    def test_ambiguous_owner_windows_are_order_independent(self):
        for engineering in (False, True):
            _, failed = self.crossed_stage(engineering)
            other = dict(failed, id='other', status='completed', attempt=1)
            for change in ({}, dict(created_at='2026-01-01T00:01:50Z', started_at='2026-01-01T00:01:51Z'),
                           dict(agent_id=None), dict(started_at=None), dict(completed_at=None)):
                with self.subTest(change=change, engineering=engineering), patch.dict(other, change):
                    for runs in ([failed, other], [other, failed]):
                        self.api.runs = runs
                        batch = engine['scan'](self.api, self.scope, self.db, NOW + 200, 'schedule')
                        self.assertEqual(batch['conflicts'], ['i'])
                        self.assertFalse(batch['candidates'] or batch['dispatch'])

    def test_periodic_review_and_changed_evidence_preserve_exhaustion(self):
        now = NOW - DAY + 200
        _, failed = self.crossed_stage()
        self.save(self.scan(now), 'diagnosis')
        peer = dict(failed, id='peer', agent_id='helper', status='completed',
                    created_at='2026-01-01T00:00:20Z', started_at='2026-01-01T00:00:21Z',
                    completed_at='2026-01-01T00:00:30Z')
        self.api.runs.insert(0, peer)
        self.assertFalse(self.scan(now + 1)['candidates'])
        periodic = self.scan(now + DAY)
        self.assertEqual(periodic['candidates'][0]['reason'], 'periodic')
        with self.assertRaises(ValueError):
            self.save(periodic, 'reserved')
        self.api.comments = [dict(id='msg', author_type='member', revision=1,
                                  created_at='2026-01-01T00:03:00Z', reply_count=0)]
        changed = self.scan(now + 1, 'i')
        self.assertEqual(changed['candidates'][0]['reason'], 'changed')
        self.assertTrue(changed['candidates'][0]['exhausted'])
        with self.assertRaises(ValueError):
            self.save(changed, 'reserved')

    def new_owner_run(self, failed, uid='next'):
        return dict(failed, id=uid, attempt=1, status='completed', created_at='2026-01-01T00:02:06Z',
                    started_at='2026-01-01T00:02:07Z', completed_at='2026-01-01T00:02:30Z')

    def test_missing_or_rewritten_failure_cannot_clear_persisted_diagnosis(self):
        now = NOW - DAY + 200
        for engineering in (False, True):
            for event in ('i', None):
                with self.subTest(engineering=engineering, event=event), TemporaryDirectory() as tmp:
                    path = Path(tmp) / 'ledger.sqlite3'
                    self.api = Sample()
                    _, failed = self.crossed_stage(engineering)
                    with sqlite3.connect(path) as db:
                        self.db = engine['initialize'](db)
                        first = self.scan(now)
                        self.save(first, 'diagnosis')
                    db.close()
                    self.db = engine['initialize'](sqlite3.connect(path))
                    self.addCleanup(self.db.close)
                    later = self.new_owner_run(failed)
                    for step, runs in enumerate(([], [dict(failed, status='completed')],
                            [dict(failed, attempt=1)], [dict(failed, completed_at='2026-01-01T00:02:04Z'), later],
                            [later], [dict(later, id=failed['id'])]), 1):
                        self.api.runs = runs
                        if event:
                            self.api.comments = [dict(id='msg', revision=step, author_type='member',
                                                      created_at='2026-01-01T00:03:21Z', reply_count=0)]
                        batch = self.scan(now + step * DAY if not event else now + step + 2, event)
                        obs, = batch['candidates']
                        self.assertEqual(obs['operation'], first['candidates'][0]['operation'])
                        self.assertTrue(obs['exhausted'] and obs['exhaustion_conflict'])
                        with self.assertRaisesRegex(ValueError, '只能诊断'):
                            self.save(batch, 'reserved')
                        self.save(batch, 'diagnosis')
                    self.assertFalse(engine['reserved'](self.db, obs['operation']))
                    self.api.runs = [failed]
                    restored = self.scan(now + 7 * DAY)
                    self.assertTrue(restored['candidates'][0]['exhausted'])
                    self.assertFalse(restored['candidates'][0]['exhaustion_conflict'])
                    self.save(restored, 'hold')
                    self.api.runs.append(later)
                    ready = self.scan(now + 8 * DAY)
                    self.assertFalse(ready['candidates'][0]['exhausted'])
                    with self.assertRaises(ValueError):
                        self.save(ready, 'reserved', sources=False)
                    self.assertEqual(self.save(ready, 'reserved')['result'], 'reserved')
                    self.db.close()

    def test_exhaustion_is_scoped_to_stage_entry_and_not_diagnosis_label(self):
        move, failed = self.crossed_stage()
        self.save(self.scan(NOW), 'diagnosis')
        self.api.runs.clear()
        move.update(id='reentry', created_at='2026-01-01T00:04:00Z')
        fresh = self.scan(NOW + DAY)
        self.assertFalse(fresh['candidates'][0]['exhausted'])
        self.save(fresh, 'diagnosis')
        ordinary = self.scan(NOW + 2 * DAY)
        self.assertEqual(self.save(ordinary, 'reserved')['result'], 'reserved')

    def test_recheck_exhaustion_before_record_and_reject_foreign_takeover(self):
        _, failed = self.crossed_stage()
        self.save(self.scan(NOW), 'hold')
        self.api.runs.append(self.new_owner_run(failed))
        ready = self.scan(NOW + DAY)
        self.api.runs.pop(0)
        with self.assertRaises(ValueError):
            self.save(ready, 'reserved')
        self.api.project['lead_id'] = self.api.card['assignee_id'] = 'other'
        self.api.runs[0]['agent_id'] = 'other'
        moved = self.scan(NOW + DAY)
        self.assertTrue(moved['candidates'][0]['exhausted'])
        with self.assertRaises(ValueError):
            self.save(moved, 'reserved')

    def test_recycled_id_or_drifted_completion_is_not_a_new_takeover(self):
        _, failed = self.crossed_stage()
        peer = self.new_owner_run(failed, 'helper-task')
        peer['agent_id'] = 'helper'
        self.api.runs.append(peer)
        self.save(self.scan(NOW), 'diagnosis')
        with patch.dict(peer, agent_id='lead'):
            conflict = self.scan(NOW + DAY)
            self.assertTrue(conflict['candidates'][0]['exhaustion_conflict'])
            with self.assertRaises(ValueError):
                self.save(conflict, 'reserved')
        later = self.new_owner_run(failed)
        self.api.runs.append(later)
        ready = self.scan(NOW + DAY)
        later['completed_at'] = '2026-01-01T00:02:31Z'
        with self.assertRaises(ValueError):
            self.save(ready, 'reserved')

    def test_stage_history_across_ordinary_reviews_gaps_and_repeated_exhaustion(self):
        # F、G 为两次耗尽，S 为两者之间的接手。N 可能是另一次接手，也可能已被改报。
        sequences = {
            'full': ('FN', 'F', 'Fn'),
            'missing': ('N', 'F', 'Fn'),
            'gap': ('F', 'N', 'Fn'),
            'repeat': ('FN', 'FSN', 'FSGN', 'FSGn'),
            'omit': ('FN', 'FSN', 'FSG', 'FSGn'),
            'first_seen_when_clear': ('F', 'FSN', 'FSG', 'FSGn'),
            'reverted': ('n', 'N', 'n', 'F', 'Fn'),
        }
        for engineering, event, reverse, repeat in product((False, True), ('i', None), (False, True), (0, 2)):
            for name, rounds in sequences.items():
                for change in ({}, dict(created_at='2026-01-01T08:03:26+08:00'),
                               dict(agent_id='helper'), dict(status='cancelled')):
                    with self.subTest(engineering=engineering, event=event, reverse=reverse, repeat=repeat,
                                      sequence=name, change=change), TemporaryDirectory() as tmp:
                        self.check_sequence(Path(tmp) / 'history.db', engineering, event, reverse,
                                            rounds[:1] * repeat + rounds, change)

    def check_sequence(self, path, engineering, event, reverse, rounds, change):
        self.api = Sample()
        _, failed = self.crossed_stage(engineering)
        success = self.new_owner_run(failed, 'first-takeover')
        next_run = dict(success, id='next', created_at='2026-01-01T00:03:26Z',
                        started_at='2026-01-01T00:03:27Z', completed_at='2026-01-01T00:03:50Z')
        runs = dict(F=failed, S=success, n=next_run, N=dict(next_run, **change),
                    G=dict(failed, id='second', created_at='2026-01-01T00:02:40Z',
                           started_at='2026-01-01T00:02:41Z', completed_at='2026-01-01T00:03:00Z'))
        previous = None
        try:
            for step, visible in enumerate(rounds):
                self.db.close()
                self.db = engine['initialize'](sqlite3.connect(path))
                self.api.runs = [runs[key] for key in (visible[::-1] if reverse ^ bool(step % 2) else visible)]
                if event:
                    self.api.comments = [dict(id='msg', revision=step + 1, author_type='member',
                                              created_at='2026-01-01T00:04:00Z', reply_count=0)]
                batch = self.scan(NOW + DAY + step * (17 if event else DAY), event)
                obs, = batch['candidates']
                self.assertEqual(obs['previous'], previous)
                if step + 1 < len(rounds):
                    self.save(batch, 'diagnosis')
                    previous = batch['batch']
            valid = not ('agent_id' in change or 'status' in change)
            self.assertEqual(obs['exhausted'], not valid)
            with self.assertRaises(ValueError):
                self.save(batch, 'reserved', sources=False)
            if valid:
                self.assertEqual(self.save(batch, 'reserved')['result'], 'reserved')
            else:
                with self.assertRaisesRegex(ValueError, '只能诊断'):
                    self.save(batch, 'reserved')
            self.assertEqual(engine['reserved'](self.db, obs['operation']), valid)
        finally:
            self.db.close()

    def test_losing_a_cleared_failure_and_its_takeover_cannot_clear_a_conflict(self):
        _, failed = self.crossed_stage()
        later = self.new_owner_run(failed)
        self.api.runs = [failed, later]
        self.save(self.scan(NOW + DAY), 'diagnosis')
        self.api.runs = [failed, dict(later, status='cancelled')]
        self.save(self.scan(NOW + 2 * DAY), 'diagnosis')
        self.api.runs = []
        missing = self.scan(NOW + 3 * DAY)
        with self.assertRaisesRegex(ValueError, '只能诊断'):
            self.save(missing, 'reserved')
        self.save(missing, 'diagnosis')
        self.api.runs = [failed, later]
        with self.assertRaisesRegex(ValueError, '只能诊断'):
            self.save(self.scan(NOW + 4 * DAY), 'reserved')
        self.api.runs.append(dict(later, id='fresh', created_at='2026-01-01T00:03:00Z',
                                  started_at='2026-01-01T00:03:01Z', completed_at='2026-01-01T00:03:02Z'))
        self.assertEqual(self.save(self.scan(NOW + 5 * DAY), 'reserved')['result'], 'reserved')

    def test_ordinary_diagnosis_with_seen_runs_does_not_create_exhaustion(self):
        _, failed = self.crossed_stage()
        self.api.runs = [self.new_owner_run(failed)]
        self.save(self.scan(NOW + DAY), 'diagnosis')
        self.api.runs.clear()
        normal = self.scan(NOW + 2 * DAY)
        self.assertEqual(normal['candidates'][0]['reason'], 'periodic')
        self.assertEqual(self.save(normal, 'reserved')['result'], 'reserved')

    def test_missing_second_failure_does_not_make_first_takeover_sufficient(self):
        _, first = self.crossed_stage()
        success = self.new_owner_run(first)
        second = dict(first, id='second', created_at='2026-01-01T00:02:40Z',
                      started_at='2026-01-01T00:02:41Z', completed_at='2026-01-01T00:03:00Z')
        self.api.runs = [first, success, second]
        self.save(self.scan(NOW + DAY), 'diagnosis')
        self.api.runs.remove(second)
        with self.assertRaisesRegex(ValueError, '只能诊断'):
            self.save(self.scan(NOW + 2 * DAY), 'reserved')

    def test_old_empty_checkpoint_cannot_erase_seen_run_or_failure(self):
        _, failed = self.crossed_stage()
        later = self.new_owner_run(failed)
        self.api.runs.append(dict(later, agent_id='helper'))
        self.save(self.scan(NOW), 'diagnosis')
        prior = json.loads(self.db.execute('SELECT proof FROM review_exhaustions').fetchone()[0])
        prior['pending'] = prior.pop('failures')
        with self.db:
            self.db.execute('UPDATE review_exhaustions SET proof=?', (json.dumps(prior),))
        batch = self.scan(NOW + DAY)
        self.save(batch, 'diagnosis')
        with self.db:
            self.db.execute("UPDATE review_exhaustions SET proof='{}' WHERE batch=?", (batch['batch'],))
        for rows in ([], [failed, later]):
            self.api.runs = rows
            with self.assertRaisesRegex(ValueError, '只能诊断'):
                self.save(self.scan(NOW + 2 * DAY), 'reserved')
        good = self.new_owner_run(failed, 'good')
        self.api.runs = [failed, good, dict(later, created_at='2026-01-01T00:03:00Z',
                                           started_at='2026-01-01T00:03:01Z', completed_at='2026-01-01T00:03:02Z')]
        self.assertFalse(self.scan(NOW + 2 * DAY)['candidates'][0]['exhausted'])
        self.api.runs.pop()
        self.assertEqual(self.save(self.scan(NOW + 2 * DAY), 'reserved')['result'], 'reserved')

    def test_gap_preserves_terminal_runs_until_independent_takeover(self):
        for engineering in (False, True):
            for event in ('i', None):
                for change in (dict(agent_id='helper'), dict(status='cancelled'), dict(attempt=2),
                               dict(completed_at='2026-01-01T00:02:30.001Z'), {}):
                    with self.subTest(engineering=engineering, event=event, change=change), TemporaryDirectory() as tmp:
                        self.check_gap(Path(tmp) / 'reviews.db', engineering, event, change)

    def check_gap(self, path, engineering, event, change):
        self.api = Sample()
        _, failed = self.crossed_stage(engineering)
        later = self.new_owner_run(failed)

        def observe(step, runs):
            self.db.close()
            self.db = engine['initialize'](sqlite3.connect(path))
            self.api.runs = runs
            if event and step:
                self.api.comments = [dict(id='msg', revision=step, author_type='member',
                                          created_at='2026-01-02T00:00:00Z', reply_count=0)]
            return self.scan(NOW + step * (1 if event else DAY), event)

        try:
            self.save(observe(0, [failed]), 'diagnosis')
            gap = observe(1, [dict(later, **change)])
            self.assertTrue(gap['candidates'][0]['exhaustion_conflict'])
            self.save(gap, 'diagnosis')
            restored = observe(2, [failed, dict(later, created_at='2026-01-01T08:02:06+08:00')])
            if change:
                self.assertTrue(restored['candidates'][0]['exhaustion_conflict'])
                with self.assertRaisesRegex(ValueError, '只能诊断'):
                    self.save(restored, 'reserved')
                self.save(restored, 'diagnosis')
                self.save(observe(3, [failed]), 'diagnosis')
                with self.assertRaisesRegex(ValueError, '只能诊断'):
                    self.save(observe(4, [failed, later]), 'reserved')
                fresh = dict(later, id='fresh', created_at='2026-01-01T00:03:00Z',
                             started_at='2026-01-01T00:03:01Z', completed_at='2026-01-01T00:03:02Z')
                restored = observe(5, [failed, later, fresh])
            self.assertEqual(self.save(restored, 'reserved')['result'], 'reserved')
        finally:
            self.db.close()

    def test_contradiction_during_gap_survives_return_to_first_report(self):
        _, failed = self.crossed_stage()
        self.save(self.scan(), 'diagnosis')
        later = self.new_owner_run(failed)
        for step, report in enumerate((later, dict(later, status='cancelled'), later), 1):
            self.api.runs = [report]
            self.save(self.scan(NOW + step * DAY), 'diagnosis')
        self.api.runs = [failed, later]
        with self.assertRaisesRegex(ValueError, '只能诊断'):
            self.save(self.scan(NOW + 4 * DAY), 'reserved')

    def test_duplicate_id_across_agents_cannot_prove_takeover(self):
        _, failed = self.crossed_stage()
        self.save(self.scan(), 'diagnosis')
        later = self.new_owner_run(failed)
        peer = dict(later, agent_id='helper')
        for runs in ([failed, later, peer], [peer, later, failed]):
            self.api.runs = runs
            batch = engine['scan'](self.api, self.scope, self.db, NOW + DAY, 'schedule')
            self.assertEqual(batch['conflicts'], ['i'])
            self.assertFalse(batch['candidates'] or batch['dispatch'])

    def test_gap_snapshot_detects_same_id_drift_before_record(self):
        _, failed = self.crossed_stage()
        self.save(self.scan(), 'diagnosis')
        later = self.new_owner_run(failed)
        self.api.runs = [dict(later, status='cancelled')]
        gap = self.scan(NOW + DAY)
        self.api.runs = [later]
        with self.assertRaisesRegex(ValueError, '已变化'):
            self.save(gap, 'diagnosis')

    def test_legacy_seen_ids_cannot_prove_new_takeover(self):
        _, failed = self.crossed_stage()
        self.save(self.scan(), 'diagnosis')
        proof = json.loads(self.db.execute('SELECT proof FROM review_exhaustions').fetchone()[0])
        proof['seen'] = [engine['digest']('next')]
        with self.db:
            self.db.execute('UPDATE review_exhaustions SET proof=?', (json.dumps(proof),))
        self.api.runs = [failed, self.new_owner_run(failed)]
        with self.assertRaisesRegex(ValueError, '只能诊断'):
            self.save(self.scan(NOW + DAY), 'reserved')
        self.api.runs = [failed, self.new_owner_run(failed, 'fresh')]
        self.assertEqual(self.save(self.scan(NOW + DAY), 'reserved')['result'], 'reserved')

    def test_legacy_review_requires_reconstructible_signal(self):
        _, failed = self.crossed_stage()
        batch = self.scan(NOW)
        obs, = batch['candidates']
        binding = ['w', 'p', 'i', 'in_progress', 'move']
        context = [binding, 2, self.api.card['title'], {}, 'lead', []]
        with self.db:
            self.db.execute('INSERT INTO reviews VALUES (?,?,?,?,?,?,?)',
                            (obs['operation'], batch['batch'], engine['digest']([*context, failed['id']]),
                             obs['snapshot'], NOW, 'diagnosis', 'evidence'))
        self.api.runs.clear()
        missing = self.scan(NOW + DAY)
        self.assertTrue(missing['candidates'][0]['exhaustion_conflict'])
        self.save(missing, 'diagnosis')
        self.api.runs = [failed, self.new_owner_run(failed)]
        self.assertEqual(self.save(self.scan(NOW + 2 * DAY), 'reserved')['result'], 'reserved')

    def test_failure_in_proof_write_rolls_back_the_review(self):
        self.crossed_stage()
        first = self.scan(NOW)
        self.db.execute("CREATE TRIGGER fail_save BEFORE INSERT ON review_exhaustions "
                        "BEGIN SELECT RAISE(ABORT, 'interrupted'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.save(first, 'diagnosis')
        self.assertIsNone(engine['last'](self.db, first['candidates'][0]['operation']))
        self.db.execute('DROP TRIGGER fail_save')
        self.assertEqual(self.save(first, 'diagnosis')['result'], 'diagnosis')

    def test_cross_stage_ambiguous_attribution_has_no_candidate(self):
        move, run = self.crossed_stage()
        def conflict():
            batch = engine['scan'](self.api, self.scope, self.db, NOW - DAY + 200, 'schedule')
            self.assertEqual(batch['conflicts'], ['i'])
            self.assertFalse(batch['candidates'] or batch['dispatch'])
        for row, delta in ((run, dict(agent_id='other')), (run, dict(started_at=None)),
                           (run, dict(completed_at=None)), (run, dict(started_at='2026-01-01T00:01:31Z')),
                           (move, dict(actor_type='member')), (move, dict(actor_id='other')),
                           (self.api.card, dict(assignee_id='other'))):
            with self.subTest(delta=delta), patch.dict(row, delta):
                conflict()
        self.api.runs.append(dict(run, id='other', created_at=START))
        conflict()

    def test_competing_event_and_schedule_claim_same_operation(self):
        batch, event = self.scan(), self.scan(event='i')
        with self.assertRaises(ValueError):
            self.save(batch, 'reserved', sources=False)
        with self.assertRaises(ValueError):
            self.save(batch, 'reserved', pending=True)
        result = self.save(event, 'reserved')
        self.assertFalse(result['dispatch'])
        with self.assertRaises(ValueError):
            self.save(batch, 'reserved')
        self.api.card['description_revision'] += 1
        stale = self.scan()
        self.assertTrue(stale['candidates'][0]['reserved'])
        self.assertEqual(result['operation'], stale['candidates'][0]['operation'])
        with self.assertRaises(ValueError):
            self.save(stale, 'reserved')
        self.assertFalse(any('add' in call for call in self.api.calls))

    def test_snapshot_and_owner_drift(self):
        batch = self.scan()
        self.api.card['revision'] += 1
        with self.assertRaises(ValueError):
            self.save(batch)
        self.api.project['lead_id'] = 'other'
        with self.assertRaises(ValueError):
            self.save(self.scan(), 'reserved')

    def test_only_self_event_can_observe_running_card(self):
        self.api.runs = [dict(id='self', issue_id='i', workspace_id='w', status='running', agent_id='manager')]
        self.assertFalse(self.scan()['candidates'])
        self.assertTrue(self.scan(event='i')['candidates'])
        self.api.runs.append(dict(id='other', issue_id='i', workspace_id='w', status='queued'))
        self.assertFalse(self.scan(event='i')['candidates'])

    def test_project_and_wait_exclusions(self):
        for change in (dict(metadata={'paused': True}),
                       dict(labels=[{'name': '仅登记'}]), dict(status='backlog'), dict(status='done'),
                       dict(blocked_count=1), dict(assignee_type='member'), dict(id='except')):
            self.api = Sample()
            self.api.card.update(change)
            self.assertFalse(self.scan()['candidates'])
            self.assertNotIn(('issue', 'timeline', 'i'), self.api.calls)
        self.api = Sample()
        self.api.wakes = [dict(enabled=True)]
        self.assertFalse(self.scan()['candidates'])
        self.api.wakes = []
        self.api.project['archived_at'] = START
        self.assertFalse(self.scan()['candidates'])

    def test_repeated_returns_do_not_wait_a_day(self):
        for index, stage in enumerate(['in_review', 'in_progress'] * 2):
            previous = 'in_review' if stage == 'in_progress' else 'in_progress'
            self.api.history.append(dict(action='status_changed', id=str(index), created_at=START,
                                         details={'from': previous, 'to': stage}))
        self.api.card.update(status='in_progress')
        self.assertEqual(self.scan(NOW - 1)['candidates'][0]['reason'], 'repeated_return')

    def test_human_signal_before_last_page_of_agent_replies(self):
        root = dict(id='root', revision=1, author_id='bot', author_type='agent', created_at=START,
                    last_activity_at=START, reply_count=31)
        replies = [dict(root, id=str(i)) for i in range(30)]
        older = dict(root, id='older', author_type='member', author_id='member')
        pages = Mock(side_effect=[[root], [root, *replies], [root, older]])
        self.assertEqual(engine['member_signal'](pages, 'i', NOW - DAY), ([('older', 1)], True))
        self.assertIn('--before-id', pages.call_args.args)
        pages = Mock(side_effect=[[root], [root, *replies], [root, replies[0]]])
        with self.assertRaises(ValueError):
            engine['member_signal'](pages, 'i', NOW - DAY)

    def test_other_device_keeps_request_id_across_revision(self):
        first = self.scan()['candidates'][0]
        self.api.card['revision'] += 1
        self.api.card['description_revision'] += 1
        other = engine['initialize'](sqlite3.connect(':memory:'))
        self.addCleanup(other.close)
        replay = engine['scan'](self.api, self.scope, other, NOW, 'schedule')
        self.assertFalse(replay['dispatch'])
        self.assertEqual(first['operation'], replay['candidates'][0]['operation'])
        self.assertNotEqual(first['snapshot'], replay['candidates'][0]['snapshot'])

    def test_earlier_member_correction_is_immediate(self):
        self.api.history.append(dict(id='m', action='status_changed', created_at='2026-01-01T01:00:00Z',
                                     details={'from': 'todo', 'to': 'in_review'}))
        self.api.comments = [dict(id='old', author_type='member', revision=1, created_at=START, reply_count=0),
                             dict(id='robot', author_type='agent', revision=1, created_at=START, reply_count=0)]
        now = NOW + DAY
        self.save(self.scan(now))
        self.api.comments[1]['revision'] += 1
        self.assertFalse(self.scan(now+1, 'i')['candidates'])
        self.api.comments[0]['revision'] += 1
        new = self.scan(now+2, 'i')
        self.assertEqual(new['candidates'][0]['reason'], 'changed')
        self.save(new)
        self.assertFalse(self.scan(now+3, 'i')['candidates'])

    def test_missing_or_mismatched_artifact_never_spends_claim(self):
        batch = self.scan()
        obs, = batch['candidates']
        from decision import digest
        sign = dict(action='authorize', scope='implement', version=obs['snapshot'])
        for action in ('review', 'revise'):
            gate = dict(sign, action=action, artifact='A')
            sources = [dict(ref='x', author_id='u', author_type='member', revision=1, mode='quote',
                            sha256=digest('q'), decisions=[sign, gate])]
            origins = [dict(i, kind='user', ref='x', revision=1, quote='q') for i in (sign, gate)]
            for fields in ({}, {'artifact': 'B'}, {'artifact': 'A'}):
                decision = dict(sign, issue='i', decider='u', origins=origins, **fields)
                review = dict(batch=batch['batch'], issue='i', result='reserved', evidence='e', difference='d',
                              exclusive_evidence='lock', pending_effects=False, decision=decision)
                with self.subTest(action=action, fields=fields), self.assertRaises(ValueError):
                    engine['record'](self.api, self.scope, self.db, NOW, batch, review, sources)
                self.assertIsNone(engine['last'](self.db, obs['operation']))
        self.assertEqual(self.save(batch, 'reserved')['result'], 'reserved')

    def test_unverifiable_wait_is_visible_and_blocks_release(self):
        self.api.card['metadata'] = {'kit_external_wait.old': {}}
        batch = engine['scan'](self.api, self.scope, self.db, NOW, 'schedule')
        self.assertEqual(batch['conflicts'], ['i'])
        self.assertFalse(batch['candidates'])
        with self.assertRaises(CommandError):
            check_release_window(self.api, [self.api.flow])

    def test_pilot_never_lists_other_issues(self):
        self.scope['only'] = 'i'
        self.assertFalse(self.scan(event='else')['candidates'])
        self.assertTrue(self.scan()['candidates'])
        self.assertFalse(any(a[:2] == ('issue', 'list') or 'else' in a for a in self.api.calls))

    def test_incomplete_page(self):
        self.api.count = 2
        with self.assertRaises(ValueError):
            self.scan()

    def test_engineering_four_distinct_handlers_and_edges(self):
        steps = load_json(CONFIG / 'workflows/engineering.json')['steps']
        steps[4]['status_key'] = steps[4].pop('new_status')['key']
        self.api.flow.update(steps=steps, description='[workbench workflow key: kit-engineering]')
        self.api.card.update(status='delivery', assignee_id=steps[4]['handler']['id'])
        self.assertEqual(self.scan()['candidates'][0]['owner'], self.api.card['assignee_id'])
        steps[4]['back_status_key'] = 'todo'
        self.assertIsNone(self.scan()['candidates'][0]['owner'])

    def test_protected_release_window(self):
        check_release_window(self.api, [self.api.flow])
        self.api.wakes.append(dict(enabled=True))
        with self.assertRaises(CommandError):
            check_release_window(self.api, [self.api.flow])
        self.api.wakes.clear()
        self.api.card['metadata']['kit_external_wait'] = {}
        with self.assertRaises(CommandError):
            check_release_window(self.api, [self.api.flow])


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.request = dict(workspace='w', pilot=str(uuid4()), phase='pilot', excluded=[str(uuid4())],
                            sources=[dict(issue=str(uuid4()), comment=str(uuid4()), revision=1)])
        key = engine['ROLE']
        role = agent_configs('codex')[key]
        self.api = Sample()
        self.api.card['id'] = self.request['pilot']
        self.manager = dict(id='m', name=role['name'], workspace_id='w', status='idle', updated_at=START,
                            instructions=role['instructions'], runtime_mode='local', visibility='private',
                            runtime_bound=True, runtime_id='host', permission_mode='private',
                            description=f"[workbench agent key: {key} version: {role['version']}]",
                            skills=[dict(enabled=True, name=n) for n in role['workspace_skills']])
        self.news = dict(title='old', id='n', workspace_id='w', project_id='news', status='paused',
                         updated_at=START, assignee_id='other', trigger_kinds=['schedule'])
        self.news_rule = dict(id='old', autopilot_id='n', kind='schedule', enabled=True,
                              cron_expression='0 7 * * *', timezone='Asia/Hong_Kong', updated_at=START)
        self.rows = [self.news]
        self.triggers = []
        self.writes = []
        self.history = []
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.client = Mock(workspace='w', side_effect=self.read, config_path=Path(tmp.name) / 'config')
        package = patch('lib.routes.review_package', return_value=(True, 'engine', 'package'))
        self.package = package.start()
        self.addCleanup(package.stop)

    def read(self, *args, **kw):
        if 'output' in kw:
            self.writes.append(args[:2])
            self.assertTrue(kw['output'])
            if args[:2] == ('autopilot', 'create'):
                self.rows.append(dict(title=args[3], id='a', workspace_id=self.client.workspace,
                                      project_id=None, status='active', description=args[5], assignee_id='m', assignee_type='agent',
                                      updated_at=START, execution_mode='run_only', last_run_at=None))
                return self.rows[-1]
            elif args[:2] == ('autopilot', 'trigger-add'):
                self.triggers.append(dict(kind=args[4], enabled=True, cron_expression=args[6],
                                          timezone=args[8], autopilot_id=args[2], id='tr', last_fired_at=None,
                                          created_at=START, next_run_at='2026-01-01T01:00:00Z'))
                return self.triggers[0]
            elif args[:2] == ('autopilot', 'update'):
                self.rows[-1]['description'] = args[4]
                return self.rows[-1]
            self.fail('unexpected write')
        if args[:2] == ('issue', 'comment') and '--thread' in args:
            return [self.comment, *self.replies]
        if args[0] in ('project', 'workflow', 'issue'):
            return self.api(*args)
        if args == ('agent', 'list'):
            return [self.manager]
        if args == ('autopilot', 'list'):
            return dict(total=len(self.rows), autopilots=self.rows)
        if args == ('autopilot', 'get', self.rows[-1]['id']):
            return deepcopy(dict(autopilot=self.rows[-1], triggers=self.triggers))
        if args == ('autopilot', 'trigger-list', self.news['id']):
            return deepcopy(dict(total=1, triggers=[self.news_rule]))
        if args == ('autopilot', 'trigger-list', self.rows[-1]['id']):
            return deepcopy(dict(total=len(self.triggers), triggers=self.triggers))
        if args == ('autopilot', 'runs', self.rows[-1]['id']):
            return deepcopy(dict(total=len(self.history), runs=self.history))
        self.fail('unexpected read')

    def approved_request(self, expected=None):
        plan = review_plan(self.client, self.request)
        proof = dict(head='h', passed=True, evidence='checks')
        gate = dict(workspace=self.client.workspace, expected=expected or plan['expected'],
                    action=plan['action'], operator='ops', candidate='h', review=dict(proof, reviewer='v'), ci=proof, rollback='pause',
                    exclusive_evidence='lock')
        return dict(self.request, approval=gate)

    def apply(self, expected=None):
        return self.publish(self.approved_request(expected))

    def publish(self, request, journal=None):
        from lib.routes import apply_review
        if journal is None:
            journal = Mock(saved=None)
        with patch('lib.routes.verify_checkout'):
            return apply_review(self.client, request, journal=journal)

    def test_plan_and_publish_one_step_at_a_time(self):
        news = deepcopy(self.news)
        self.assertEqual(self.apply()['after']['action'], 'schedule')
        after = self.apply()['after']
        self.assertEqual(after['action'], 'verified')
        self.assertEqual(after['args'], [])
        self.assertEqual(self.triggers[0]['cron_expression'], 'TZ=Asia/Hong_Kong 0 9 * * *')
        self.assertEqual(self.news, news)
        self.assertEqual(len(self.writes), 2)
        engine['check_schedule'](self.client, after['scope'])
        self.rows[-1]['status'] = 'paused'
        self.assertEqual(review_plan(self.client, self.request)['action'], 'paused')
        with self.assertRaises(ValueError):
            engine['check_schedule'](self.client, after['scope'])
        self.rows[-1]['status'] = 'active'
        self.triggers[0]['timezone'] = 'UTC'
        with self.assertRaises(CommandError):
            review_plan(self.client, self.request)

    def test_cron_round_trip_preserves_both_fields(self):
        from audit import monitor
        plan = self.apply()['after']
        self.assertEqual(plan['args'], ['autopilot', 'trigger-add', 'a', '--kind', 'schedule',
                                        '--cron', 'TZ=Asia/Hong_Kong 0 9 * * *', '--timezone', 'Asia/Hong_Kong'])
        self.apply(plan['expected'])
        verified = monitor(self.client, 'verify', self.request, 0)
        self.assertEqual(verified['action'], 'verified')
        engine['check_schedule'](self.client, verified['scope'])
        self.assertEqual(self.writes, [('autopilot', 'create'), ('autopilot', 'trigger-add')])
        self.assertEqual(len(self.triggers), 1)

    def test_first_window_is_strictly_after_trigger_creation(self):
        spec = engine['DAILY_TRIGGER']
        for created, expected in [
                ('2026-01-01T08:59:59.999999+08:00', '2026-01-01T01:00:00+00:00'),
                ('2026-01-01T01:00:00Z', '2026-01-02T01:00:00+00:00'),
                ('2026-01-01T01:00:00.001Z', '2026-01-02T01:00:00+00:00'),
                ('2026-12-31T23:59:59+08:00', '2027-01-01T01:00:00+00:00')]:
            with self.subTest(created=created):
                self.assertEqual(engine['first_due'](spec, created).isoformat(), expected)
        for created in (None, '', '2026-01-01T00:00:00'):
            with self.assertRaises(ValueError):
                engine['first_due'](spec, created)

    def test_invalid_first_window_stays_pending_even_when_all_reads_agree(self):
        for due in ('2026-01-01T00:00:01Z', '2026-01-01T09:00:00Z', '2026-01-02T01:00:00Z'):
            with self.subTest(due=due), TemporaryDirectory() as folder:
                self.rows, self.triggers, self.writes = [self.news], [], []
                self.client.config_path = Path(folder) / 'config'
                plan = self.apply()['after']
                def change(row):
                    row['next_run_at'] = due
                    self.triggers[0]['next_run_at'] = due
                self.change_after_write('trigger-add', change)
                with self.assertRaisesRegex(CommandError, '首次计划'):
                    self.apply()
                self.assert_stopped(2)
                with self.assertRaisesRegex(ValueError, '首次计划'):
                    engine['check_schedule'](self.client, plan['scope'])

    def test_readback_must_match_the_bound_creation_instant(self):
        self.apply()
        self.change_after_write('trigger-add', lambda _: self.triggers[0].update(
            created_at='2026-01-01T00:00:02Z'))
        with self.assertRaisesRegex(CommandError, '创建时间'):
            self.apply()
        self.assert_stopped(2)

    def test_independent_read_recomputes_first_due_and_later_runs_do_not_reset_it(self):
        from audit import monitor
        self.apply()
        after = self.apply()['after']
        def reader(*args):
            return self.read(*args)
        reader.workspace = 'w'
        skipped = '2026-01-02T01:00:00Z'
        pin = dict(after['monitor_receipt'], first_due=skipped)
        with patch.dict(self.triggers[0], next_run_at=skipped):
            with self.assertRaisesRegex(CommandError, '首次计划'):
                monitor(reader, 'verify', dict(self.request, monitor_receipt=pin), 0)
            with patch.dict(self.triggers[0], last_fired_at=START), self.assertRaises(ValueError):
                engine['check_schedule'](self.client, after['scope'])
            with patch.dict(self.triggers[0], last_fired_at=after['monitor_receipt']['first_due']):
                engine['check_schedule'](self.client, after['scope'])

    def test_same_due_cannot_hide_cron_or_zone_drift(self):
        self.apply()
        after = self.apply()['after']
        trigger = self.triggers[0]
        for drift in (dict(cron_expression='0 9 * * *'), dict(timezone='UTC'),
                      dict(cron_expression='TZ=UTC 0 9 * * *'),
                      dict(cron_expression='TZ=Asia/Hong_Kong TZ=Asia/Hong_Kong 0 9 * * *')):
            with self.subTest(drift=drift), patch.dict(trigger, drift):
                self.assertEqual(trigger['next_run_at'], after['monitor_receipt']['first_due'])
                self.assert_stopped(2)
                with self.assertRaises(ValueError):
                    engine['check_schedule'](self.client, after['scope'])

    def test_missing_or_inconsistent_prefix_stops_before_creation(self):
        config = deepcopy(load_json(CONFIG / 'automations.json'))
        for expression in ('0 9 * * *', 'TZ=UTC 0 9 * * *', 'TZ=Asia/Hong_Kong TZ=Asia/Hong_Kong 0 9 * * *'):
            config['reassessment']['trigger']['cron_expression'] = expression
            with self.subTest(expression=expression), patch('lib.routes.load_json', return_value=config):
                with self.assertRaisesRegex(CommandError, '时区'):
                    self.apply()
        self.assertFalse(self.writes)

    def test_mismatched_trigger_response_cannot_be_repaired_by_readback(self):
        self.apply()
        self.change_after_write('trigger-add', lambda response: response.update(timezone='UTC'))
        with self.assertRaisesRegex(CommandError, '加时回执'):
            self.apply()
        self.assertEqual(self.triggers[0]['timezone'], 'Asia/Hong_Kong')
        self.assert_stopped(2)

    def test_cron_lost_after_successful_response_stays_pending(self):
        self.apply()
        self.change_after_write('trigger-add', lambda _: self.triggers[0].update(cron_expression='0 9 * * *'))
        with self.assertRaisesRegex(CommandError, '时区'):
            self.apply()
        self.triggers[0]['cron_expression'] = 'TZ=Asia/Hong_Kong 0 9 * * *'
        self.assert_stopped(2)

    def test_no_apply_if_unpublished_busy_or_stale(self):
        self.package.return_value = False, 'engine', 'other'
        self.assertEqual(review_plan(self.client, self.request)['args'], [])
        with self.assertRaises(CommandError):
            self.apply()
        self.package.return_value = True, 'engine', 'package'
        with self.assertRaises(CommandError):
            self.apply('stale')
        self.manager['status'] = 'working'
        with self.assertRaises(CommandError):
            self.apply()
        self.assertFalse(self.writes)

    def test_conflicting_plans(self):
        self.apply()
        self.rows.append(dict(self.rows[-1], id='b'))
        with self.assertRaises(CommandError):
            review_plan(self.client, self.request)

    def change_after_write(self, operation, change):
        # 让返回值保持写入当刻的标识，随后仅改变 Cloud 回读，避免共享对象掩盖错绑。
        def intercept(*args, **kw):
            result = deepcopy(self.read(*args, **kw))
            if 'output' in kw and args[1] == operation:
                change(result)
            return result
        self.client.side_effect = intercept

    def assert_stopped(self, count):
        from audit import monitor
        with self.assertRaises(CommandError):
            monitor(self.client, 'verify', self.request, 0)
        with self.assertRaises(CommandError):
            self.apply()
        self.assertEqual(len(self.writes), count)
        self.assertEqual(self.news['status'], 'paused')

    def test_protected_trigger_change_stops_before_write(self):
        request = self.approved_request()
        for change in (dict(id='new'), dict(autopilot_id='x'), dict(enabled=False),
                       dict(cron_expression='1 7 * * *'), dict(timezone='UTC')):
            with self.subTest(change=change), patch.dict(self.news_rule, change), self.assertRaises(CommandError):
                self.publish(request)
        self.assertFalse(self.writes)

    def test_protected_kinds_missing_after_creation(self):
        self.change_after_write('create', lambda _: self.news.pop('trigger_kinds'))
        with self.assertRaisesRegex(CommandError, '旁路'):
            self.apply()
        self.assert_stopped(1)

    def test_protected_schedule_drift_after_trigger_add(self):
        self.apply()
        self.change_after_write('trigger-add', lambda _: self.news_rule.update(timezone='UTC'))
        with self.assertRaisesRegex(CommandError, '旁路'):
            self.apply()
        self.assert_stopped(2)

    def test_create_last_run_without_history(self):
        self.change_after_write('create', lambda _: self.rows[-1].update(last_run_at=START))
        with self.assertRaisesRegex(CommandError, '已有触发'):
            self.apply()
        self.assert_stopped(1)

    def test_run_only_visible_in_history(self):
        self.change_after_write('create', lambda _: self.history.append(dict(id='early', autopilot_id='a')))
        with self.assertRaisesRegex(CommandError, '非本调度'):
            self.apply()
        self.assert_stopped(1)

    def test_creation_id_changed_on_readback(self):
        self.change_after_write('create', lambda _: self.rows[-1].update(id='replacement'))
        with self.assertRaisesRegex(CommandError, '原写入回执'):
            self.apply()
        self.assert_stopped(1)

    def test_replaced_between_commands(self):
        result = self.apply()
        self.assertEqual(result['after']['monitor_receipt'], dict(autopilot_id='a', trigger_id=None))
        self.rows[-1]['id'] = 'replacement'
        self.assert_stopped(1)

    def test_run_between_creation_and_scheduling(self):
        self.apply()
        self.rows[-1]['last_run_at'] = START
        self.assert_stopped(1)

    def test_list_exposes_trigger_missing_from_detail(self):
        self.apply()
        with patch.dict(self.rows[-1], trigger_kinds=['schedule']):
            self.assert_stopped(1)
        with patch.dict(self.rows[-1], next_run_at=START):
            self.assert_stopped(1)

    def test_target_drift_between_list_and_get(self):
        self.apply()
        def drift(*args, **kw):
            result = deepcopy(self.read(*args, **kw))
            if args == ('autopilot', 'list'):
                result['autopilots'][-1]['assignee_id'] = 'other'
            return result
        self.client.side_effect = drift
        self.assert_stopped(1)

    def test_reader_allows_trigger_list_only(self):
        from lib.maintenance import Reader
        with patch.dict('os.environ', MULTICA_WORKSPACE_ID='w'), patch('lib.maintenance.run_json') as read:
            client = Reader()
            client('autopilot', 'trigger-list', 'a')
            for op in ('trigger-add', 'trigger-update', 'trigger-delete', 'trigger'):
                with self.assertRaises(CommandError):
                    client('autopilot', op, 'a')
            read.assert_called_once_with([client.cli, 'autopilot', 'trigger-list', 'a', '--output', 'json'])

    def test_manager_started_during_creation(self):
        self.change_after_write('create', lambda _: self.manager.update(status='working'))
        with self.assertRaisesRegex(CommandError, '回读不符'):
            self.apply()
        self.assert_stopped(1)

    def test_replaced_after_trigger_write(self):
        def replace(_):
            self.rows[-1]['id'] = 'replacement'
            self.triggers[0]['autopilot_id'] = 'replacement'
        self.apply()
        self.change_after_write('trigger-add', replace)
        with self.assertRaisesRegex(CommandError, '原写入回执'):
            self.apply()
        self.assert_stopped(2)

    def test_foreign_trigger_on_readback(self):
        self.apply()
        self.change_after_write('trigger-add', lambda _: self.triggers[0].update(autopilot_id='b'))
        with self.assertRaisesRegex(CommandError, '触发器归属'):
            self.apply()
        self.assert_stopped(2)

    def test_trigger_fired_before_readback(self):
        self.apply()
        self.change_after_write('trigger-add', lambda _: self.triggers[0].update(last_fired_at=START))
        with self.assertRaisesRegex(CommandError, '已有触发'):
            self.apply()
        self.assert_stopped(2)

    def test_verify_rechecks_stored_identity_and_trigger_list(self):
        self.apply()
        self.apply()
        with patch.dict(self.rows[-1], id='b'), patch.dict(self.triggers[0], autopilot_id='b'):
            self.assert_stopped(2)
        for change in (dict(id='second'), dict(autopilot_id='b'), dict(last_fired_at=START)):
            with self.subTest(change=change), patch.dict(self.triggers[0], change):
                self.assert_stopped(2)
        self.client.side_effect = lambda *a, **kw: (dict(total=0, triggers=[])
                if a[:2] == ('autopilot', 'trigger-list') else self.read(*a, **kw))
        self.assert_stopped(2)

    def test_missing_native_receipt_cannot_adopt_lookalike(self):
        self.change_after_write('create', lambda result: result.clear())
        with self.assertRaisesRegex(CommandError, '缺少原生'):
            self.apply()
        self.assert_stopped(1)

    def test_response_lost_no_replay_even_if_object_not_visible(self):
        def timeout(_):
            self.rows.pop()
            raise TimeoutError()
        self.change_after_write('create', timeout)
        with self.assertRaises(TimeoutError):
            self.apply()
        self.assert_stopped(1)

    def test_schedule_response_lost_checks_target_without_replay(self):
        self.apply()
        def timeout(_):
            raise TimeoutError()
        self.change_after_write('trigger-add', timeout)
        with self.assertRaises(TimeoutError):
            self.apply()
        self.assertEqual(self.client.call_args.args, ('autopilot', 'runs', 'a'))
        self.assert_stopped(2)

    def test_runs_after_scheduling_match_trigger_and_all_pages(self):
        from audit import monitor
        self.apply()
        self.apply()
        due = self.triggers[0]['next_run_at']
        self.rows[-1]['last_run_at'] = due
        self.triggers[0]['last_fired_at'] = due
        self.history.append(dict(id='r', source='schedule', trigger_id='tr', autopilot_id='a', triggered_at=due))
        with patch.dict(self.history[0], triggered_at=START):
            self.assert_stopped(2)
        self.assertEqual(monitor(self.client, 'verify', self.request, 0)['action'], 'verified')
        def another_page(*args, **kw):
            if args[:2] == ('autopilot', 'runs'):
                runs = self.history if len(args) == 3 else [dict(self.history[0], id='s', trigger_id='other')]
                return dict(total=2, runs=runs)
            return self.read(*args, **kw)
        self.client.side_effect = another_page
        self.assert_stopped(2)

    def test_task_view_needs_the_original_receipt(self):
        from audit import monitor
        self.apply()
        pin = self.apply()['after']['monitor_receipt']
        def reader(*args):
            return self.read(*args)
        reader.workspace = 'w'
        with self.assertRaises(CommandError):
            monitor(reader, 'verify', self.request, 0)
        result = monitor(reader, 'verify', dict(self.request, monitor_receipt=pin), 0)
        self.assertEqual(result['action'], 'verified')
        with patch.dict(self.triggers[0], next_run_at=START):
            self.assert_stopped(2)

    def test_schedule_readback_requires_the_original_autopilot(self):
        from lib.maintenance_recovery import fingerprint
        self.apply()
        self.apply()
        target = fingerprint(self.rows[-1]['id'])
        self.assertEqual(review_plan(self.client, self.request, target_digest=target)['action'], 'verified')
        self.rows[-1]['id'] = 'replacement'
        with self.assertRaisesRegex(CommandError, '被替换'):
            review_plan(self.client, self.request, target_digest=target)
        self.assertEqual(len(self.writes), 2)

    def test_admin_entry_requires_the_shared_publication_ledger(self):
        from contextlib import nullcontext
        from lib.maintenance import _run
        path = self.client.config_path.with_name('request.json')
        path.write_text('{}')
        path.chmod(0o600)
        args = SimpleNamespace(operation='monitor', mode='apply', request=path)
        with patch('lib.maintenance.Multica', return_value=self.client), \
                patch('lib.maintenance.in_task_context', return_value=False), \
                patch('lib.maintenance.admin_publication', return_value=nullcontext(None)), \
                self.assertRaisesRegex(CommandError, '共享'):
            _run(args)
        self.assertFalse(self.writes)

    def test_intent_alone_never_adopts_a_matching_object(self):
        request = self.approved_request()
        journal = Mock(saved=None)
        def lost(_):
            raise TimeoutError()
        self.change_after_write('create', lost)
        with self.assertRaises(TimeoutError):
            self.publish(request, journal)
        journal.saved = journal.reserve.call_args.args[0]
        self.assertNotIn('receipt_digest', journal.saved)
        with self.assertRaisesRegex(CommandError, '原生回执'):
            self.publish(request, journal)
        self.assertEqual(len(self.writes), 1)
        journal.finish.assert_not_called()

    def test_exit_after_reservation_never_sends_on_reentry(self):
        request = self.approved_request()
        journal = Mock(saved=None)
        journal.reserve.side_effect = SystemExit
        with self.assertRaises(SystemExit):
            self.publish(request, journal)
        journal.saved = journal.reserve.call_args.args[0]
        with self.assertRaisesRegex(CommandError, '原生回执'):
            self.publish(request, journal)
        self.assertFalse(self.writes)
        journal.finish.assert_not_called()

    def test_only_paired_receipts_can_complete_after_interruption(self):
        for op in ('create', 'schedule'):
            request = self.approved_request()
            journal = Mock(saved=None)
            journal.reserve.side_effect = [None, SystemExit]
            with self.assertRaises(SystemExit):
                self.publish(request, journal)
            journal.saved = journal.reserve.call_args.args[0]
            self.assertEqual(journal.saved['action'], op)
            self.assertNotIn('scope', journal.saved)
            with patch.dict(journal.saved, receipt_digest='bad'), self.assertRaises(CommandError):
                self.publish(request, journal)
            with patch.dict(self.rows[-1], id='replacement'), self.assertRaises(CommandError):
                self.publish(request, journal)
            journal.finish.assert_not_called()
            result = self.publish(request, journal)
            self.assertEqual(result['after'], self.publish(request, journal)['after'])
        self.assertEqual(self.writes, [('autopilot', 'create'), ('autopilot', 'trigger-add')])

    def prepare_replay(self):
        self.apply()
        self.apply()
        pilot = self.request['pilot']
        operation = engine['digest'](['w', 'p', pilot, 'in_review', 'entry'])
        batch, replay = 'a' * 32, 'b' * 32
        self.receipt = dict(root='c', comment='c', revision=1, run='r', owner='lead', batch=batch,
                            replay_batch=replay, replay_comment='proof', operation=operation, replay_count=0,
                            evidence='e')
        self.request.update(phase='workspace', pilot_receipt=self.receipt)
        self.run = dict(trigger_comment_id='c', delivered_comment_ids=['c'], id='r', issue_id=pilot,
                        agent_id='lead', status='completed',
                        workspace_id='w', created_at='2026-01-02T01:00:01Z', completed_at='2026-01-02T01:10:00Z')
        self.comment = dict(author_id='m', author_type='agent', id='c', issue_id=pilot,
                            content=batch + ' ' + operation, revision=1, reply_count=1,
                            created_at='2026-01-02T01:00:00Z')
        self.report = dict(self.comment, id='proof', reply_count=0, parent_id='c',
                           content=f'Kit replay {operation} {batch} {replay} r 0',
                           created_at='2026-01-02T01:11:00Z')
        self.api.runs = [self.run]
        self.api.comments = [self.comment]
        self.replies = [self.report]

    def test_expand_requires_readback_of_manager_handoff(self):
        self.prepare_replay()
        expanded = review_plan(self.client, self.request)
        self.assertEqual(expanded['action'], 'expand')
        self.assertIsNone(expanded['scope']['only'])
        self.assertEqual(expanded['scope']['pilot_sources'], [])
        for obj, change in ((self.comment, dict(author_id='other')), (self.receipt, dict(replay_count=1)),
                            (self.report, dict(revision=2)), (self.report, dict(created_at=START)),
                            (self.receipt, dict(replay_comment='absent')), (self.run, dict(attempt=2)),
                            (self.api.flow['steps'][1], dict(instructions='changed'))):
            with self.subTest(change=change), patch.dict(obj, change), self.assertRaises(CommandError):
                self.apply()
        self.assertEqual(len(self.writes), 2)
        self.assertEqual(self.apply()['after']['action'], 'verified')

    def test_expansion_preserves_all_protected_issues(self):
        excluded = sorted(str(uuid4()) for _ in range(5))
        self.request['excluded'] = excluded
        pilot = review_plan(self.client, self.request)['scope']
        self.assertEqual(pilot['only'], self.request['pilot'])
        self.prepare_replay()
        for changed in (excluded[:2], excluded + [str(uuid4())]):
            with patch.dict(self.request, excluded=changed), self.assertRaisesRegex(CommandError, '重评指令漂移'):
                self.apply()
        self.assertEqual(len(self.writes), 2)
        workspace = self.apply()['after']['scope']
        self.assertIsNone(workspace['only'])
        for scope in (pilot, workspace):
            self.assertEqual(scope['excluded'], excluded)
            for stage in engine['STAGES']:
                card = dict(self.api.card, status=stage)
                self.assertTrue(engine['eligible'](card, scope))
                for uid in excluded:
                    self.assertFalse(engine['eligible'](dict(card, id=uid), scope))

    def test_wrong_owner_or_replaced_binding_never_expands(self):
        self.prepare_replay()
        self.run['agent_id'] = self.receipt['owner'] = 'other'
        with self.assertRaises(CommandError):
            self.apply()
        self.api.card['assignee_id'] = self.api.project['lead_id'] = 'other'
        with self.assertRaises(CommandError):
            self.apply()
        self.assertEqual(len(self.writes), 2)

    def test_second_handoff_or_indirect_retry_blocks_expand(self):
        self.prepare_replay()
        self.api.comments.append(dict(self.comment, id='extra', reply_count=0))
        self.api.runs.append(dict(self.run, id='r2', trigger_comment_id='extra'))
        with self.assertRaises(CommandError):
            self.apply()
        self.api.comments.pop()
        self.api.runs[-1].update(trigger_comment_id=None, delivered_comment_ids=[], attribution=dict(rerun_of_task_id='r'))
        with self.assertRaises(CommandError):
            self.apply()
        self.assertEqual(len(self.writes), 2)

    def test_delivery_outside_trigger_blocks_expand(self):
        self.prepare_replay()
        other = dict(self.run, id='second', trigger_comment_id='outside', delivered_comment_ids=['outside'])
        self.api.runs.append(other)
        for fields in (dict(delivered_comment_ids=['c']), dict(delivered_comment_ids=['outside', 'c']),
                       dict(delivered_comment_ids=['proof']), dict(supplement_comment_ids=['c']),
                       dict(coalesced_comment_ids=['c']), dict(delivered_comment_ids=None)):
            with self.subTest(fields=fields), patch.dict(other, fields), self.assertRaises(CommandError):
                self.apply()
        self.assertEqual(len(self.writes), 2)
        self.assertEqual(self.apply()['after']['action'], 'verified')

    def test_original_delivery_must_match_one_handoff(self):
        self.prepare_replay()
        for value in ([], ['another'], ['c', 'c'], ['c', 'proof'], 'c', None):
            with self.subTest(value=value), patch.dict(self.run, delivered_comment_ids=value), self.assertRaises(CommandError):
                self.apply()
        del self.run['delivered_comment_ids']
        with self.assertRaises(CommandError):
            self.apply()
        self.assertEqual(len(self.writes), 2)

    def test_stage_reentry_requires_original_anchor(self):
        self.prepare_replay()
        self.api.history += [dict(id='again', action='status_changed', created_at='2026-01-01T23:00:00Z',
                                  details={'from': 'in_progress', 'to': 'in_review'})]
        with self.assertRaises(CommandError):
            self.apply()

    def test_existing_concurrency_is_preserved(self):
        roles = agent_configs('codex')
        self.client.for_runtime.return_value.runtime_skills.return_value = []
        self.client.side_effect = None
        self.client.return_value = []
        for key in ('feitato-verifier', 'multica-requirements-manager'):
            role = dict(roles[key], mcp_servers=[])
            item = SimpleNamespace(selected=True, current=dict(max_concurrent_tasks=4))
            prepared = prepare_agents(self.client, {key: role}, {key: item}, set(), {key: 'host'})
            self.assertNotIn('--max-concurrent-tasks', prepared[key][1])
            item.current = None
            prepared = prepare_agents(self.client, {key: role}, {key: item}, set(), {key: 'host'})
            self.assertIn('--max-concurrent-tasks', prepared[key][1])
