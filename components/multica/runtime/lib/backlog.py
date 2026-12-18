"""按项目发现 Backlog 候选，并持久记录只读扫描的结果。"""
import argparse
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from lib.backlog_admission import PROTOCOL, RECOVERY as ADMISSION_RECOVERY
from lib.backlog_dispatch import Dispatch, local_rows
from lib.backlog_receipts import Intent, receipts, reconcile
from lib.cli import CommandError, run_json


APPROVAL = 'kit.backlog.approved'
RULE = 'kit.backlog.rule'
SOURCE = 'kit.backlog.source'
EVIDENCE = 'kit.backlog.evidence'
REOPEN = 'kit.backlog.reopen'
PARKED = 'kit.backlog.parked'
WRITE_GATE = 'conditional_transition_unverified'
PAGE_SIZE = 50

RECOVERY = {
    'parked': '由项目负责人解除停放或等待到起始日，再核对授权。',
    'approval_required': '由有权负责人复核并登记逐卡审批。',
    'admission_required': '由项目负责人核实规则、来源和依据版本。',
    'assigned': '由现负责人交还卡片并重新确认授权。',
    'workflow_mismatch': '由项目负责人核对项目绑定和 Todo 的分析席。',
    WRITE_GATE: '待 Multica 提供同时保护资格、在途工作和共享容量的原子入口，再通过隔离验收。',
    **ADMISSION_RECOVERY,
}


def timestamp(value):
    try:
        instant = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if instant.utcoffset() is not None:
            return instant.astimezone(timezone.utc)
    except ValueError:
        pass
    raise argparse.ArgumentTypeError('需要带时区的 ISO 8601 时间')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def uuid(value):
    require(isinstance(value, str), '标识需为 UUID 字符串')
    return str(UUID(value))


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


@dataclass(frozen=True)
class Project:
    workspace_id: str
    project_id: str
    workflow_id: str
    analyst_id: str
    owner: str
    marker_key: str
    state_file: Path
    zone: ZoneInfo
    batch_limit: int
    rules: dict
    issue_ids: frozenset
    cli_profile: str | None
    dispatch_enabled: bool
    retry_delays: tuple

    @classmethod
    def load(cls, path, data):
        marker = data['marker_key']
        require(isinstance(marker, str) and re.fullmatch(r'[a-zA-Z0-9_.-]+', marker)
                and marker not in (APPROVAL, RULE, SOURCE, EVIDENCE, REOPEN, PARKED),
                'marker_key 需为独立的元数据键')
        owner = data['owner']
        require(isinstance(owner, str) and owner.strip(), 'owner 需填写恢复负责人')
        batch_limit = data.get('batch_limit', 5)
        require(type(batch_limit) is int and batch_limit > 0, 'batch_limit 需为正整数')
        rules = data.get('rules', {})
        require(isinstance(rules, dict), 'rules 需为规则名到准入条件的映射')
        for rule in rules.values():
            require(isinstance(rule, dict) and rule.keys() == {'source', 'evidence'}
                    and all(isinstance(value, str) and value.strip() for value in rule.values()),
                    '每条规则需配置 source 和 evidence')
        issue_ids = data.get('issue_ids', [])
        require(isinstance(issue_ids, list) and ('issue_ids' not in data or issue_ids),
                '若配置 issue_ids，至少需要一张明确授权的卡')
        state_file = data['state_file']
        require(isinstance(state_file, str) and state_file.strip(), 'state_file 需填写持久记录路径')
        profile = data.get('cli_profile')
        require(profile is None or isinstance(profile, str) and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', profile),
                'cli_profile 需为具名 CLI profile')
        dispatch = data.get('dispatch_enabled', False)
        require(type(dispatch) is bool and (not dispatch or profile),
                'dispatch_enabled 须为布尔值，启用派发时须配置 cli_profile')
        delays = data.get('retry_delays_minutes', [15, 60])
        require(isinstance(delays, list) and all(type(delay) is int and 0 < delay <= 10080 for delay in delays),
                'retry_delays_minutes 需为以分钟计的正整数列表')
        return cls(uuid(data['workspace_id']), uuid(data['project_id']), uuid(data['workflow_id']),
                   uuid(data['analyst_id']), owner, marker, path.parent / state_file,
                   ZoneInfo(data.get('timezone', 'UTC')), batch_limit, rules,
                   frozenset(uuid(value) for value in issue_ids), profile, dispatch, tuple(delays))


