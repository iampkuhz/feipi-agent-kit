"""经 workbench 验证扫描、分页和跨进程记录。"""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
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
