"""登记已知的派发意图，使用 Multica 只读回执核对原始 Run。"""
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import re
import sqlite3
from uuid import UUID

from lib.backlog_admission import PROTOCOL, RECOVERY


@dataclass(frozen=True)
class TakeReceipt:
    outcome: str
    reason: str | None = None
    run_id: str | None = None

    @classmethod
    def matching(cls, data, issue_id, marker):
        if data.get('issue_id') != issue_id or data.get('marker') != marker:
            return None
        outcome, reason, raw_run = data.get('result'), data.get('reason'), data.get('run_id')
        if outcome == 'dispatched':
            try:
                run = UUID(raw_run)
            except (ValueError, TypeError, AttributeError):
                return None
            return cls(outcome, run_id=str(run)) if run.int and reason in (None, '') else None
        # 旧协议只证明已派发的历史 Run。影响待定操作的结果须来自准入协议。
        if data.get('protocol') != PROTOCOL or raw_run is not None:
            return None
        if ((outcome, reason) in (('unknown', 'receipt_missing'), ('retryable_not_applied', 'transaction_rolled_back'))
                or (outcome in ('rejected', 'not_admitted') and isinstance(reason, str) and reason in RECOVERY)):
            return cls(outcome, reason=reason)
        return None


@dataclass(frozen=True)
class Intent:
    issue_id: str
    marker: str
    version: str
    expected_revision: int
    prepared_at: str

    @classmethod
    def from_json(cls, data):
        if not isinstance(data, dict) or data.keys() != {
            'issue_id', 'marker', 'version', 'expected_revision', 'prepared_at'
        }:
            raise ValueError('意图需填写 issue_id、marker、version、expected_revision 和 prepared_at')
        issue_id = str(UUID(data['issue_id']))
        marker, version, revision = data['marker'], data['version'], data['expected_revision']
        prepared = instant(data['prepared_at']).isoformat()
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}', marker):
            raise ValueError('marker 需为无敏感信息的操作标记')
        if not re.fullmatch(r'[0-9a-f]{64}', version) or type(revision) is not int or revision < 1:
            raise ValueError('意图需提供有效版本 SHA-256 和正整数工单版本')
        return cls(issue_id, marker, version, revision, prepared)