class BacklogReads:
    def __init__(self, project):
        self.project = project
        cli = os.environ.get('MULTICA_CLI_PATH') or 'multica'
        self.command = [cli]
        if project.cli_profile:
            self.command.extend(('--profile', project.cli_profile))
        self.command.extend(('--workspace-id', project.workspace_id))

    def read(self, *args):
        try:
            return run_json([*self.command, *args, '--output', 'json'])
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            raise CommandError(f'multica {" ".join(args[:2])} 读取失败：{error}') from error

    def workflow_matches(self):
        project = self.project
        response = self.read('project', 'workflow', 'get', project.project_id)
        workflow = response['workflow']
        if response['project_id'] != project.project_id or not workflow or response['uses_default']:
            return False
        steps = {step['status_key']: step for step in workflow['steps']}
        return (workflow['id'] == project.workflow_id and workflow['workspace_id'] == project.workspace_id
                and steps.get('backlog', {}).get('handler', {}).get('type') == 'none'
                and steps.get('todo', {}).get('handler') == {'type': 'agent', 'id': project.analyst_id})

    def issues(self):
        project = self.project
        offset = 0
        seen = set()
        while True:
            page = self.read('issue', 'list', '--project', project.project_id, '--status', 'backlog',
                             '--metadata', f'{project.marker_key}=true', '--sort', 'created_at',
                             '--direction', 'asc', '--fields', 'id', '--limit', str(PAGE_SIZE),
                             '--offset', str(offset))
            rows, has_more = page['issues'], page['has_more']
            require(isinstance(rows, list) and type(has_more) is bool and page['offset'] == offset,
                    '工单列表分页回执无效')
            if has_more and not rows:
                raise CommandError('工单列表返回空页但仍有后续页')
            ids = [uuid(row['id']) for row in rows]
            require(not (has_more and set(ids) <= seen), '工单列表未推进，下一轮从首页重新读取')
            for issue_id in ids:
                if issue_id not in seen:
                    seen.add(issue_id)
                    if not project.issue_ids or issue_id in project.issue_ids:
                        yield issue_id
            if not has_more:
                break
            offset += len(rows)


def dependency_snapshot(issue):
    details = issue.get('blocked_by')
    if not isinstance(details, list):
        return None, None
    try:
        blockers = sorted(([uuid(ref['id']), ref['status'], ref['closed'], ref['via']]
                           for ref in details), key=canonical)
    except (KeyError, TypeError, ValueError):
        return None, None
    if any(type(closed) is not bool for _, _, closed, _ in blockers):
        return blockers, None
    unresolved = {key for key, _, closed, _ in blockers if not closed}
    closed = {key for key, _, closed, _ in blockers if closed}
    return blockers, None if unresolved & closed else sorted(unresolved)


