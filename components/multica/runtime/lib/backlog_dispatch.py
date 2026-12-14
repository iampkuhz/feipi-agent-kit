"""持久领取、限次恢复和原生派发回执。"""
from datetime import timedelta
import json
import sqlite3
import subprocess
from uuid import UUID, uuid4

from lib.backlog_receipts import Intent, inspect
from lib.cli import CommandError, run_json


PROTOCOL = 'kit-backlog-take-v1'
SCHEMA = '''CREATE TABLE IF NOT EXISTS dispatch_attempts (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, issue_id TEXT NOT NULL,
    version TEXT NOT NULL, attempt INTEGER NOT NULL, marker TEXT NOT NULL UNIQUE,
    expected_revision INTEGER NOT NULL, prepared_at TEXT NOT NULL, status TEXT NOT NULL,
    next_attempt_at TEXT, run_id TEXT, reason TEXT, owner TEXT NOT NULL,
    PRIMARY KEY (workspace_id, project_id, issue_id, version, attempt)
)'''
SCOPE = 'workspace_id = ? AND project_id = ?'


def local_rows(project, db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'dispatch_attempts'").fetchone():
        return []
    db.row_factory = sqlite3.Row
    return [dict(row) for row in db.execute(f'''SELECT * FROM dispatch_attempts
        WHERE {SCOPE} ORDER BY prepared_at, marker''', (project.workspace_id, project.project_id))]


class Dispatch:
    def __init__(self, project, platform, db, clock):
        self.project = project
        self.platform = platform
        self.db = db
        self.clock = clock
        self.scope = project.workspace_id, project.project_id
        db.row_factory = sqlite3.Row
        db.execute(SCHEMA)

    def call(self, issue_id, *args, payload=None):
        try:
            row = run_json([*self.platform.command, 'issue', 'backlog-take', issue_id, *args, '--output', 'json'],
                           data=None if payload is None else json.dumps(payload))
            if not isinstance(row, dict) or row.get('protocol') != PROTOCOL:
                return {}
            return row
        except (ValueError, OSError, subprocess.SubprocessError):
            return {}

    def recover(self):
        pending = self.db.execute(f'''SELECT * FROM dispatch_attempts
            WHERE {SCOPE} AND status = 'pending' ORDER BY prepared_at, marker''', self.scope).fetchall()
        for row in pending:
            issue_id = row['issue_id']
            if not self.project.issue_ids or issue_id in self.project.issue_ids:
                result = self.call(issue_id, '--marker', row['marker'])
                if result.get('result') != 'dispatched':
                    intent = Intent(issue_id, row['marker'], row['version'], row['expected_revision'], row['prepared_at'])
                    status, run_id, _ = inspect(self.project, self.platform, intent)
                    if run_id:
                        result = {'result': 'dispatched', 'issue_id': issue_id, 'marker': row['marker'], 'run_id': run_id}
                    else:
                        with self.db:
                            self.db.execute('''UPDATE dispatch_attempts SET reason=?
                                WHERE marker=? AND status='pending' AND reason IS NOT ?''',
                                            (status, row['marker'], status))
                self.finish(issue_id, row['marker'], row['attempt'], result, recovery=True)

    def finish(self, issue_id, marker, attempt, result, *, recovery=False):
        outcome = result.get('result')
        run = retry_at = None
        reason = result.get('reason') or 'receipt_unavailable'
        if outcome == 'dispatched' and result.get('issue_id') == issue_id and result.get('marker') == marker:
            try:
                run = str(UUID(result['run_id']))
            except (KeyError, ValueError, TypeError, AttributeError):
                pass
        if run:
            status, reason = 'dispatched', None
        elif recovery:
            return
        elif outcome == 'retryable_not_applied':
            if attempt <= len(self.project.retry_delays):
                status = 'retry_due'
                retry_at = (self.clock() + timedelta(minutes=self.project.retry_delays[attempt - 1])).isoformat()
            else:
                status = 'exhausted'
        elif outcome == 'rejected':
            status = 'rejected'
        else:
            status = 'pending'
        with self.db:
            self.db.execute('''UPDATE dispatch_attempts SET status=?, next_attempt_at=?, run_id=?, reason=?
                WHERE marker=? AND status='pending' ''', (status, retry_at, run, reason, marker))

    def take(self, issue, version):
        issue_id = issue['id']
        if self.call(issue_id).get('result') != 'ready':
            return 'unavailable'
        revision = issue['revision']
        if type(revision) is not int or revision < 1:
            raise CommandError('工单读回缺少有效版本')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            prepared_at = self.clock().isoformat()
            if self.db.execute(f'''SELECT 1 FROM dispatch_attempts WHERE {SCOPE}
                AND issue_id=? AND status='pending' ''', (*self.scope, issue_id)).fetchone():
                return 'skipped'
            last = self.db.execute(f'''SELECT * FROM dispatch_attempts WHERE {SCOPE}
                AND issue_id=? AND version=? ORDER BY attempt DESC LIMIT 1''',
                                   (*self.scope, issue_id, version)).fetchone()
            if last and last['status'] == 'retry_due' and last['attempt'] > len(self.project.retry_delays):
                self.db.execute('''UPDATE dispatch_attempts SET status='exhausted', next_attempt_at=NULL
                    WHERE marker=?''', (last['marker'],))
                return 'skipped'
            if last and (last['status'] != 'retry_due' or last['next_attempt_at'] > prepared_at):
                return 'skipped'
            attempt = last['attempt'] + 1 if last else 1
            marker = 'kit-backlog-v1:' + uuid4().hex
            self.db.execute('''INSERT INTO dispatch_attempts VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', NULL, NULL, ?, ?)''',
                            (*self.scope, issue_id, version, attempt, marker, revision, prepared_at,
                             'receipt_unavailable', self.project.owner))
        meta = issue['metadata']
        payload = {
            'marker': marker, 'expected_revision': revision, 'project_id': self.project.project_id,
            'workflow_id': self.project.workflow_id, 'analyst_id': self.project.analyst_id,
            'marker_key': self.project.marker_key, 'rule': meta['kit.backlog.rule'],
            'source': meta['kit.backlog.source'], 'evidence': meta['kit.backlog.evidence'],
            'timezone': self.project.zone.key,
        }
        result = self.call(issue_id, '--submit', payload=payload)
        self.finish(issue_id, marker, attempt, result)
        return 'attempted'