def instant(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.utcoffset() is None:
        raise ValueError('回执时间需包含时区')
    return parsed.astimezone(timezone.utc)


def original_runs(runs, project, intent):
    earliest = instant(intent.prepared_at)
    matches = []
    for run in runs:
        if (run.get('workspace_id') != project.workspace_id or run.get('issue_id') != intent.issue_id
                or run.get('agent_id') != project.analyst_id or run.get('kind') != 'direct'
                or run.get('attempt') != 1 or run.get('rerun_of_task_id') or run.get('retry_of_task_id')
                or run.get('handoff_note') != intent.marker):
            continue
        attribution = run.get('attribution') or {}
        source = attribution.get('evidence') or {}
        if (attribution.get('precise') is True and source.get('kind') == 'issue_assignment'
                and source.get('ref_id') == intent.issue_id and instant(run['created_at']) >= earliest):
            matches.append({'id': str(UUID(run['id'])), 'at': run['created_at'], 'status': run['status']})
    return matches


def inspect(project, platform, intent):
    stage = 'workspace'
    try:
        workspace = platform.read('workspace', 'get')
        if workspace['id'] != project.workspace_id:
            return 'scope_changed', None, {'read': stage}
        stage = 'issue'
        issue = platform.read('issue', 'get', intent.issue_id)
        if (issue['id'] != intent.issue_id or issue['workspace_id'] != project.workspace_id
                or issue['project_id'] != project.project_id):
            return 'scope_changed', None, {'read': stage}
        stage = 'timeline'
        timeline = platform.read('issue', 'timeline', intent.issue_id, '--action', 'status_changed',
                                 '--since', intent.prepared_at)
        stage = 'runs'
        runs = platform.read('issue', 'runs', intent.issue_id)
        if not isinstance(runs, list) or not isinstance(timeline, list):
            raise ValueError('工单时间线或 Run 列表回执无效')
        transitions = [entry for entry in timeline if entry['action'] == 'status_changed'
                       and entry['details'].get('from') == 'backlog' and entry['details'].get('to') == 'todo']
        handoffs = [str(UUID(entry['id'])) for entry in transitions if entry['details'].get('handoff_run') == 'true'
                    and entry['details'].get('handoff_to_id') == project.analyst_id]
        matches = original_runs(runs, project, intent)
        evidence = {'status': issue['status'], 'revision': issue['revision'],
                    'transition_ids': [str(UUID(entry['id'])) for entry in transitions],
                    'handoff_ids': handoffs, 'matching_runs': matches}
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        return 'read_unavailable', None, {'read': stage, 'error': str(error)}
    if len(matches) > 1 or len(handoffs) > 1:
        return 'ambiguous', None, evidence
    if matches and handoffs:
        return 'run_confirmed', matches[0]['id'], evidence
    if transitions or issue['status'] == 'todo':
        return 'todo_without_confirmed_run', None, evidence
    if issue['status'] != 'backlog' or issue['revision'] != intent.expected_revision:
        return 'issue_changed', None, evidence
    return 'outcome_unknown', None, evidence


SCHEMA = '''CREATE TABLE IF NOT EXISTS dispatch_receipts (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, marker TEXT NOT NULL,
    issue_id TEXT NOT NULL, version TEXT NOT NULL, expected_revision INTEGER NOT NULL,
    prepared_at TEXT NOT NULL, analyst_id TEXT NOT NULL, owner TEXT NOT NULL,
    recorded_at TEXT NOT NULL, changed_at TEXT NOT NULL, status TEXT NOT NULL,
    dispatch_run_id TEXT, evidence TEXT NOT NULL,
    PRIMARY KEY (workspace_id, project_id, marker)
)'''
KEY = 'workspace_id = ? AND project_id = ? AND marker = ?'


def receipt(row):
    return dict(row, evidence=json.loads(row['evidence']))


def reconcile(project, platform, intent, now):
    if project.issue_ids and intent.issue_id not in project.issue_ids:
        raise ValueError('意图中的工单超出配置的 issue_ids')
    key = project.workspace_id, project.project_id, intent.marker
    version = intent.issue_id, intent.version, intent.expected_revision, intent.prepared_at, project.analyst_id
    project.state_file.parent.mkdir(parents=True, exist_ok=True)
    now_text = now.isoformat()
    with closing(sqlite3.connect(project.state_file, timeout=30)) as db:
        db.row_factory = sqlite3.Row
        db.execute(SCHEMA)
        with db:
            db.execute('''INSERT INTO dispatch_receipts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (workspace_id, project_id, marker) DO NOTHING''',
                       (*key, *version, project.owner, now_text, now_text, 'awaiting_read', None, '{}'))
        row = db.execute(f'SELECT * FROM dispatch_receipts WHERE {KEY}', key).fetchone()
        if tuple(row[field] for field in ('issue_id', 'version', 'expected_revision', 'prepared_at',
                                          'analyst_id')) != version:
            raise ValueError('操作标记已绑定到不同的意图')
        if row['dispatch_run_id'] is not None:
            return receipt(row)
        status, run_id, evidence = inspect(project, platform, intent)
        details = json.dumps(evidence, sort_keys=True, ensure_ascii=False)
        with db:
            db.execute(f'''UPDATE dispatch_receipts SET status = ?, dispatch_run_id = ?, evidence = ?, changed_at = ?
                WHERE {KEY} AND dispatch_run_id IS NULL AND (status <> ? OR evidence <> ?)''',
                       (status, run_id, details, now_text, *key, status, details))
        return receipt(db.execute(f'SELECT * FROM dispatch_receipts WHERE {KEY}', key).fetchone())


def receipts(state, workspace_id, project_id):
    if not state.exists():
        return []
    with closing(sqlite3.connect(state.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'dispatch_receipts'").fetchone():
            return []
        db.row_factory = sqlite3.Row
        return [receipt(row) for row in db.execute('''SELECT * FROM dispatch_receipts
            WHERE workspace_id = ? AND project_id = ? ORDER BY recorded_at, marker''', (workspace_id, project_id))]