def classify(issue, project, platform, workflow_matches, today):
    metadata = issue['metadata']
    rule_name = metadata.get(RULE)
    rule = project.rules.get(rule_name) if isinstance(rule_name, str) else None
    start = issue['start_date']
    blockers, unresolved = dependency_snapshot(issue)
    blocked_count = issue.get('blocked_count')
    version = sha256(canonical([
        issue['title'], issue['description'], start, issue['due_date'], issue['parent_issue_id'], issue['stage'],
        blockers, blocked_count, project.marker_key, project.workflow_id, project.analyst_id, rule,
        {key: metadata.get(key) for key in (APPROVAL, RULE, SOURCE, EVIDENCE, REOPEN, PARKED)},
    ]).encode()).hexdigest()
    runs = []
    if unresolved is None or type(blocked_count) is not int or blocked_count != len(unresolved):
        reason = 'dependency_snapshot_inconsistent'
    elif metadata.get(PARKED) is True or (start and date.fromisoformat(start) > today):
        reason = 'parked'
    elif metadata.get(APPROVAL) is not True:
        reason = 'approval_required'
    elif not rule or rule != {'source': metadata.get(SOURCE), 'evidence': metadata.get(EVIDENCE)}:
        reason = 'admission_required'
    elif unresolved:
        reason = 'dependencies_pending'
    elif issue['assignee_id'] is not None:
        reason = 'assigned'
    elif not workflow_matches:
        reason = 'workflow_mismatch'
    else:
        active = platform.read('issue', 'runs', issue['id'], '--active')
        require(isinstance(active, list), 'Run 列表回执无效')
        runs = sorted(uuid(run['id']) for run in active)
        reason = 'active_run' if runs else WRITE_GATE
    return version, reason, {
        'issue': issue['identifier'], 'backlog_status': issue['status'], 'workflow_id': project.workflow_id,
        'rule': rule_name, 'start_date': start, 'dependency_ids': [ref[0] for ref in blockers or ()],
        'blocked_count': blocked_count, 'unresolved_dependency_ids': unresolved,
        'assignee_id': issue['assignee_id'], 'active_run_ids': runs,
    }


def scan(project, clock):
    now = clock()
    platform = BacklogReads(project)
    workspace = platform.read('workspace', 'get')
    require(workspace['id'] == project.workspace_id, 'CLI 当前工作区与扫描配置不符')
    workflow_matches = platform.workflow_matches()
    today = now.astimezone(project.zone).date()
    project.state_file.parent.mkdir(parents=True, exist_ok=True)
    result = {'status': 'read_only', 'write_gate': WRITE_GATE, 'workflow_matches': workflow_matches,
              'new_candidates': 0, 'new_records': {}}
    with closing(sqlite3.connect(project.state_file, timeout=30)) as db:
        db.execute('''CREATE TABLE IF NOT EXISTS observations (
            workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, issue_id TEXT NOT NULL,
            version TEXT NOT NULL, reason TEXT NOT NULL, owner TEXT NOT NULL,
            recorded_at TEXT NOT NULL, recovery TEXT NOT NULL, evidence TEXT NOT NULL,
            PRIMARY KEY (workspace_id, project_id, issue_id, version, reason)
        )''')
        dispatch = Dispatch(project, platform, db, clock) if project.dispatch_enabled else None
        if dispatch:
            dispatch.recover()
            result['new_attempts'] = 0
            result['new_replays'] = 0
        for issue_id in platform.issues():
            issue = platform.read('issue', 'get', issue_id)
            require(issue['id'] == issue_id and issue['workspace_id'] == project.workspace_id,
                    '工单读回与查询目标不符')
            if (issue['project_id'] != project.project_id or issue['status'] != 'backlog'
                    or issue['metadata'].get(project.marker_key) is not True):
                continue
            version, reason, evidence = classify(issue, project, platform, workflow_matches, today)
            outcome, denied, admission = (dispatch.take(issue, version) if dispatch and reason == WRITE_GATE
                                           else ('unavailable', None, {}))
            if outcome != 'unavailable':
                result['write_gate'] = PROTOCOL
                if outcome in ('attempted', 'replayed'):
                    result['status'] = 'dispatch_checked'
                    result['new_attempts' if outcome == 'attempted' else 'new_replays'] += 1
            if outcome == 'unavailable' or denied:
                if denied:
                    reason = denied
                    evidence.update(admission)
                with db:
                    written = db.execute('''INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT (workspace_id, project_id, issue_id, version, reason) DO NOTHING''',
                        (project.workspace_id, project.project_id, issue_id, version, reason, project.owner,
                         now.isoformat(), RECOVERY[reason], canonical(evidence))).rowcount
                    if marker := admission.get('operation_marker'):
                        dispatch.release_unadmitted(marker)
                if written:
                    reasons = result['new_records']
                    reasons[reason] = reasons.get(reason, 0) + 1
                    if reason == WRITE_GATE:
                        result['new_candidates'] += 1
            if sum(result.get(key, 0) for key in ('new_candidates', 'new_attempts', 'new_replays')) >= project.batch_limit:
                break
    return result


