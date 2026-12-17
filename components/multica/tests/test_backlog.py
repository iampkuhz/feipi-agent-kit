"""经 workbench 验证扫描、分页和跨进程记录。"""
from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID


ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).with_name('fixtures') / 'backlog_cli.py'
WORKSPACE, PROJECT, WORKFLOW, ANALYST = (str(UUID(int=number)) for number in range(1, 5))
MARKER = 'test.scan'
WRITE_GATE = 'conditional_transition_unverified'
AT = '2026-12-14T15:59:59Z'


def issue(number, **overrides):
    row = {
        'id': str(UUID(int=1000 + number)), 'identifier': f'TEST-{number}', 'workspace_id': WORKSPACE,
        'project_id': PROJECT, 'status': 'backlog', 'title': f'测试工单 {number}', 'description': '复验内容',
        'assignee_id': None, 'start_date': None, 'due_date': None, 'stage': None, 'parent_issue_id': None,
        'blocked_by': [], 'blocked_count': 0,
        'metadata': {MARKER: True, 'kit.backlog.approved': True, 'kit.backlog.rule': 'review',
                     'kit.backlog.source': 'fixtures', 'kit.backlog.evidence': 'v1'},
    }
    row.update(overrides)
    return row


class BacklogTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='kit-backlog-test-')
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.config = self.directory / 'project.json'
        self.calls = self.directory / 'calls.jsonl'
        self.state = self.directory / 'backlog.sqlite3'
        self.fixture_file = self.directory / 'fixture.json'
        cli = self.directory / 'multica'
        shutil.copyfile(FIXTURE, cli)
        cli.chmod(0o700)
        self.env = dict(os.environ, MULTICA_CLI_PATH=str(cli), BACKLOG_TEST_FIXTURE=str(self.fixture_file),
                        BACKLOG_TEST_CALLS=str(self.calls))
        sample = ROOT / 'components/multica/backlog/project.example.json'
        self.settings = json.loads(sample.read_text(encoding='utf-8'))
        self.assertFalse(self.settings['enabled'])
        self.assertEqual(self.settings['rules'], {})
        self.settings.update(workspace_id=WORKSPACE, project_id=PROJECT, workflow_id=WORKFLOW,
                             analyst_id=ANALYST, owner='项目负责人', marker_key=MARKER,
                             rules={'review': {'source': 'fixtures', 'evidence': 'v1'}})
        self.fixture = {
            'workspace_id': WORKSPACE, 'project_id': PROJECT, 'marker_key': MARKER,
            'issues': [], 'active': {},
            'workflow': {
                'project_id': PROJECT, 'uses_default': False,
                'workflow': {'id': WORKFLOW, 'workspace_id': WORKSPACE, 'steps': [
                    {'status_key': 'backlog', 'handler': {'type': 'none'}},
                    {'status_key': 'todo', 'handler': {'type': 'agent', 'id': ANALYST}},
                ]},
            },
        }

    def save(self):
        self.config.write_text(json.dumps(self.settings), encoding='utf-8')
        self.fixture_file.write_text(json.dumps(self.fixture), encoding='utf-8')

    def command(self, action, *args):
        return [str(ROOT / 'workbench'), 'multica', 'backlog', action, '--config', str(self.config), *args]

    def cli(self, action, *args, status=0):
        result = subprocess.run(self.command(action, *args), env=self.env, timeout=40,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, status, result.stderr)
        return json.loads(result.stdout) if status == 0 else result.stderr

    def scan(self, at=AT, status=0):
        self.save()
        return self.cli('scan', '--at', at, status=status)

    def receipt_probe(self):
        card = issue(1, status='todo', revision=2)
        self.fixture['issues'] = [card]
        intent = {'issue_id': card['id'], 'marker': 'operation-123', 'version': 'a' * 64,
                  'expected_revision': 1, 'prepared_at': AT}
        run = {'id': str(UUID(int=301)), 'workspace_id': WORKSPACE, 'issue_id': card['id'],
               'agent_id': ANALYST, 'kind': 'direct', 'attempt': 1, 'status': 'completed',
               'created_at': '2026-12-14T16:00:00Z', 'handoff_note': intent['marker'],
               'attribution': {'precise': True, 'evidence': {'kind': 'issue_assignment', 'ref_id': card['id']}}}
        transition = {'id': str(UUID(int=302)), 'action': 'status_changed',
                      'details': {'from': 'backlog', 'to': 'todo', 'handoff_run': 'true',
                                  'handoff_to_id': ANALYST}}
        self.fixture['timeline'] = {card['id']: [transition]}
        self.fixture['runs'] = {card['id']: [run]}
        return card, intent, run

    def intent_args(self, intent):
        self.save()
        path = self.directory / 'intent.json'
        path.write_text(json.dumps(intent), encoding='utf-8')
        return '--intent', str(path)

    def enable_dispatch(self, mode):
        self.settings.update(enabled=True, dispatch_enabled=True, cli_profile='backlog-sandbox')
        self.fixture.update(profile='backlog-sandbox', dispatch=mode, issues=[issue(1, revision=1)])

    def submissions(self):
        log = self.directory / 'submissions.jsonl'
        return [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]

    def test_named_profile_for_scanning_and_manual_reconciliation(self):
        self.settings.update(enabled=True, cli_profile='review-profile')
        self.fixture['profile'] = 'review-profile'
        _, intent, original = self.receipt_probe()
        self.assertEqual(self.scan()['status'], 'read_only')
        self.assertEqual(self.cli('reconcile', *self.intent_args(intent))['dispatch_run_id'], original['id'])

    def test_enabled_dispatch_without_native_capability_stays_read_only(self):
        self.enable_dispatch('unsupported')
        del self.fixture['dispatch']
        result = self.scan()
        self.assertEqual(result['status'], 'read_only')
        self.assertEqual(result['new_records'], {WRITE_GATE: 1})
        self.assertEqual(self.cli('records', '--attempts'), [])
        self.assertNotIn('--submit', self.calls.read_text())

    def test_legacy_ready_stays_read_only(self):
        self.enable_dispatch('success')
        self.fixture['legacy_ready'] = True
        self.assertEqual(self.scan()['new_records'], {WRITE_GATE: 1})
        self.assertNotIn('--submit', self.calls.read_text())

    def test_denied_admission_does_not_submit(self):
        self.enable_dispatch('success')
        for snapshot, reason in [
            ({'runtime_capacity': {'limit': 3, 'occupied': 3}}, 'runtime_capacity_full'),
            ({'agent_capacity': {'limit': 3, 'occupied': 3}}, 'agent_capacity_full'),
            ({'runtime_online': False}, 'runtime_unavailable'),
            ({'write_domain_busy': True}, 'write_domain_busy'),
            ({'effective_wakeup': True}, 'effective_wakeup'),
            ({'active_work': True}, 'active_run'),
            ({'agent_capacity': {'limit': True, 'occupied': 0}}, 'capacity_unavailable'),
            ({'revision': 2}, 'qualification_changed'),
        ]:
            with self.subTest(reason=reason):
                self.fixture['admission'] = snapshot
                scan = self.scan()
                self.assertEqual(scan['new_attempts'], 0)
                self.assertEqual(scan['new_records'], {reason: 1})
        self.assertEqual(self.cli('records', '--attempts'), [])
        self.assertNotIn('--submit', self.calls.read_text())

    def test_other_comment_thread_blocks_the_whole_card(self):
        self.enable_dispatch('success')
        card, = self.fixture['issues']
        self.fixture['active'][card['id']] = [
            {'id': str(UUID(int=111)), 'kind': 'comment', 'status': 'queued', 'thread_id': 'other-thread'},
        ]
        self.assertEqual(self.scan()['new_records'], {'active_run': 1})
        self.assertNotIn('--submit', self.calls.read_text())

    def test_inconsistent_dependencies_do_not_submit(self):
        self.enable_dispatch('success')
        dependency = {'id': issue(2)['id'], 'status': 'todo', 'closed': False, 'via': 'direct'}
        for details, count, unresolved in [
            ([dependency], 0, [dependency['id']]),
            ([], 1, []),
            ([dict(dependency, closed='false')], 0, None),
        ]:
            with self.subTest(details=details, count=count):
                self.fixture['issues'][0].update(blocked_by=details, blocked_count=count)
                scan = self.scan()
                self.assertEqual(scan['new_records'], {'dependency_snapshot_inconsistent': 1})
                self.assertEqual(scan['new_attempts'], 0)
                self.assertIn(unresolved, [row['evidence']['unresolved_dependency_ids']
                                           for row in self.cli('records')])
        self.assertNotIn('--submit', self.calls.read_text())

    def test_changes_after_admission_read_are_denied_at_submit(self):
        self.enable_dispatch('success')
        self.fixture['shared_admission_db'] = str(self.directory / 'platform.sqlite3')
        card, = self.fixture['issues']
        self.fixture['submit_issue'] = {'metadata': dict(card['metadata'], **{'kit.backlog.approved': False})}
        self.assertEqual(self.scan()['new_records'], {'qualification_changed': 1})
        self.fixture['submit_issue'] = {
            'blocked_by': [{'id': issue(2)['id'], 'status': 'todo', 'closed': False, 'via': 'direct'}],
            'blocked_count': 1,
        }
        self.assertEqual(self.scan()['new_records'], {'dependencies_pending': 1})
        del self.fixture['submit_issue']
        for change, reason in [
            ({'effective_wakeup': True}, 'effective_wakeup'),
            ({'active_work': True}, 'active_run'),
            ({'runtime_id': str(UUID(int=14))}, 'runtime_changed'),
        ]:
            with self.subTest(reason=reason):
                self.fixture['submit_admission'] = change
                self.assertEqual(self.scan()['new_records'], {reason: 1})
        with closing(sqlite3.connect(self.fixture['shared_admission_db'])) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM runs').fetchone()[0], 0)
        self.assertEqual(self.cli('records', '--attempts'), [])

    def test_lost_reply_reconciles_after_restart_and_todo(self):
        self.enable_dispatch('lost')
        self.assertEqual(self.scan()['new_attempts'], 1)
        pending, = self.cli('records', '--attempts')
        self.assertEqual(pending['status'], 'pending')
        receipt_path = self.directory / 'native-receipt.json'
        receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
        receipt['protocol'] = 'kit-backlog-take-v1'
        receipt_path.write_text(json.dumps(receipt), encoding='utf-8')
        with closing(sqlite3.connect(self.state)) as db, db:
            db.execute('ALTER TABLE dispatch_attempts DROP COLUMN runtime_id')
        self.fixture['legacy_ready'] = True
        self.fixture['admission'] = {'runtime_id': str(UUID(int=19))}
        self.fixture['issues'][0]['status'] = 'todo'
        self.assertEqual(self.scan()['new_attempts'], 0)
        confirmed, = self.cli('records', '--attempts')
        self.assertEqual(confirmed['status'], 'dispatched')
        self.assertEqual(confirmed['run_id'], '00000000-0000-0000-0000-000000000081')
        self.assertEqual(confirmed['marker'], pending['marker'])
        self.assertIsNone(confirmed['runtime_id'])
        self.assertEqual(len(self.submissions()), 1)

    def test_absent_receipt_replays_original_intent_after_restart(self):
        self.enable_dispatch('presend')
        self.fixture['receipt_missing'] = True
        self.assertEqual(self.scan()['new_attempts'], 1)
        pending, = self.cli('records', '--attempts')
        self.assertEqual(pending['status'], 'pending')
        self.fixture['dispatch'] = 'success'
        result = self.scan('2026-12-14T16:15:00Z')
        row, = self.cli('records', '--attempts')
        self.assertEqual((row['status'], row['attempt'], row['marker']), ('dispatched', 1, pending['marker']))
        self.assertEqual((result['new_attempts'], result['new_replays']), (0, 1))
        first, replay = self.submissions()
        self.assertEqual(first, replay)
        calls = [json.loads(line) for line in self.calls.read_text(encoding='utf-8').splitlines()]
        self.assertEqual([args[-1] for args in calls if '--submit' in args], [str(UUID(int=9))] * 2)
        self.assertEqual(row['runtime_id'], pending['runtime_id'])

    def test_replay_waits_for_original_runtime_after_rebinding(self):
        self.enable_dispatch('presend')
        self.fixture['receipt_missing'] = True
        self.scan()
        original, = self.cli('records', '--attempts')
        original_runtime, replacement_runtime = str(UUID(int=9)), str(UUID(int=19))
        platform = self.directory / 'platform.sqlite3'
        self.fixture.update(dispatch='success', shared_admission_db=str(platform),
                            admission={'runtime_id': replacement_runtime})

        after_rebind = self.scan()
        pending, = self.cli('records', '--attempts')
        self.assertEqual((after_rebind['new_attempts'], after_rebind['new_replays']), (0, 0))
        self.assertEqual((pending['marker'], pending['runtime_id'], pending['status'], pending['reason'],
                          pending['replay_used']),
                         (original['marker'], original_runtime, 'pending', 'runtime_changed', 0))
        self.assertEqual(len(self.submissions()), 1)
        denied, = self.cli('records')
        self.assertEqual(denied['evidence']['expected_runtime_id'], original_runtime)
        self.assertEqual(denied['evidence']['runtime_id'], replacement_runtime)
        with closing(sqlite3.connect(platform)) as db:
            self.assertEqual(db.execute('SELECT runtime_id FROM runs').fetchall(), [])

        self.fixture['admission']['runtime_id'] = original_runtime
        self.assertEqual(self.scan()['new_replays'], 1)
        with closing(sqlite3.connect(platform)) as db:
            self.assertEqual(db.execute('SELECT runtime_id, marker FROM runs').fetchall(),
                             [(original_runtime, original['marker'])])

    def test_legacy_pending_claim_without_runtime_is_receipt_only(self):
        self.enable_dispatch('presend')
        self.fixture['receipt_missing'] = True
        self.scan()
        original, = self.cli('records', '--attempts')
        with closing(sqlite3.connect(self.state)) as db, db:
            db.execute('ALTER TABLE dispatch_attempts DROP COLUMN runtime_id')
        self.fixture['dispatch'] = 'success'
        after_migration = self.scan()
        pending, = self.cli('records', '--attempts')
        self.assertEqual((after_migration['new_attempts'], after_migration['new_replays']), (0, 0))
        self.assertEqual((pending['marker'], pending['runtime_id'], pending['status'], pending['reason'],
                          pending['replay_used']),
                         (original['marker'], None, 'pending', 'original_runtime_unavailable', 0))
        self.assertEqual(len(self.submissions()), 1)

    def test_missing_receipt_waits_for_capacity_without_spending_replay(self):
        self.enable_dispatch('presend')
        self.fixture['receipt_missing'] = True
        self.scan()
        self.fixture.update(dispatch='success', admission={'runtime_capacity': {'limit': 1, 'occupied': 1}})
        self.assertEqual(self.scan()['new_records'], {'runtime_capacity_full': 1})
        pending, = self.cli('records', '--attempts')
        self.assertEqual((pending['status'], pending['replay_used']), ('pending', 0))
        self.fixture['admission']['runtime_capacity']['occupied'] = 0
        self.assertEqual(self.scan()['new_replays'], 1)
        first, replay = self.submissions()
        self.assertEqual(first, replay)

    def test_parallel_replay_is_spent_once_even_if_reply_is_unknown(self):
        self.enable_dispatch('presend')
        self.fixture['receipt_missing'] = True
        self.assertEqual(self.scan()['new_attempts'], 1)
        command = self.command('scan', '--at', '2026-12-14T16:15:00Z')
        with subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True) as first:
            with subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True) as second:
                results = []
                for process in (first, second):
                    output, error = process.communicate(timeout=20)
                    self.assertEqual(process.returncode, 0, error)
                    results.append(json.loads(output))
        self.assertEqual(sum(result['new_replays'] for result in results), 1)
        self.assertEqual(self.scan('2026-12-14T17:15:00Z')['new_replays'], 0)
        row, = self.cli('records', '--attempts')
        self.assertEqual((row['attempt'], row['status'], row['reason']), (1, 'pending', 'replay_limit_reached'))
        first, replay = self.submissions()
        self.assertEqual(first, replay)

    def test_repeat_eligibility_checks_before_replay(self):
        self.enable_dispatch('presend')
        self.fixture['receipt_missing'] = True
        self.scan()
        original = self.fixture['issues'][0]
        self.fixture['dispatch'] = 'success'
        for changes in [
            {'revision': 2},
            {'status': 'todo'},
            {'metadata': dict(original['metadata'], **{'kit.backlog.approved': False})},
            {'blocked_count': 1},
        ]:
            with self.subTest(changes=changes):
                self.fixture['issues'] = [dict(original, **changes)]
                self.assertEqual(self.scan()['new_replays'], 0)
        self.fixture['issues'] = [original]
        self.fixture['fail_runs'] = original['id']
        self.assertEqual(self.scan()['new_replays'], 0)
        row, = self.cli('records', '--attempts')
        self.assertEqual((row['status'], row['reason'], row['replay_used']), ('pending', 'read_unavailable', 0))
        self.assertEqual(len(self.submissions()), 1)

    def test_legacy_pending_claim_without_saved_payload_is_receipt_only(self):
        self.enable_dispatch('presend')
        self.fixture['receipt_missing'] = True
        self.scan()
        with closing(sqlite3.connect(self.state)) as db, db:
            db.execute('ALTER TABLE dispatch_attempts DROP COLUMN intent_json')
            db.execute('ALTER TABLE dispatch_attempts DROP COLUMN replay_used')
        self.fixture['dispatch'] = 'success'
        self.assertEqual(self.scan()['new_replays'], 0)
        row, = self.cli('records', '--attempts')
        self.assertEqual((row['status'], row['reason']), ('pending', 'original_intent_unavailable'))
        self.assertEqual(len(self.submissions()), 1)

    def test_mixed_batch_limit_covers_read_only_and_dispatch(self):
        self.enable_dispatch('success')
        self.fixture['issues'] = [issue(number, revision=1) for number in range(1, 7)]
        self.fixture['unavailable'] = [self.fixture['issues'][0]['id']]
        first = self.scan()
        second = self.scan()
        self.assertEqual((first['new_candidates'], first['new_attempts']), (1, 4))
        self.assertEqual((second['new_candidates'], second['new_attempts']), (0, 1))

    def test_replay_uses_a_batch_slot(self):
        self.enable_dispatch('presend')
        self.fixture['receipt_missing'] = True
        self.scan()
        self.settings['batch_limit'] = 2
        self.fixture['issues'].extend(issue(number, revision=1) for number in (2, 3))
        self.fixture['dispatch'] = 'success'
        result = self.scan()
        self.assertEqual((result['new_replays'], result['new_attempts']), (1, 1))
        self.assertEqual(self.scan()['new_attempts'], 1)

    def test_parallel_scans_claim_one_attempt(self):
        self.enable_dispatch('success')
        self.save()
        command = self.command('scan', '--at', AT)
        with subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True) as first:
            with subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True) as second:
                attempts = []
                for process in (first, second):
                    output, error = process.communicate(timeout=20)
                    self.assertEqual(process.returncode, 0, error)
                    attempts.append(json.loads(output)['new_attempts'])
        self.assertEqual(sum(attempts), 1)
        row, = self.cli('records', '--attempts')
        self.assertEqual(row['status'], 'dispatched')
        self.assertEqual(self.calls.read_text().count('--submit'), 1)

    def test_cross_project_capacity_is_consumed_atomically_and_reopens(self):
        for bottleneck in ('agent', 'runtime', 'write_domain'):
            with self.subTest(bottleneck=bottleneck):
                self.assert_shared_admission(bottleneck)

    def assert_shared_admission(self, bottleneck):
        projects = [BacklogTest(), BacklogTest()]
        for project in projects:
            project.setUp()
            self.addCleanup(project.doCleanups)
        shared = self.directory / f'{bottleneck}.sqlite3'
        barrier = self.directory / f'{bottleneck}-ready'
        barrier.mkdir()
        runtime_limit = 1 if bottleneck == 'runtime' else 8
        agent_limit = 1 if bottleneck == 'agent' else 8
        for number, project in enumerate(projects, 1):
            project_id = str(UUID(int=20 + number))
            analyst = str(UUID(int=30 + number)) if bottleneck == 'runtime' else ANALYST
            project.enable_dispatch('success')
            project.settings.update(project_id=project_id, analyst_id=analyst, batch_limit=2)
            project.fixture.update(
                project_id=project_id, issues=[issue(number, project_id=project_id, revision=1)],
                shared_admission_db=str(shared), admission_barrier=str(barrier),
                admission={'agent_capacity': {'limit': agent_limit, 'occupied': 0},
                           'runtime_capacity': {'limit': runtime_limit, 'occupied': 0}},
            )
            if bottleneck == 'write_domain':
                project.fixture['write_domain'] = 'shared-checkout' if number == 1 else 'shared-checkout/package'
            project.fixture['workflow']['project_id'] = project_id
            project.fixture['workflow']['workflow']['steps'][1]['handler']['id'] = analyst
            project.save()
        commands = [project.command('scan', '--at', AT) for project in projects]
        with subprocess.Popen(commands[0], env=projects[0].env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as first:
            with subprocess.Popen(commands[1], env=projects[1].env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) as second:
                for process in (first, second):
                    output, error = process.communicate(timeout=25)
                    self.assertEqual(process.returncode, 0, error or output)
        with closing(sqlite3.connect(shared)) as db, db:
            winners = db.execute('SELECT issue_id FROM runs').fetchall()
            self.assertEqual(len(winners), 1, '两个独立状态库共用的执行资源只余一个名额')
            db.execute('UPDATE runs SET active=0')
        loser = next(project for project in projects if project.fixture['issues'][0]['id'] != winners[0][0])
        target_id = loser.fixture['issues'][0]['id']
        issue_read = subprocess.check_output([
            loser.env['MULTICA_CLI_PATH'], '--profile', 'backlog-sandbox', '--workspace-id', WORKSPACE,
            'issue', 'get', target_id, '--output', 'json',
        ], env=loser.env, text=True)
        self.assertEqual(json.loads(issue_read)['status'], 'backlog')
        denied, = loser.cli('records')
        reason = 'write_domain_busy' if bottleneck == 'write_domain' else bottleneck + '_capacity_full'
        self.assertEqual(denied['reason'], reason)
        self.assertEqual(denied['evidence']['admission_stage'], 'submit')
        self.assertEqual(loser.cli('records', '--attempts'), [])
        self.assertEqual(loser.scan()['new_attempts'], 1)
        with closing(sqlite3.connect(shared)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM runs').fetchone()[0], 2)

    def test_unknown_receipt_does_not_retry_and_disabling_stops_reads(self):
        self.enable_dispatch('unknown')
        self.assertEqual(self.scan()['new_attempts'], 1)
        self.assertEqual(self.scan('2026-12-15T16:00:00Z')['new_attempts'], 0)
        pending, = self.cli('records', '--attempts')
        self.assertEqual(pending['status'], 'pending')
        calls = self.calls.read_text()
        self.settings['enabled'] = False
        self.assertEqual(self.scan(), {'status': 'disabled'})
        self.assertEqual(self.cli('records', '--attempts'), [pending])
        self.assertEqual(self.calls.read_text(), calls)

    def test_unverified_submit_receipt_preserves_claim_and_key(self):
        run_id = str(UUID(int=111))
        for reply in [
            {'issue_id': issue(2)['id'], 'marker': 'another-operation'},
            {'reason': None},
            {'run_id': run_id},
            {'result': 'rejected', 'reason': 'qualification_changed', 'issue_id': None},
            {'result': 'not_admitted', 'reason': 'runtime_changed', 'run_id': run_id},
            {'result': 'dispatched', 'reason': 'qualification_changed', 'run_id': run_id},
        ]:
            with self.subTest(reply=reply):
                probe = BacklogTest()
                probe.setUp()
                self.addCleanup(probe.doCleanups)
                probe.enable_dispatch('retry')
                probe.fixture['receipt_override'] = {'--submit': reply}
                self.assertEqual(probe.scan()['new_attempts'], 1)
                scan = probe.scan('2026-12-14T16:15:00Z')
                self.assertEqual((scan['new_attempts'], scan['new_replays']), (0, 0))
                pending, = probe.cli('records', '--attempts')
                self.assertEqual((pending['status'], pending['reason']), ('pending', 'receipt_unverified'))
                self.assertIsNone(pending['next_attempt_at'])
                self.assertEqual(pending['replay_used'], 0)
                self.assertEqual([row['marker'] for row in probe.submissions()], [pending['marker']])

    def test_unverified_missing_receipt_does_not_spend_same_key_replay(self):
        self.enable_dispatch('presend')
        self.assertEqual(self.scan()['new_attempts'], 1)
        self.fixture['receipt_missing'] = True
        self.fixture['dispatch'] = 'success'
        for reply in [
            {'marker': 'another-operation'},
            {'run_id': str(UUID(int=111))},
            {'protocol': 'kit-backlog-take-v1'},
        ]:
            with self.subTest(reply=reply):
                self.fixture['receipt_override'] = {'--marker': reply}
                self.assertEqual(self.scan()['new_replays'], 0)
        pending, = self.cli('records', '--attempts')
        self.assertEqual((pending['status'], pending['replay_used']), ('pending', 0))
        del self.fixture['receipt_override']
        self.assertEqual(self.scan()['new_replays'], 1)
        self.assertEqual([row['marker'] for row in self.submissions()], [pending['marker']] * 2)

    def test_legacy_retry_without_correlation_stays_pending(self):
        self.enable_dispatch('retry')
        self.assertEqual(self.scan('2026-12-14T16:00:00Z')['new_attempts'], 1)
        with closing(sqlite3.connect(self.state)) as db, db:
            db.execute('ALTER TABLE dispatch_attempts DROP COLUMN receipt_verified')
        self.fixture['dispatch'] = 'success'
        self.assertEqual(self.scan('2026-12-14T16:15:00Z')['new_attempts'], 0)
        pending, = self.cli('records', '--attempts')
        self.assertEqual((pending['status'], pending['reason']), ('pending', 'receipt_unverified'))
        self.assertIsNone(pending['next_attempt_at'])
        self.assertEqual([row['marker'] for row in self.submissions()], [pending['marker']])

    def test_confirmed_failures_stop_after_three_attempts(self):
        self.enable_dispatch('retry')
        for instant, count in [
            ('2026-12-14T16:00:00Z', 1), ('2026-12-14T16:14:59Z', 0),
            ('2026-12-14T16:15:00Z', 1), ('2026-12-14T17:14:59Z', 0),
            ('2026-12-14T17:15:00Z', 1), ('2026-12-15T17:15:00Z', 0),
        ]:
            self.assertEqual(self.scan(instant)['new_attempts'], count, instant)
        rows = self.cli('records', '--attempts')
        self.assertEqual([row['status'] for row in rows], ['retry_due', 'retry_due', 'exhausted'])
        self.assertEqual(len({row['marker'] for row in rows}), 3)

    def test_confirmed_failure_can_succeed_once_on_due_scan(self):
        self.enable_dispatch('retry')
        self.assertEqual(self.scan('2026-12-14T16:00:00Z')['new_attempts'], 1)
        self.fixture['dispatch'] = 'success'
        self.assertEqual(self.scan('2026-12-14T16:14:59Z')['new_attempts'], 0)
        self.assertEqual(self.scan('2026-12-14T16:15:00Z')['new_attempts'], 1)
        self.assertEqual(self.scan('2026-12-14T16:30:00Z')['new_attempts'], 0)
        rows = self.cli('records', '--attempts')
        self.assertEqual([row['status'] for row in rows], ['retry_due', 'dispatched'])

    def test_reconcile_recovers_original_run_after_read_failure_and_restart(self):
        card, intent, original = self.receipt_probe()
        self.fixture['fail_runs'] = card['id']
        first = self.cli('reconcile', *self.intent_args(intent))
        self.assertEqual(first['status'], 'read_unavailable')
        self.assertIsNone(first['dispatch_run_id'])
        self.assertEqual(self.cli('records', '--receipts'), [first])
        self.assertEqual(self.cli('records'), [])

        del self.fixture['fail_runs']
        others = [
            dict(original, id=str(UUID(int=410)), attempt=2),
            dict(original, id=str(UUID(int=411)), rerun_of_task_id=original['id']),
            dict(original, id=str(UUID(int=412)), handoff_note='prefix-' + intent['marker']),
            dict(original, id=str(UUID(int=413)), kind='comment'),
            dict(original, id=str(UUID(int=414)), agent_id=WORKFLOW),
            dict(original, id=str(UUID(int=415)), issue_id=issue(2)['id']),
            dict(original, id=str(UUID(int=416)), created_at='2026-12-14T14:00:00Z'),
            dict(original, id=str(UUID(int=417)), attribution={
                'precise': True, 'evidence': {'kind': 'issue_wakeup', 'ref_id': card['id']}}),
        ]
        self.fixture['runs'][card['id']] = [*others, original]
        result = self.cli('reconcile', *self.intent_args(intent))
        self.assertEqual(result['status'], 'run_confirmed')
        self.assertEqual(result['dispatch_run_id'], original['id'])
        self.assertEqual(result['recorded_at'], first['recorded_at'])
        self.assertEqual(result['version'], intent['version'])
        self.assertEqual(result['expected_revision'], 1)
        calls = self.calls.read_text()
        self.assertEqual(self.cli('reconcile', *self.intent_args(intent)), result)
        self.assertEqual(self.calls.read_text(), calls)
        self.assertEqual(self.cli('records', '--receipts'), [result])
        self.assertIn('已绑定', self.cli('reconcile', *self.intent_args(dict(intent, version='b' * 64)), status=1))

    def test_reconcile_does_not_infer_rejection_or_dispatch_from_card_state(self):
        card, intent, original = self.receipt_probe()
        card.update(status='backlog', revision=1)
        timeline = self.fixture.pop('timeline')
        self.fixture['runs'][card['id']] = []
        unknown = self.cli('reconcile', *self.intent_args(intent))
        self.assertEqual(unknown['status'], 'outcome_unknown')
        self.assertEqual(self.cli('reconcile', *self.intent_args(intent)), unknown)
        card['revision'] = 2
        changed = self.cli('reconcile', *self.intent_args(intent))
        self.assertEqual(changed['status'], 'issue_changed')
        card['status'] = 'todo'
        todo = self.cli('reconcile', *self.intent_args(intent))
        self.assertEqual(todo['status'], 'todo_without_confirmed_run')
        self.fixture['timeline'] = timeline
        self.fixture['runs'][card['id']] = [original, dict(original, id=str(UUID(int=501)))]
        ambiguous = self.cli('reconcile', *self.intent_args(intent))
        self.assertEqual(ambiguous['status'], 'ambiguous')
        self.assertIsNone(ambiguous['dispatch_run_id'])
        self.assertEqual(self.cli('records', '--receipts'), [ambiguous])

    def test_reconcile_stops_after_project_change(self):
        card, intent, _ = self.receipt_probe()
        card['project_id'] = str(UUID(int=90))
        result = self.cli('reconcile', *self.intent_args(intent))
        self.assertEqual(result['status'], 'scope_changed')
        self.assertIsNone(result['dispatch_run_id'])
        self.assertEqual([json.loads(line) for line in self.calls.read_text().splitlines()],
                         [['workspace', 'get'], ['issue', 'get', card['id']]])

    def test_reconcile_requires_workflow_handoff_and_converges_in_parallel(self):
        card, intent, original = self.receipt_probe()
        self.fixture['timeline'][card['id']][0]['details']['handoff_run'] = 'false'
        pending = self.cli('reconcile', *self.intent_args(intent))
        self.assertEqual(pending['status'], 'todo_without_confirmed_run')
        self.assertIsNone(pending['dispatch_run_id'])
        self.fixture['timeline'][card['id']][0]['details']['handoff_run'] = 'true'
        command = self.command('reconcile', *self.intent_args(intent))
        with subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True) as first:
            with subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True) as second:
                results = []
                for process in (first, second):
                    output, error = process.communicate(timeout=20)
                    self.assertEqual(process.returncode, 0, error)
                    results.append(json.loads(output))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0]['dispatch_run_id'], original['id'])
        self.assertEqual(self.cli('records', '--receipts'), [results[0]])

    def test_disabled_and_stop_leave_platform_and_preserve_records(self):
        self.fixture['issues'] = [issue(1)]
        self.assertEqual(self.scan(), {'status': 'disabled'})
        self.assertFalse(self.calls.exists())
        self.assertFalse(self.state.exists())
        self.settings['enabled'] = True
        self.assertEqual(self.scan()['new_candidates'], 1)
        previous = self.cli('records')
        calls = self.calls.read_text()
        self.settings['enabled'] = False
        self.assertEqual(self.scan(), {'status': 'disabled'})
        self.assertEqual(self.cli('records'), previous)
        self.assertEqual(self.calls.read_text(), calls)

    def test_qualification_and_authorization_change(self):
        marked_but_unapproved = issue(2)
        marked_but_unapproved['metadata']['kit.backlog.approved'] = False
        source_mismatch = issue(3)
        source_mismatch['metadata']['kit.backlog.source'] = 'other'
        blocker = {'id': issue(90)['id'], 'status': 'backlog', 'closed': False, 'via': 'manual'}
        active = issue(7)
        revoked = issue(8, metadata={MARKER: False})
        moved = issue(9, status='todo')
        out_of_scope = issue(10)
        self.fixture['issues'] = [
            issue(1, metadata={}), marked_but_unapproved, source_mismatch, issue(4, start_date='2026-12-15'),
            issue(5, blocked_by=[blocker], blocked_count=1), issue(6, assignee_id=ANALYST),
            active, revoked, moved, out_of_scope, issue(11),
        ]
        self.fixture['stale_list_ids'] = [revoked['id'], moved['id']]
        run = str(UUID(int=404))
        self.fixture['active'][active['id']] = [{'id': run, 'status': 'running'}]
        self.settings.update(enabled=True, issue_ids=[row['id'] for row in self.fixture['issues']
                                                      if row != out_of_scope])
        result = self.scan()
        self.assertEqual(result['new_candidates'], 1)
        records = self.cli('records')
        self.assertEqual({row['evidence']['issue']: row['reason'] for row in records}, {
            'TEST-2': 'approval_required', 'TEST-3': 'admission_required', 'TEST-4': 'parked',
            'TEST-5': 'dependencies_pending', 'TEST-6': 'assigned', 'TEST-7': 'active_run',
            'TEST-11': WRITE_GATE,
        })
        self.assertTrue(all(row['attempts'] == 0 and row['dispatch_run_id'] is None
                            and row['next_attempt_at'] is None for row in records))
        self.assertEqual(next(row['evidence']['active_run_ids'] for row in records
                              if row['reason'] == 'active_run'), [run])
        self.assertEqual(self.scan()['new_records'], {})
        self.assertEqual(self.scan('2026-12-14T16:00:00Z')['new_records'], {WRITE_GATE: 1})

    def test_default_cap_and_pagination_reach_later_cards(self):
        self.settings['enabled'] = True
        self.fixture['issues'] = [issue(index, start_date='2027-01-01') for index in range(50)]
        self.fixture['issues'] += [issue(index) for index in range(50, 57)]
        first = self.scan()
        self.assertEqual(first['new_records'], {'parked': 50, WRITE_GATE: 5})
        self.assertEqual(self.scan()['new_records'], {WRITE_GATE: 2})
        self.assertEqual(self.scan()['new_records'], {})
        self.assertEqual(len(self.cli('records')), 57)

    def test_same_effective_version_across_receipts_rule_and_reopen(self):
        self.settings['enabled'] = True
        card = issue(1)
        self.fixture['issues'] = [card]
        self.assertEqual(self.scan()['new_candidates'], 1)
        card.update(revision=2, last_activity_at='2026-12-14T16:00:00Z',
                    pinned_comments=[{'content': '普通回执'}])
        card['metadata']['poll_receipt'] = '2026-12-14T16:00:00Z'
        self.assertEqual(self.scan()['new_records'], {})
        self.settings['rules']['review']['evidence'] = 'v2'
        self.assertEqual(self.scan()['new_records'], {'admission_required': 1})
        card['metadata']['kit.backlog.evidence'] = 'v2'
        self.assertEqual(self.scan()['new_candidates'], 1)
        card['metadata']['kit.backlog.reopen'] = 'reopen-1'
        self.assertEqual(self.scan()['new_candidates'], 1)
        card['description'] = '更新任务正文'
        self.assertEqual(self.scan()['new_candidates'], 1)
        self.assertEqual(len({row['version'] for row in self.cli('records')}), 5)

    def test_restarts_after_failed_read_and_overlapping_scans(self):
        self.settings.update(enabled=True, batch_limit=2)
        self.fixture['issues'] = [issue(index) for index in range(5)]
        self.fixture['fail_get'] = self.fixture['issues'][1]['id']
        self.assertIn('issue get', self.scan(status=1))
        self.assertEqual(len(self.cli('records')), 1)
        del self.fixture['fail_get']
        self.save()
        args = self.command('scan', '--at', AT)
        with subprocess.Popen(args, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True) as first:
            with subprocess.Popen(args, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True) as second:
                results = []
                for scanner in (first, second):
                    output, error = scanner.communicate(timeout=20)
                    self.assertEqual(scanner.returncode, 0, error)
                    results.append(json.loads(output)['new_candidates'])
        self.assertEqual(results, [2, 2])
        records = self.cli('records')
        self.assertEqual(len(records), 5)
        self.assertEqual({row['issue_id'] for row in records}, {row['id'] for row in self.fixture['issues']})
        self.assertEqual(self.scan()['new_records'], {})

    def test_workflow_binding_is_checked(self):
        self.settings['enabled'] = True
        self.fixture['issues'] = [issue(1)]
        original = deepcopy(self.fixture['workflow'])
        self.fixture['workflow']['workflow']['steps'][1]['handler']['id'] = WORKSPACE
        self.assertEqual(self.scan()['new_records'], {'workflow_mismatch': 1})
        self.fixture['workflow'] = original
        self.assertEqual(self.scan()['new_records'], {WRITE_GATE: 1})
