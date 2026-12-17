"""持久领取、限次恢复和原生派发回执。"""
from datetime import timedelta
import json
import sqlite3
import subprocess
from uuid import UUID, uuid4

from lib.backlog_admission import PROTOCOL, RECOVERY, check_snapshot
from lib.backlog_receipts import Intent, inspect
from lib.cli import run_json


RECEIPT_PROTOCOL = 'kit-backlog-take-v1'
SCHEMA = '''CREATE TABLE IF NOT EXISTS dispatch_attempts (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, issue_id TEXT NOT NULL,
    version TEXT NOT NULL, attempt INTEGER NOT NULL, marker TEXT NOT NULL UNIQUE,
    expected_revision INTEGER NOT NULL, prepared_at TEXT NOT NULL, status TEXT NOT NULL,
    next_attempt_at TEXT, run_id TEXT, reason TEXT, owner TEXT NOT NULL,
    intent_json TEXT, replay_used INTEGER NOT NULL DEFAULT 0, runtime_id TEXT,
    PRIMARY KEY (workspace_id, project_id, issue_id, version, attempt)
)'''
SCOPE = 'workspace_id = ? AND project_id = ?'


def local_rows(project, db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'dispatch_attempts'").fetchone():
        return []
    db.row_factory = sqlite3.Row
    return [{key: row[key] for key in row.keys() if key != 'intent_json'}
            for row in db.execute(f'''SELECT * FROM dispatch_attempts
        WHERE {SCOPE} ORDER BY prepared_at, marker''', (project.workspace_id, project.project_id))]


class Dispatch:
    def __init__(self, project, platform, db, clock):
        self.project = project
        self.platform = platform
        self.db = db
        self.clock = clock
        self.scope = project.workspace_id, project.project_id
        self.replayable = set()
        db.row_factory = sqlite3.Row
        with db:
            db.execute('BEGIN IMMEDIATE')
            db.execute(SCHEMA)
            columns = {row['name'] for row in db.execute('PRAGMA table_info(dispatch_attempts)')}
            if 'intent_json' not in columns:
                db.execute('ALTER TABLE dispatch_attempts ADD COLUMN intent_json TEXT')
            if 'replay_used' not in columns:
                db.execute('ALTER TABLE dispatch_attempts ADD COLUMN replay_used INTEGER NOT NULL DEFAULT 0')
            if 'runtime_id' not in columns:
                db.execute('ALTER TABLE dispatch_attempts ADD COLUMN runtime_id TEXT')

    def call(self, issue_id, *args, payload=None, protocols=(PROTOCOL,)):
        try:
            row = run_json([*self.platform.command, 'issue', 'backlog-take', issue_id, *args, '--output', 'json'],
                           data=payload)
            if not isinstance(row, dict) or row.get('protocol') not in protocols:
                return {}
            return row
        except (ValueError, OSError, subprocess.SubprocessError):
            return {}

    def recover(self):
        pending = self.db.execute(f'''SELECT * FROM dispatch_attempts
            WHERE {SCOPE} AND status = 'pending' ORDER BY prepared_at, marker''', self.scope).fetchall()
        for row in pending:
            issue_id, marker = row['issue_id'], row['marker']
            if self.project.issue_ids and issue_id not in self.project.issue_ids:
                continue
            result = self.call(issue_id, '--marker', marker, protocols=(PROTOCOL, RECEIPT_PROTOCOL))
            if result.get('result') == 'dispatched':
                self.finish(issue_id, marker, row['attempt'], result, recovery=True)
                continue
            intent = Intent(issue_id, marker, row['version'], row['expected_revision'], row['prepared_at'])
            status, run_id, evidence = inspect(self.project, self.platform, intent)
            if run_id:
                self.finish(issue_id, marker, row['attempt'],
                            {'result': 'dispatched', 'issue_id': issue_id, 'marker': marker, 'run_id': run_id},
                            recovery=True)
                continue
            if (result.get('result') == 'unknown' and result.get('reason') == 'receipt_missing'
                    and status == 'outcome_unknown' and not evidence['matching_runs']):
                if row['replay_used']:
                    status = 'replay_limit_reached'
                elif row['intent_json'] is None:
                    status = 'original_intent_unavailable'
                elif row['runtime_id'] is None:
                    status = 'original_runtime_unavailable'
                else:
                    self.replayable.add(marker)
            with self.db:
                self.note_pending(marker, status)

    def note_pending(self, marker, reason):
        self.db.execute('''UPDATE dispatch_attempts SET reason=?
            WHERE marker=? AND status='pending' AND reason IS NOT ?''', (reason, marker, reason))

    def finish(self, issue_id, marker, attempt, result, *, recovery=False):
        outcome = result.get('result')
        run = retry_at = None
        reason = result.get('reason')
        if not isinstance(reason, str) or not reason:
            reason = 'receipt_unavailable'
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
            # 领取同键补送后，只有找到成功回执才能确定原操作的结果。
            self.db.execute('''UPDATE dispatch_attempts SET status=?, next_attempt_at=?, run_id=?, reason=?
                WHERE marker=? AND status='pending' AND (replay_used=0 OR ? IS NOT NULL)''',
                            (status, retry_at, run, reason, marker, run))

    def take(self, issue, version):
        issue_id = issue['id']
        snapshot = self.call(issue_id, '--admission')
        if not snapshot:
            return 'unavailable', None, {}
        denied, evidence = check_snapshot(snapshot, issue, self.project.analyst_id)
        runtime_id = evidence.get('runtime_id')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            pending = self.db.execute(f'''SELECT * FROM dispatch_attempts WHERE {SCOPE}
                AND issue_id=? AND status='pending' ''', (*self.scope, issue_id)).fetchone()
            can_replay = (runtime_id is not None and pending and pending['marker'] in self.replayable
                          and not pending['replay_used']
                          and pending['version'] == version
                          and pending['intent_json'] == self.payload(issue, pending['marker']))
            if can_replay and runtime_id != pending['runtime_id']:
                self.note_pending(pending['marker'], 'runtime_changed')
                return 'denied', 'runtime_changed', dict(evidence, admission_stage='preflight',
                                                         expected_runtime_id=pending['runtime_id'])
            if denied:
                return 'denied', denied, dict(evidence, admission_stage='preflight')
            if pending:
                if not can_replay:
                    return 'skipped', None, {}
                marker, attempt, payload = pending['marker'], pending['attempt'], pending['intent_json']
                runtime_id = pending['runtime_id']
                self.db.execute('UPDATE dispatch_attempts SET replay_used=1 WHERE marker=?', (marker,))
            else:
                claim = self.prepare(issue, version, runtime_id)
                if claim is None:
                    return 'skipped', None, {}
                marker, attempt, payload = claim
        outcome = 'replayed' if pending else 'attempted'
        # 旧 CLI 必须拒绝此参数，不能把事务内准入降级为普通换列。
        result = self.call(issue_id, '--submit', '--require-admission', '--runtime-id', runtime_id,
                           payload=payload)
        denied = result.get('reason')
        if (result.get('result') == 'not_admitted' and result.get('issue_id') == issue_id
                and result.get('marker') == marker and isinstance(denied, str) and denied in RECOVERY):
            return outcome, denied, dict(evidence, admission_stage='submit', operation_marker=marker)
        self.finish(issue_id, marker, attempt, result, recovery=pending is not None)
        return outcome, None, {}

    def release_unadmitted(self, marker):
        # 调用方在写入拒绝记录的同一事务释放领取。已领取的补送仍须核对回执。
        self.db.execute("DELETE FROM dispatch_attempts WHERE marker=? AND status='pending' AND replay_used=0",
                        (marker,))

    def prepare(self, issue, version, runtime_id):
        issue_id = issue['id']
        prepared_at = self.clock().isoformat()
        last = self.db.execute(f'''SELECT * FROM dispatch_attempts WHERE {SCOPE}
            AND issue_id=? AND version=? ORDER BY attempt DESC LIMIT 1''',
                               (*self.scope, issue_id, version)).fetchone()
        if last and last['status'] == 'retry_due' and last['attempt'] > len(self.project.retry_delays):
            self.db.execute('''UPDATE dispatch_attempts SET status='exhausted', next_attempt_at=NULL
                WHERE marker=?''', (last['marker'],))
            return None
        if last and (last['status'] != 'retry_due' or last['next_attempt_at'] > prepared_at):
            return None
        attempt = last['attempt'] + 1 if last else 1
        marker = 'kit-backlog-v1:' + uuid4().hex
        payload = self.payload(issue, marker)
        self.db.execute('''INSERT INTO dispatch_attempts (
            workspace_id, project_id, issue_id, version, attempt, marker, expected_revision,
            prepared_at, status, reason, owner, intent_json, runtime_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)''',
                        (*self.scope, issue_id, version, attempt, marker, issue['revision'], prepared_at,
                         'receipt_unavailable', self.project.owner, payload, runtime_id))
        return marker, attempt, payload

    def payload(self, issue, marker):
        meta = issue['metadata']
        return json.dumps({
            'marker': marker, 'expected_revision': issue['revision'], 'project_id': self.project.project_id,
            'workflow_id': self.project.workflow_id, 'analyst_id': self.project.analyst_id,
            'marker_key': self.project.marker_key, 'rule': meta['kit.backlog.rule'],
            'source': meta['kit.backlog.source'], 'evidence': meta['kit.backlog.evidence'],
            'timezone': self.project.zone.key,
        }, sort_keys=True)