def records(path, data):
    state = path.parent / data['state_file']
    if not state.exists():
        return []
    workspace_id, project_id = uuid(data['workspace_id']), uuid(data['project_id'])
    with closing(sqlite3.connect(state.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'observations'").fetchone():
            return []
        db.row_factory = sqlite3.Row
        rows = db.execute('''SELECT * FROM observations WHERE workspace_id = ? AND project_id = ?
            ORDER BY recorded_at, issue_id, version, reason''', (workspace_id, project_id))
        return [dict(row, evidence=json.loads(row['evidence']), attempts=0, dispatch_run_id=None,
                     next_attempt_at=None) for row in rows]


def attempt_records(project):
    if not project.state_file.exists():
        return []
    with closing(sqlite3.connect(project.state_file.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        return local_rows(project, db)


def add_backlog_command(actions):
    backlog = actions.add_parser('backlog', help='只读发现 Backlog 候选并核对派发回执')
    commands = backlog.add_subparsers(dest='backlog_action', required=True)
    scan_parser = commands.add_parser('scan', help='扫描一轮，报告本轮新增记录')
    scan_parser.add_argument('--at', type=timestamp, help='用所给时间复验资格边界')
    inspect = commands.add_parser('records', help='读取本项目的持久记录')
    record_kind = inspect.add_mutually_exclusive_group()
    record_kind.add_argument('--receipts', action='store_true', help='查看已登记的派发核对记录')
    record_kind.add_argument('--attempts', action='store_true', help='查看自动派发的尝试及恢复记录')
    reconcile_parser = commands.add_parser('reconcile', help='按已有意图只读核对原始 Run')
    reconcile_parser.add_argument('--intent', type=Path, required=True, help='已知派发意图的 JSON 文件')
    for command in (scan_parser, inspect, reconcile_parser):
        command.add_argument('--config', type=Path, required=True, help='项目 JSON 配置')


def run_backlog(args):
    try:
        data = json.loads(args.config.read_text(encoding='utf-8'))
        require(isinstance(data, dict) and type(data.get('enabled', False)) is bool,
                '配置需为 JSON 对象，enabled 需为布尔值')
        if args.backlog_action == 'records' and args.attempts:
            output = attempt_records(Project.load(args.config, data))
        elif args.backlog_action == 'records' and args.receipts:
            output = receipts(args.config.parent / data['state_file'], uuid(data['workspace_id']),
                              uuid(data['project_id']))
        elif args.backlog_action == 'records':
            output = records(args.config, data)
        elif args.backlog_action == 'reconcile':
            project = Project.load(args.config, data)
            intent = Intent.from_json(json.loads(args.intent.read_text(encoding='utf-8')))
            output = reconcile(project, BacklogReads(project), intent, datetime.now(timezone.utc))
        elif data.get('enabled', False):
            output = scan(Project.load(args.config, data), lambda: args.at or datetime.now(timezone.utc))
        else:
            output = {'status': 'disabled'}
        print(json.dumps(output, ensure_ascii=False, indent=2))
    except (ValueError, TypeError, KeyError, AttributeError, OSError, sqlite3.Error, ZoneInfoNotFoundError) as error:
        print(f'Backlog 操作未完成：{error}', file=sys.stderr)
        return 1
    return 0
