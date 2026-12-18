#!/usr/bin/env python3
"""仅向已核对的本人提醒可执行的待决请求。普通验收摘要保留显式预览。"""
import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
from html import escape, unescape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time
from typing import FrozenSet, NamedTuple, Optional
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit

import shlex
import tempfile


def private_write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def read_values(path, keys):
    values = {}
    if not path.exists():
        return values
    for line in path.read_text().splitlines():
        match = re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$', line)
        if not match or match.group(1) not in keys:
            continue
        name, raw = match.groups()
        words = shlex.split(raw, comments=True)
        if len(words) != 1 or name in values:
            raise SystemExit('Missing, duplicate, or unsupported assignment for ' + name)
        values[name] = words[0]
    return values

CONFIG = Path.home() / '.config/multica-cloud/task-notifications.json'
STATE = Path.home() / '.local/state/multica/cloud/task-notifications.json'
ISSUE_FIELDS = ('identifier', 'title', 'status', 'last_activity_at', 'created_at', 'project_id', 'revision')
SUMMARY_FIELDS = {
    'review': ('验收摘要', ('功能', '变化', '验证', '请你')),
    'decision': ('待你决策', ('功能', '情况', '请你')),
}
SECTIONS = {
    'review': ('已完成', '遇到的问题', '需要你支持', '验证情况'),
    'decision': ('当前情况', '遇到的问题', '需要你支持', '验证情况'),
}
EVENT_LABEL = {'review': '验收摘要', 'decision': '待你决策'}
MAX_EVIDENCE_AGE = 120
FIRST_SCREEN = 2000
PRIVATE_TEXT = re.compile(
    r'https?://|(?:\b(?:token|password|api[_ -]?key|secret|otp)\b|密码|验证码|密钥)'
    r'\s*[：:=]\s*\S+|\b[0-9]{5,}:[A-Za-z0-9_-]{20,}\b|\b(?:sk|ghp)[-_][A-Za-z0-9_-]{12,}',
    re.IGNORECASE,
)


class Unavailable(RuntimeError):
    """Safe diagnostic: never includes a credential, API URL or raw response."""

    def __init__(self, message, retry_after=60):
        super().__init__(message)
        self.retry_after = retry_after


class Rejected(Unavailable):
    """仅此条消息被明确拒收。"""


class ChannelRejected(Unavailable):
    """鉴权、限流等通道级拒收，暂停整个私聊。"""


def cli(config, *args):
    command = [config['cli'], '--profile', config['profile'], '--workspace-id',
               config['workspace_id'], *args, '--output', 'json']
    env = {k: os.environ[k] for k in ('HOME', 'PATH', 'TMPDIR') if k in os.environ}
    try:
        result = subprocess.run(command, cwd=Path.home(), env=env,
                                capture_output=True, text=True, timeout=25)
    except (OSError, subprocess.SubprocessError):
        raise Unavailable('Multica metadata query unavailable') from None
    if result.returncode:
        raise Unavailable('Multica metadata query failed: exit ' + str(result.returncode))
    try:
        return json.loads(result.stdout), result.stderr
    except ValueError:
        raise Unavailable('Multica returned invalid metadata JSON') from None


def snapshot(config, previous, observe=None):
    issues, offset = {}, 0
    while True:
        page, _ = cli(config, 'issue', 'list', '--limit', '100', '--offset', str(offset),
                      '--fields', ','.join(('id', *ISSUE_FIELDS)))
        rows = page['issues']
        for row in rows:
            key = row['id']
            prior = issues.get(key, {}).get('revision')
            if positive(prior) and (not positive(row.get('revision')) or prior > row['revision']):
                continue
            issues[key] = {k: row[k] for k in ISSUE_FIELDS if k in row}
        if observe and page.get('has_more'):
            observe({r['id']: issues[r['id']] for r in rows})
        if not page.get('has_more'):
            return {'issues': issues}
        if not rows or offset >= 10000:
            raise Unavailable('Issue pagination did not finish; cursor preserved')
        offset += len(rows)


def policies(config):
    settings = config.get('notification_policy', {})
    if not isinstance(settings, dict) or set(settings) - {'events', 'review_statuses', 'projects'}:
        raise Unavailable('Invalid workspace notification policy')
    defaults = {'events': ['review', 'decision'], 'review_statuses': ['in_review']}
    defaults.update({key: settings[key] for key in defaults if key in settings})
    projects = settings.get('projects', {})
    if not isinstance(projects, dict) or any(not isinstance(override, dict) for override in projects.values()):
        raise Unavailable('Invalid project notification policy')
    profiles = {key: {**defaults, **override} for key, override in projects.items()}
    for profile in (defaults, *profiles.values()):
        events, statuses = profile['events'], profile['review_statuses']
        if (not isinstance(events, list)
                or any(not isinstance(event, str) or event not in SUMMARY_FIELDS for event in events)
                or not isinstance(statuses, list) or any(not isinstance(s, str) or not s for s in statuses)
                or set(profile) != {'events', 'review_statuses'}):
            raise Unavailable('Invalid workspace or project notification policy')
    return defaults, profiles


def instant(value):
    # Go emits variable-width fractions; the launchd Python may be 3.9.
    value = re.sub(r'\.(\d+)', lambda match: '.' + match[1][:6].ljust(6, '0'), value)
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def summary(text, kind):
    heading, fields = SUMMARY_FIELDS[kind]
    lines = text.strip().splitlines()
    if lines and lines[0].strip() == '/note':
        lines = '\n'.join(lines[1:]).strip().splitlines()
    if len(lines) < 3 or lines[0].strip() != '### ' + heading:
        return None
    if lines[2].strip().startswith('重点｜'):
        return structured_summary(lines[1:], kind)
    if len(lines) < len(fields) + 1:
        return None

    result = {}
    for name, line in zip(fields, lines[1:]):
        value = summary_field(line, name, 60 if name == '功能' else 160)
        if not value:
            return None
        result[name] = value
    return legacy_summary(result, kind)


def summary_field(line, name, limit):
    label, _, value = line.strip().partition('｜')
    value = value.strip()
    if label == name and 0 < len(value) <= limit and not PRIVATE_TEXT.search(value):
        return value
    return None


def structured_summary(lines, kind):
    function = summary_field(lines[0], '功能', 60)
    focus = summary_field(lines[1], '重点', 160)
    if not function or not focus:
        return None

    order = SECTIONS[kind]
    sections, entries = {}, None
    summary_size = 0
    for raw in lines[2:]:
        line = raw.strip()
        if not line:
            break  # Following delivery evidence stays in Multica.
        summary_size += len(line.encode('utf-16-le')) // 2
        if summary_size > 3500:
            return None
        if line.startswith('#### '):
            name = line[5:]
            if name not in order or (sections and order.index(name) <= order.index(next(reversed(sections)))):
                return None
            entries = sections[name] = []
            continue
        prefix = f'{len(entries) + 1}. ' if entries is not None else ''
        if not prefix or not line.startswith(prefix):
            return None
        lead, _, detail = (part.strip() for part in line[len(prefix):].partition('｜'))
        if not lead or len(lead) > 160 or len(detail) > 360 or PRIVATE_TEXT.search(line):
            return None
        entries.append((lead, detail))

    if not sections.get(order[0]) or not sections.get('需要你支持') or not all(sections.values()):
        return None
    return {'function': function, 'focus': focus, 'sections': sections}


def legacy_summary(fields, kind):
    def item(text):
        parts = re.split(r'(?<=[。！？])', text, maxsplit=1)
        return parts[0], parts[1].strip() if len(parts) > 1 else ''

    lead, detail = item(fields['变化' if kind == 'review' else '情况'])
    if kind == 'review':
        detail = ' '.join(part for part in (detail, '验证 · ' + fields['验证']) if part)
    return {'function': fields['功能'], 'focus': '',
            'sections': {SECTIONS[kind][0]: [(lead, detail)], '需要你支持': [item(fields['请你'])]}}


def review_floor(config, key, issue):
    timeline, _ = cli(config, 'issue', 'timeline', key, '--action', 'status_changed', '--tail', '2')
    # The previous status transition starts this review attempt. The delivery
    # comment normally precedes the latest transition into review.
    prior = timeline[-2]['created_at'] if len(timeline) >= 2 else issue['created_at']
    return instant(prior).replace(microsecond=0)


def comments_since(config, key, floor):
    since = (floor - timedelta(seconds=1)).isoformat()
    comments, _ = cli(config, 'issue', 'comment', 'list', key, '--since', since, '--compact')
    comments = [row for row in comments if row.get('author_type') == 'agent'
                and row.get('id') and row.get('created_at') and instant(row['created_at']) >= floor]
    return sorted(comments, key=lambda row: (instant(row['created_at']), row['id']))


def private_json(path):
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise Unavailable('待决文件的类型、所有者或权限不符')
            value = json.load(stream)
    except (OSError, ValueError):
        raise Unavailable('待决文件不可读') from None
    if not isinstance(value, dict):
        raise Unavailable('待决文件格式错误')
    return value


def private_directory(directory):
    # 可信服务账户独占，祖先也不能被普通任务改名替换。允许系统的粘滞临时目录。
    if not directory.is_absolute() or directory.resolve(strict=True) != directory:
        raise Unavailable('须使用无链接的私有目录绝对路径')
    for parent in (directory, *directory.parents):
        info = parent.stat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, os.getuid())
                or info.st_mode & 0o022 and not (info.st_uid == 0 and info.st_mode & stat.S_ISVTX)):
            raise Unavailable('待决目录存在不受控的上级路径')
    info = directory.stat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise Unavailable('待决目录须由服务账户独占')


def task_owner(root):
    # 由服务端绑定到实际任务根，不接受来件自报的 UID。任务内永远不能运行受管写入端。
    if os.environ.get('MULTICA_AGENT_ID') or os.environ.get('MULTICA_TASK_ID'):
        raise Unavailable('任务内只允许隔离预览，不可使用受管来源')
    if not isinstance(root, str) or not os.path.isabs(root):
        raise Unavailable('缺少受管任务根')
    path = Path(root)
    if path.resolve(strict=True) != path or not path.is_dir():
        raise Unavailable('任务根不可核实')
    return path.stat().st_uid


class DecisionStore:
    """仅供隔离管理端和同版订阅者共用。身份和任务根必须来自受控配置。"""

    SCHEMA = 'kit.deployment-source.v1'

    def __init__(self, config):
        scope = config.get('decision_scope')
        if not isinstance(scope, dict) or config.get('enabled') is not True:
            raise Unavailable('尚未启用隔离待决来源')
        uid = task_owner(scope.get('task_root'))
        if not positive(uid) or uid in (os.getuid(), os.geteuid()) or os.geteuid() != os.getuid():
            raise Unavailable('无法确认任务与通知服务的账户隔离')
        fields = ('workspace_id', 'decision_owner_id', 'github_user_id', 'telegram_chat_id')
        binding = {k: config.get(k) for k in fields}
        projects = scope.get('projects')
        if (not isinstance(projects, list) or not projects
                or not all(isinstance(k, str) and k.strip() for k in
                           [*projects, scope.get('view_id'), binding['workspace_id'], binding['decision_owner_id']])
                or len(set(projects)) != len(projects) or not positive(binding['github_user_id'])
                or not isinstance(binding['telegram_chat_id'], str)
                or not re.fullmatch('[1-9][0-9]*', binding['telegram_chat_id'])):
            raise Unavailable('待决范围或接收绑定不完整')
        defaults, overrides = policies(config)
        if any('decision' not in overrides.get(k, defaults)['events'] for k in projects):
            raise Unavailable('受管项目未开启待决提醒')
        self.path = Path(config.get('decision_source') or '')
        if self.path.name != 'deployments.json':
            raise Unavailable('须指定独立的 deployments.json 来源')
        private_directory(self.path.parent)
        self.state = self.path.with_name('receipts.json')
        self.binding = binding
        self.scope = scope
        self.config = config
        self.identity = hashlib.sha256(json.dumps(
            [self.SCHEMA, binding, scope, uid, str(self.path)], sort_keys=True).encode()).hexdigest()

    @contextmanager
    def locked(self):
        # 锁住稳定目录，不能锁会被原子替换的文件。投递和刷新使用同一个互斥区。
        fd = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            if not os.path.samestat(os.fstat(fd), self.path.parent.stat()):
                raise Unavailable('待决目录已变化')
            yield
        finally:
            os.close(fd)

    def load(self):
        data = private_json(self.path)
        if (data.get('schema') != self.SCHEMA or data.get('identity') != self.identity
                or not isinstance(data.get('records'), dict) or not isinstance(data.get('history'), dict)
                or not isinstance(data.get('inactive'), dict) or data['records'].keys() & data['inactive'].keys()):
            raise Unavailable('待决来源版本、范围或接收绑定已变化')
        for key, row in data['records'].items():
            if (not isinstance(row, dict) or row.get('workspace_id') != self.binding['workspace_id']
                    or row.get('issue_id') != key):
                raise Unavailable('待决记录归属不符')
            if row.get('state') == 'unverified':
                if set(row) != {'issue_id', 'workspace_id', 'state', 'checked_at'}:
                    raise Unavailable('故障记录不能携带动作')
            elif (row.get('state') != 'pending' or row.get('project_id') not in self.scope['projects']
                  or not same_source_scope(self.config, key, row)
                  or row.get('action') != 'github_deployment'
                  or not row.get('entry') or row['entry'] != action_entry(self.config, key, row)):
                raise Unavailable('待决记录与受管通道不匹配')
        return data

    @staticmethod
    def recent_empty(data):
        now = time.time()
        return {key: row for key, row in data['inactive'].items()
                if 0 <= now - instant(row['checked_at']).timestamp() < MAX_EVIDENCE_AGE}

    def receipts(self):
        state = private_json(self.state)
        if state.get('decision_identity') != self.identity:
            raise Unavailable('接收回执与来源不匹配')
        return state


def decision_records(config):
    """只认独立核验端的私有记录。工单、标签和评论不能指定来源或接收人。"""
    if 'decision_scope' in config:
        return DecisionStore(config).load()['records']
    path = config.get('decision_source')
    if not path:
        return {}
    if not isinstance(path, str) or not os.path.isabs(path):
        raise Unavailable('待决来源须为受管的绝对路径')
    records = private_json(path)
    if 'schema' in records:
        raise Unavailable('受管快照缺少对应的私有范围配置')
    return records


def positive(value):
    return type(value) is int and value > 0


def action_entry(config, key, record):
    """入口由已限定的对象生成，不转发模板中的链接。"""
    if record.get('source') == 'binding_user_record' and record.get('action') == 'owner_choice':
        base = issue_base(config)
        return issue_url(base, key) if base.startswith('https://') else None
    if record.get('source') != 'live_protection_rule' or record.get('action') != 'github_deployment':
        return None
    run = record.get('run')
    reviewer = config.get('github_user_id')
    if not isinstance(run, dict) or not positive(reviewer):
        return None
    repo = run.get('repository')
    if (not isinstance(repo, str) or not re.fullmatch(r'[\w-]+/[\w-][\w.-]*', repo, re.ASCII)
            or not positive(run.get('id')) or not positive(run.get('run_attempt'))
            or run.get('head_sha') != record.get('candidate')
            or not re.fullmatch('[a-f0-9]{40}', run['head_sha'])
            or run.get('status') != 'waiting' or run.get('conclusion') is not None
            or run.get('current_user_can_approve') is not True
            or run.get('user_id') != reviewer or not positive(run['user_id'])
            or not positive(run.get('environment_id'))
            or not isinstance(run.get('reviewer_user_ids'), list)
            or not any(positive(uid) and uid == reviewer for uid in run['reviewer_user_ids'])):
        return None
    # 旧标签推送回执不带事件。手动晋升必须带齐本次工作流和公开环境。
    if (run.get('event', 'push') not in ('push', 'workflow_dispatch')
            or ('workflow_id' in run and not positive(run['workflow_id']))
            or run.get('environment') == 'release-internal'):
        return None
    if run.get('event') == 'workflow_dispatch':
        tag = run.get('tag')
        if (run.get('environment') != 'release-public'
                or not isinstance(tag, str) or not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag)
                or not positive(run.get('workflow_id')) or run.get('path') != '.github/workflows/release.yml'
                or run.get('display_title') != '正式发行晋升 · ' + tag):
            return None
    if record['source_ref'] != f"{repo}:{run['id']}:{run['run_attempt']}:{run['environment_id']}":
        return None
    return f"https://github.com/{repo}/actions/runs/{run['id']}/attempts/{run['run_attempt']}"


def eligible(config, key, issue, record, now):
    if (not isinstance(record, dict) or issue.get('status') != 'blocked'
            or re.match(r'^\[KIT-SYNTHETIC:[0-9a-f]{12}\] ', issue.get('title') or '')):
        return None
    fields = ('request_id', 'candidate', 'decider_id', 'project_id', 'source_ref', 'entry')
    if record.get('presentation') == 'project_workflow':
        run = record.get('run')
        if (record.get('source') != 'live_protection_rule' or record.get('action') != 'github_deployment'
                or not isinstance(run, dict) or run.get('event') != 'workflow_dispatch'
                or not positive(run.get('repository_id')) or run.get('pull_request') is not None
                or 'conclusion' not in run or record.get('request_id') != record.get('source_ref')
                or not isinstance(record.get('dependency_revisions'), dict)
                or any(k in record for k in ('comment_id', 'comment_revision', 'author_id'))):
            return None
    else:
        if ('presentation' in record or not positive(record.get('comment_revision'))
                or not positive(record.get('description_revision'))):
            return None
        fields += ('author_id', 'comment_id')
    if not all(isinstance(record.get(k), str) and record[k].strip() for k in fields):
        return None
    if (not same_source_scope(config, key, record) or issue.get('project_id') != record['project_id']
            or record.get('state') != 'pending' or record.get('can_act') is not True
            or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,127}', record['candidate'])
            or PRIVATE_TEXT.search(record['candidate']) or record.get('current_candidate') != record['candidate']
            or not positive(record.get('revision')) or type(record.get('description_revision')) is not int
            or record['description_revision'] < 0):
        return None
    try:
        checked, expires = (instant(record[k]) for k in ('checked_at', 'expires_at'))
        if (not checked.tzinfo or not expires.tzinfo or not checked.timestamp() <= now < expires.timestamp()
                or now - checked.timestamp() > MAX_EVIDENCE_AGE
                or record['entry'] != action_entry(config, key, record)):
            return None
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None
    return fingerprint(record)


def fingerprint(record):
    # 同一请求换评论、刷新证据或短暂离开队列，都不应重发。
    identity = [record.get(k) for k in ('workspace_id', 'project_id', 'issue_id', 'request_id',
                                    'action', 'candidate', 'decider_id')]
    if not all(isinstance(v, str) and v for v in identity):
        return None
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def original_comment(config, key, comment_id, author_type, author_id, revision, seen):
    rows, _ = cli(config, 'issue', 'comment', 'list', key, '--thread', comment_id,
                  '--tail', '1', '--compact')
    root = rows[0] if rows else {}
    if root.get('id') != comment_id:
        return None
    closed = bool(root.get('resolved_at')) or (author_type == 'agent' and len(rows) != 1)
    if (not seen.comment(key, comment_id, root.get('revision'), closed)
            or root.get('parent_id')
            or root.get('author_type') != author_type or root.get('author_id') != author_id
            or root.get('revision') != revision or not positive(revision)):
        return None
    return root.get('content')


def related_projects(card, other, projects):
    """跨项目仅接受平台能证明的同工作区、同一在用工作流。"""
    pair = (card.get('project_id'), other.get('project_id'))
    if not all(isinstance(v, str) and v.strip() for v in pair):
        return False
    if pair[0] == pair[1]:
        return True
    if not projects:
        return False
    rows = [p for p in projects() if p.get('id') in pair]
    return (len(rows) == 2 and {p['id'] for p in rows} == set(pair)
            and all(p.get('workspace_id') == card['workspace_id'] and p.get('archived_at', '') is None
                    and isinstance(p.get('workflow_id'), str) and p['workflow_id'].strip()
                    and p['workflow_id'] == rows[0].get('workflow_id') for p in rows))


def dependencies_satisfied(card, lookup, projects=None):
    """未结计数包括隐藏关系。可见的关闭历史须另查原卡的成功结果。"""
    count, refs = card.get('blocked_count'), card.get('blocked_by')
    if type(count) is not int or count != 0 or not isinstance(refs, list):
        return False
    seen = set()
    for ref in refs:
        if not isinstance(ref, dict) or ref.get('closed') is not True or ref.get('status') != 'done':
            return False
        key = ref.get('id')
        if (not isinstance(key, str) or not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9-]*', key)
                or key in seen or key == card.get('id') or not ref.get('identifier') or not ref.get('via')):
            return False
        seen.add(key)
        try:
            result = lookup(key)
        except Unavailable:
            return False
        if (not isinstance(result, dict) or result.get('id') != key
                or result.get('identifier') != ref['identifier']
                or not card.get('workspace_id') or result.get('workspace_id') != card['workspace_id']
                or result.get('status') != 'done' or result.get('status_category') != 'done'
                or result.get('duplicate_of') or not positive(result.get('revision'))
                or not isinstance(result.get('blocking'), list)):
            return False
        try:
            if not related_projects(card, result, projects):
                return False
        except Unavailable:
            return False
        # 只接受当前仍指回本卡的关系，取消、改派到别的项目或移除都要重新核验。
        matches = [r for r in result['blocking'] if isinstance(r, dict) and r.get('id') == card['id']]
        if (len(matches) != 1 or matches[0].get('via') != ref['via']
                or matches[0].get('identifier') != card.get('identifier')
                or matches[0].get('status') != 'blocked' or matches[0].get('closed') is not False):
            return False
    return True


def same_source_scope(config, key, record):
    return (isinstance(record, dict) and record.get('workspace_id') == config['workspace_id']
            and record.get('issue_id') == key
            and isinstance(record.get('project_id'), str) and record['project_id'].strip()
            and record.get('decider_id') == config.get('decision_owner_id')
            and record.get('chat_id') == config['telegram_chat_id'])


class CommitRef(NamedTuple):
    value: str
    start: int
    end: int


def release_tokens(first, following):
    # 用等长空格替换下划线强调符，保留内部下划线及首屏边界。
    text = re.sub(r'(?<!\w)_+|_+(?!\w)', lambda m: ' ' * len(m[0]), first + following, flags=re.ASCII)

    def tokens(pattern):
        return (m for m in re.finditer(pattern, text, re.ASCII) if m.start() < len(first))

    commits = tuple(CommitRef(m[0], *m.span()) for m in tokens(r'(?<!\w)[a-fA-F0-9]{40}(?!\w)'))
    tags = {m[0] for m in tokens(r'(?<![\w+-])v[0-9]+(?:\.[0-9]+)+(?:[-+][\w+-]+(?:\.[\w+-]+)*)?(?![\w+-]|\.\w)')}
    return commits, tags


def inline_text(text):
    # 仅剥离具有标签名边界的 HTML，保留尖括号内的普通文本供冲突检查。
    plain = re.sub(r'<!--.*?-->|</?[A-Za-z][A-Za-z0-9-]*(?:\s+[^<>]*)?/?>|\]\([^()\n]*\)',
                   '', unescape(text), flags=re.S)
    return re.sub(r'[*_`~\\\[\]\u200b-\u200f\ufeff]', '', plain)


def checked_refs(first, following=''):
    commits, tags = release_tokens(first, following)
    other_commits, other_tags = release_tokens(inline_text(first), inline_text(following))
    # 去格式后多出一次相同的 SHA 也是冲突。不能先按值去重。
    if (Counter(c.value for c in other_commits) - Counter(c.value for c in commits)
            or other_tags - tags):
        return (), set()
    return commits, tags


def release_refs(card):
    """只用首屏完整原文定位。行内格式和截断处的后续字符只能否决。"""
    text = card.get('description') or ''
    first = text[:FIRST_SCREEN]
    refs = checked_refs(first)
    # 2000 字符不是词界。比较跨界标识，不能把 v1.2.30 截成 v1.2.3，
    # 也不能用首屏外的字符补齐一个 SHA。
    following = text[FIRST_SCREEN:FIRST_SCREEN + 256]
    if following and checked_refs(first, following) != refs:
        return (), set()
    return refs


class PlainText(HTMLParser):
    """只保留 HTML 之外的原文，不把标签、属性、注释或隐藏元素当作版本依据。"""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.elements = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag not in ('area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
                       'meta', 'param', 'source', 'track', 'wbr'):
            self.elements.append(tag)

    def handle_endtag(self, tag):
        if self.elements and self.elements[-1] == tag:
            self.elements.pop()

    def handle_data(self, data):
        if not self.elements:
            self.parts.append(data)


# 只识别完整的单行链接。目的地址允许一层配对括号，标题可含右括号；
# 不支持的格式交给下方的段落保护，不能从半个标题继续取证。
INLINE_LINK = re.compile(
    r'''!?\[([^\[\]\\\n]*)\]\([ \t]*(?:[^\s()\\<>]|\\.|\([^\s()\\]*\))+'''
    r'''(?:[ \t]+(?:"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|\([^()\\\n]*\)))?[ \t]*\)''')


def visible_release_refs(card):
    """只用可见明文作正证。仍用原文否决冲突、拼接和截断的标识。"""
    commits, tags = release_refs(card)
    values = tuple(c.value for c in commits)
    if not values or len(set(values)) != len(values):
        return (), set()
    parser = PlainText()
    # 不调用 close 将首屏截断的半个标签重新解释为文本。
    try:
        parser.feed((card.get('description') or '')[:FIRST_SCREEN])
    except (AssertionError, ValueError):
        return (), set()
    text = ' '.join(parser.parts)
    # 完整链接按原位去掉，保留同一行和后面的明文。引用定义和不完整链接
    # 的续行可能仍在标题内，保守跳过到段末。
    lines = []
    for paragraph in re.split(r'\n[ \t]*\n', text):
        for line in paragraph.splitlines():
            line = INLINE_LINK.sub(' ', line)
            if re.search(r'\]\s*[:(]|^\s*>|<', line):
                break
            lines.append(re.sub(r'\S*(?:://|/|[?&]\w+=)\S+', ' ', line))
    visible, visible_tags = release_tokens('\n'.join(lines), '')
    if tuple(c.value for c in visible) != values or visible_tags != tags:
        return (), set()
    return commits, tags


class PublicCandidate(NamedTuple):
    tag: str
    expected: Optional[str]
    history: FrozenSet[str]

    def matches_tag_commit(self, sha):
        if self.expected is not None:
            return sha == self.expected
        return bool(self.history) and sha not in self.history


# 关联项只提供上下文，不决定发行提交。换行不切断声明，句末后的说明也不归到最后一项。
RELEASE_ROLE = re.compile(
    r'候选|本次|当前|目标|最终|待发|新版|唯一提交|发行版提交|本轮发[行布]|'
    r'取用|选用|作为发[行布]|candidate|current|target|\bhead\b', re.I)
ITEM_REFERENCE = re.compile(
    r'前者|后者|二者|两者|[前后上下]一?[项条个笔]|第[一二三四五六七八九十0-9]+[项条个笔次]|'
    r'(?:上述|以上|前述|上面|其中|该|此|前|后)(?:的|一个|一条|一项)?(?:提交|记录|版本|SHA)|'
    r'former|latter', re.I)
ITEM_PREFIX = re.compile(
    r'\x00([^\x00]+)\x00(?:对应的?|已合入|已合并|的?(?:合入|合并)?提交|合入|合并|SHA)?[：:（(]?$')
HISTORY_ROLE = re.compile(r'历史(?:提交|记录|版本)?')
HISTORY_PREFIX = re.compile(HISTORY_ROLE.pattern + r'[：:]?$')
CANDIDATE_FIELD = re.compile(
    r'(?:(?:本次|当前)?候选(?:提交|SHA)?|(?:current)?candidate(?:SHA)?)[：:=]?', re.I)
LINK_LABEL = re.compile(r'\x00[^\x00]*\x00')


def commit_context(card, commits):
    """按原始位置切分，再单独处理各段的格式。链接地址和标题都不参与关联。"""
    text = card['description'][:FIRST_SCREEN]
    if '\x00' in text or '\x01' in text:
        return ()
    parts = []
    start = 0
    for ref in commits:
        parts.append(text[start:ref.start])
        start = ref.end
    parts.append(text[start:])

    def plain(part):
        marked = INLINE_LINK.sub(lambda m: '' if m[0].startswith('!') else '\x00' + m[1] + '\x00', part)
        return re.sub(r'[*_~\x60\\\s\u200b-\u200f\ufeff]', '', marked)

    return tuple(map(plain, parts))


def current_record(prefix, suffix, tag):
    """无上游定位时，首屏须完整符合版本与提交二元组，或带有明确的候选字段。"""
    separators = ' ，,。.;；'
    if (prefix.strip(separators), suffix.strip(separators)) in ((tag, ''), ('', tag)):
        return True

    # 附带链接只允许修饰显式字段。保留分隔，不能把链接两侧的碎片拼成字段名。
    before, after = (LINK_LABEL.sub(' ', part).strip(separators) for part in (prefix, suffix))
    if after == tag:
        field = before
    elif after:
        return False
    elif before.startswith(tag):
        field = before[len(tag):].lstrip(separators)
    elif before.endswith(tag):
        field = before[:-len(tag)].rstrip(separators)
    else:
        return False
    return CANDIDATE_FIELD.fullmatch(field) is not None


def linked_version(parts, tag):
    """版本可在提交任一侧。检查每个版本是否被当作某个关联项的值。"""
    return bool(tag) and any(ITEM_PREFIX.search(prefix) for part in parts for prefix in part.split(tag)[:-1])


def single_candidate(card, commits, tags, *, structured=False):
    """只接受一次出现的当前提交。单个历史项也不能充当发行回执。"""
    if len(commits) != 1 or len(tags) > 1 or (not structured and not tags):
        return None
    parts = commit_context(card, commits)
    if not parts or any(HISTORY_ROLE.search(part) for part in parts):
        return None
    prefix, suffix = parts
    tag = next(iter(tags), '')
    # 结构化发行已有独立的提交依据，可省略版本或附带说明。关联项仍须排除。
    if structured and not ITEM_PREFIX.search(prefix) and not linked_version(parts, tag):
        return commits[0].value
    if current_record(prefix, suffix, tag):
        return commits[0].value


def history_only(card, commits, tag):
    """多项须全部来自同一类清单，每个原始位置有独立归属。"""
    parts = commit_context(card, commits)
    if not parts or len(commits) < 2 or linked_version(parts, tag):
        return False
    labels = set()
    declaration = HISTORY_PREFIX.search(parts[0])
    if declaration:
        if not re.search(r'(?:^|[。！？!?；;：:]|v[0-9]+\.[0-9]+\.[0-9]+)$', parts[0][:declaration.start()]):
            return False
        if any(part.strip('，,、；;') for part in parts[1:-1]):
            return False
        # 只消费直接引出清单的声明。其他历史标记仍可能约束版本，不能一并抹去。
        parts = (parts[0][:declaration.start()], *parts[1:])
    else:
        for prefix in parts[:-1]:
            item = ITEM_PREFIX.search(prefix)
            if not item or item[1].casefold() in labels:
                return False
            labels.add(item[1].casefold())

    # 用原始位置标出每个 SHA，保留首屏中没有 SHA 的指代声明。措辞只能否决。
    for statement in re.split(r'[。！？!?；;]', '\x01'.join(parts)):
        if tag in statement and HISTORY_ROLE.search(statement):
            return False
        if not RELEASE_ROLE.search(statement):
            continue
        if ('\x01' in statement or ITEM_REFERENCE.search(statement)
                or any(label in statement.casefold() for label in labels)):
            return False
    return True


def public_candidate(card):
    """原卡确定版本和候选约束，实际发行提交从项目仓库同名标签解析。"""
    commits, tags = visible_release_refs(card)
    if not commits or len(tags) != 1:
        return None
    tag, = tags
    if not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag) or any(c.value != c.value.lower() for c in commits):
        return None
    expected = single_candidate(card, commits, tags)
    if expected:
        return PublicCandidate(tag, expected, frozenset())
    if history_only(card, commits, tag):
        return PublicCandidate(tag, None, frozenset(c.value for c in commits))


def matches_candidate(card, record):
    if record.get('presentation') == 'project_workflow':
        candidate = public_candidate(card)
        if not candidate or candidate.tag != record['run']['tag']:
            return False
        sha = record['candidate']
        tag_sha = record['run'].get('tag_commit', candidate.expected)
        return tag_sha == sha and candidate.matches_tag_commit(sha)
    if record['action'] == 'github_deployment':
        commits, tags = visible_release_refs(card)
        tag = record['run'].get('tag')
        candidate = single_candidate(card, commits, tags, structured=True)
        return candidate == record['candidate'] and (not tag or not tags or tags == {tag})
    candidate = re.escape(record['candidate'])
    text = (card.get('description') or '')[:FIRST_SCREEN + 1]
    match = re.search(rf'(?<![\w.+-]){candidate}(?![\w.+-])', text, re.ASCII)
    return match and match.end() <= FIRST_SCREEN


def current_decision(config, key, record, seen):
    dependencies = {}

    def dependency(identifier):
        row, _ = cli(config, 'issue', 'get', identifier)
        if (isinstance(row, dict) and row.get('id') == identifier and row.get('workspace_id') == config['workspace_id']
                and seen.remember(seen.issues, identifier, row.get('revision'))):
            dependencies[identifier] = row['revision']
            return row

    if record['source'] == 'binding_user_record' and not original_comment(
            config, key, record['source_ref'], 'member', config['decision_owner_id'],
            record.get('source_revision'), seen):
        return None
    if record.get('presentation') == 'project_workflow':
        run = record['run']
        data = legacy_summary({'功能': '正式发行', '情况': f"{run['repository']} 的 {run['tag']} 等待审核。",
                               '请你': '在 GitHub 核对本次正式发布，批准或退回。'}, 'decision')
    else:
        content = original_comment(config, key, record['comment_id'], 'agent', record['author_id'],
                                   record['comment_revision'], seen)
        data = summary(content or '', 'decision')
        if not data:
            return None
    live, _ = cli(config, 'issue', 'get', key)
    if live.get('id') != key or live.get('workspace_id') != config['workspace_id']:
        return None
    # 恢复执行、撤回等新事实也要先记下，不能只保存最终能投递的卡片。
    if not seen.remember(seen.issues, key, live.get('revision')):
        return None
    if (live['revision'] != record['revision']
            or live.get('description_revision') != record['description_revision']
            or not matches_candidate(live, record)
            or not dependencies_satisfied(live, dependency, lambda: cli(config, 'project', 'list')[0])
            or record.get('dependency_revisions', dependencies) != dependencies
            or live.get('last_activity_at') != record.get('last_activity_at')
            or not live.get('last_activity_at')):
        return None
    # 读卡期间可能换候选、撤回、被处理或过期。来源更新时留到下轮重核。
    if (seen.sources(config).get(key) != record or seen.issues[key] > record['revision']
            or any(seen.issues.get(k, 0) > rev for k, rev in dependencies.items())):
        return None
    if not eligible(config, key, live, record, time.time()):
        return None
    data.update(entry=record['entry'], candidate=record['candidate'])
    return live, data


def project_names(config, issues, events):
    if not any(issues[key].get('project_id') for key, _, _ in events):
        return {}
    projects, _ = cli(config, 'project', 'list')
    return {row['id']: row.get('title') or row.get('name') for row in projects}


def clean_title(title):
    title = re.sub(r'\s+', ' ', title or '').strip()
    return title if title and not PRIVATE_TEXT.search(title) else ''


def issue_base(config):
    base = config['web_url'].rstrip('/')
    parsed = urlsplit(base)
    if (parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or
            parsed.password or parsed.query or parsed.fragment):
        raise Unavailable('Notification Web URL must be an HTTP(S) address without credentials or query')
    return base + '/' + quote(config['workspace_slug'], safe='') + '/issues/'


def markdown_text(value):
    return re.sub(r'([\\\x60*_\[\]{}()#+.!|~=$-])', r'\\\1', escape(value, quote=False))


def issue_url(base, key):
    return quote(base + quote(key, safe=''), safe=':/%[]@!$&+,-.;=_~')


def notification_title(issue, data, projects):
    project = issue.get('project_id')
    name = clean_title(projects.get(project)) or ('项目' if project else '未归属项目')
    title = clean_title(issue.get('title')) or '任务交付'
    parts = (name, data['function'], title) if data else (name, title)
    return '｜'.join(parts) + f'（{issue["identifier"]}）'


def display_sections(data):
    """让预览回执和正式通知共用展示顺序，保留原始摘要的解析顺序。"""
    groups = data['sections'] if data else {}
    if '遇到的问题' not in groups:
        return groups
    return {'遇到的问题': groups['遇到的问题'], '需要你支持': groups['需要你支持'], **groups}


def notification_entry(title, url, kind, data):
    sections = [f'## [{markdown_text(title)}]({url})']
    status = f'**{EVENT_LABEL[kind]}**'
    if not data:
        sections.append(status + ' · 本轮尚无交付摘要。')
        return '\n\n'.join(sections)
    if data['focus']:
        status += ' · ' + markdown_text(data['focus'])
    if data.get('candidate'):
        status += ' · 候选 ' + markdown_text(data['candidate'])
    sections.append(status)
    if data.get('entry') and data['entry'] != url:
        sections.append(f"[打开本次审批]({data['entry']})")
    for name, items in display_sections(data).items():
        lines = []
        for number, (lead, detail) in enumerate(items, 1):
            line = f'**{markdown_text(lead)}**'
            if detail:
                line += ' ' + markdown_text(detail)
            prefix = '> ' if name == '验证情况' else f'{number}. '
            lines.append(prefix + line)
        sections.append(f'### {name}\n\n' + '\n'.join(lines))
    return '\n\n'.join(sections)


def messages(config, issues, events, projects, preview=False):
    if not events:
        return []
    base = issue_base(config)
    groups = {}
    for key, kind, data in events:
        issue = issues[key]
        function = data['function'] if data else clean_title(issue.get('title'))
        title = notification_title(issue, data, projects)
        entry = notification_entry(title, issue_url(base, key), kind, data)
        groups.setdefault(issue.get('project_id'), {}).setdefault(function, []).append(entry)

    prefix = '*通知预览 · 当前任务快照*\n\n' if preview else ''
    chunks, current = [], ''
    for functions in groups.values():
        for entries in functions.values():
            for entry in entries:
                if len((prefix + entry).encode('utf-16-le')) // 2 > 24000:
                    raise Unavailable('A notification entry exceeds the Telegram message limit')
                joined = current + '\n\n---\n\n' + entry if current else entry
                if current and len((prefix + joined).encode('utf-16-le')) // 2 > 3400:
                    chunks.append(prefix + current)
                    current = entry
                else:
                    current = joined
    chunks.append(prefix + current)
    return [{'rich_message': {'markdown': chunk, 'skip_entity_detection': True}} for chunk in chunks]


def telegram_failure(code, body):
    """只保留错误类别，不将请求地址或原始应答写入日志。"""
    body = body if isinstance(body, dict) else {}
    params = body.get('parameters')
    delay = params.get('retry_after') if isinstance(params, dict) else None
    if not positive(code) or code == 408 or not 400 <= code < 500:
        return Unavailable('Telegram 投递结果不明')
    if code == 429 or body.get('error_code') == 429 or positive(delay):
        return ChannelRejected('Telegram 限流', max(60, delay) if positive(delay) else 60)
    if code in (400, 413, 422) and body.get('error_code', code) == code:
        return Rejected('Telegram 拒收该条消息')
    return ChannelRejected('Telegram 通道拒收')


def telegram(config, method, payload):
    values = read_values((Path.home() / '.env').resolve(strict=True),
                         {'MULTICA_TELEGRAM_BOT_TOKEN'})
    token = values.get('MULTICA_TELEGRAM_BOT_TOKEN')
    if not token:
        raise Unavailable('Existing Multica Telegram bot token is unavailable')
    request = urllib.request.Request('https://api.telegram.org/bot' + token + '/' + method,
                                     data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json'})
    proxy_url = config.get('telegram_proxy_url')
    if proxy_url:
        proxy = urlsplit(proxy_url)
        if (proxy.scheme not in {'http', 'https'} or not proxy.hostname or
                proxy.username or proxy.password or proxy.query or proxy.fragment or
                proxy.path not in {'', '/'}):
            raise Unavailable('Telegram proxy must be an HTTP(S) address without credentials or query')
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({'https': proxy_url} if proxy_url else {}))
    try:
        with opener.open(request, timeout=15) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            error = json.load(exc)
        except (OSError, ValueError, TypeError):
            error = {}
        raise telegram_failure(exc.code, error) from None
    except (OSError, ValueError):
        raise Unavailable('Telegram ' + method + ' unavailable or outcome unknown') from None
    if data.get('ok') is False:
        raise telegram_failure(data.get('error_code'), data)
    if data.get('ok') is not True:
        raise Unavailable('Telegram 投递结果不明')
    return data['result']


def send_message(config, message):
    # 格式兼容仅用于显式调用。自动投递不复用历史消息。
    payload = {'text': message} if isinstance(message, str) else message
    payload = {**payload, 'chat_id': config['telegram_chat_id']}
    method = 'sendRichMessage' if 'rich_message' in payload else 'sendMessage'
    if method == 'sendMessage':
        payload['link_preview_options'] = {'is_disabled': True}
    result = telegram(config, method, payload)
    if str(result.get('chat', {}).get('id')) != config['telegram_chat_id']:
        raise Unavailable('Telegram returned an unexpected destination')
    return result


def send(config, message):
    return send_message(config, message)['message_id']


class Observations:
    """按工作区持久保留已见证据。只否决回退，不用缓存授权。"""

    def __init__(self, state):
        self.issues = state.setdefault('revisions', {})
        self.comments = state.setdefault('comment_revisions', {})
        self.closed = state.setdefault('closed_comments', {})
        self.active = state.setdefault('active_requests', {})
        self.withdrawn = state.setdefault('withdrawn', {})
        self.attempts = state.setdefault('run_attempts', {})
        self.suspended = state.setdefault('suspended_requests', {})
        self.failures = state.setdefault('verification_failures', {})
        self.changed = False

    def remember(self, table, key, revision):
        if not positive(revision) or revision < table.get(key, 0):
            return False
        if revision > table.get(key, 0):
            table[key] = revision
            self.changed = True
        return True

    def page(self, rows):
        for key, row in rows.items():
            self.remember(self.issues, key, row.get('revision'))

    def comment(self, key, identifier, revision, closed=False):
        scope = key + '/' + identifier
        if closed:
            self.remember(self.closed, scope, revision)
        return self.remember(self.comments, scope, revision) and revision > self.closed.get(scope, 0)

    def retire(self, key, revision=0):
        previous = self.active.pop(key, None) or self.suspended.pop(key, None)
        if previous:
            self.changed = True
            self.remember(self.withdrawn, previous['token'], max(revision, previous['revision']))

    def current_attempt(self, record):
        """同一仓库的运行号跨重试不变。即使首次、退避或撤回也记住尝试号。"""
        run = record.get('run')
        if record.get('source') != 'live_protection_rule' or not isinstance(run, dict):
            return True
        repo, identifier, attempt = run.get('repository'), run.get('id'), run.get('run_attempt')
        if (not isinstance(repo, str) or not positive(identifier) or not positive(attempt)
                or record.get('source_ref') != f"{repo}:{identifier}:{attempt}:{run.get('environment_id')}"):
            return False
        repository = run.get('repository_id')
        scope = str(repository) if positive(repository) else repo.casefold()
        return self.remember(self.attempts, f'{scope}:{identifier}', attempt)

    def pause(self, key, record):
        # 用核验端时间分隔故障前后的证据。暂存指纹使后续确切撤回仍可封住同版请求。
        stamp = instant(record['checked_at'])
        if not stamp.tzinfo:
            raise Unavailable('接入故障时间缺少时区')
        self.remember(self.failures, key, int(stamp.timestamp() * 1_000_000))
        if key in self.active:
            self.suspended[key] = self.active.pop(key)
            self.changed = True

    def source(self, config, key, record):
        if not same_source_scope(config, key, record):
            self.retire(key)
            return
        # 前置、摘要和原卡分别修订。即使来源中的主卡滞后，也要保留其他对象的新事实。
        dependencies = record.get('dependency_revisions')
        if isinstance(dependencies, dict):
            for dep, version in dependencies.items():
                if dep != key:
                    self.remember(self.issues, dep, version)
        if isinstance(record.get('comment_id'), str):
            self.comment(key, record['comment_id'], record.get('comment_revision'))
        if record.get('source') == 'binding_user_record' and isinstance(record.get('source_ref'), str):
            self.comment(key, record['source_ref'], record.get('source_revision'))
        revision = record.get('revision')
        if not self.remember(self.issues, key, revision):
            return
        token = fingerprint(record)
        if record.get('state') in ('withdrawn', 'approved', 'rejected', 'expired', 'cancelled'):
            if token:
                self.remember(self.withdrawn, token, revision)
            if not token or self.active.get(key, {}).get('token') == token:
                self.retire(key)
        elif token and record.get('state') == 'pending':
            # 列表可能落后于来源。先登记已见请求，是否允许动作另由 eligible 判断。
            if self.withdrawn.get(token, 0) >= revision:
                return
            previous = self.active.get(key) or self.suspended.get(key)
            if previous and previous['token'] != token:
                self.retire(key, revision)
            self.suspended.pop(key, None)
            request = {'token': token, 'revision': revision}
            if self.active.get(key) != request:
                self.active[key] = request
                self.changed = True

    def sources(self, config):
        # 来源读失败时让异常上抛，只有成功读取的完整集合才能表明请求已移除。
        if not config.get('decision_source'):
            return {}
        records = decision_records(config)
        for key in (self.active.keys() | self.suspended.keys()) - records.keys():
            self.retire(key)
        current = {}
        for key, record in records.items():
            if isinstance(record, dict) and record.get('state') == 'unverified':
                if record.get('issue_id') != key or record.get('workspace_id') != config['workspace_id']:
                    raise Unavailable('接入故障标记归属不符')
                self.pause(key, record)
                current[key] = record
                continue
            if same_source_scope(config, key, record):
                if not self.current_attempt(record):
                    continue
                if key in self.failures and record.get('state') == 'pending':
                    try:
                        stamp = instant(record['checked_at'])
                        if not stamp.tzinfo or int(stamp.timestamp() * 1_000_000) <= self.failures[key]:
                            continue
                    except (KeyError, TypeError, ValueError, OverflowError, OSError):
                        continue
            self.source(config, key, record)
            current[key] = record
        return current


def coverage(config, issues, records, defaults, projects):
    """仅报告可观察的接入缺口。没有记录的卡可能是机器等待，不据此请求人工处理。"""
    managed = 'decision_scope' in config
    blocked = [key for key, row in issues.items() if row.get('status') == 'blocked'
               and (not managed or row.get('project_id') in config['decision_scope']['projects'])
               and 'decision' in projects.get(row.get('project_id'), defaults)['events']
               and not re.match(r'^\[KIT-SYNTHETIC:[0-9a-f]{12}\] ', row.get('title') or '')]
    if not blocked:
        return None
    if not config.get('decision_source'):
        reason, recovery = '未配置待决来源', '接入受管核验端的私有 decision_source'
    elif any(isinstance(records.get(k), dict) and records[k].get('state') == 'unverified' for k in blocked):
        reason, recovery = '单卡核验暂时失败', '核对上游诊断，恢复后重新核验两端的当前请求'
    elif not config.get('decision_owner_id'):
        reason, recovery = '缺少接收人绑定', '核对私聊与 Multica 成员的受管绑定'
    elif not positive(config.get('github_user_id')) and any(
            isinstance(records.get(k), dict) and records[k].get('action') == 'github_deployment' for k in blocked):
        reason, recovery = '缺少 GitHub 接收人绑定', '用 --check-access 核实身份后核对受管 github_user_id'
    elif managed:
        store = DecisionStore(config)
        empty = store.recent_empty(store.load())
        now = time.time()
        for key in blocked:
            evidence = records.get(key) or empty.get(key)
            if (not evidence or evidence.get('project_id') != issues[key]['project_id']
                    or not positive(evidence.get('revision')) or evidence['revision'] != issues[key].get('revision')
                    or key in records and not eligible(config, key, issues[key], evidence, now)):
                reason, recovery = '尚无同版有效核验结果', '按受管项目范围重核原卡和当前请求'
                break
        else:
            return None
    elif not records:
        reason, recovery = '空快照无法证明审核覆盖', '核对受管核验端最近一次单卡结果和采集时间'
    else:
        return None
    return dict(state='unverified', owner='运维', reason=reason, recovery=recovery,
                scope='开启待决提醒的 Blocked 卡', scope_count=len(blocked))


def tick(config, state_path, collect=snapshot, deliver=send):
    if 'decision_scope' in config:
        store = DecisionStore(config)
        if state_path != store.state:
            raise Unavailable('受管订阅须使用同目录的固定回执')
        with store.locked():
            return consume(config, state_path, store.receipts(), collect, deliver)
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    if 'decision_identity' in state:
        raise Unavailable('不能用旧订阅处理受管回执')
    return consume(config, state_path, state, collect, deliver)


def consume(config, state_path, state, collect, deliver):
    workspace = config['workspace_id']
    if state.get('workspace_id', workspace) != workspace:
        raise Unavailable('Notification state belongs to a different workspace')
    state['workspace_id'] = workspace
    seen = Observations(state)
    try:
        result = process(config, state_path, state, seen, collect, deliver)
        if seen.coverage != state.get('coverage'):
            state['coverage'] = seen.coverage
            seen.changed = True
            if seen.coverage:
                result['operations'] = seen.coverage
        return result
    finally:
        # 即使后页超时，已确认的更新仍然生效，未完成的快照不能替换原游标。
        if seen.changed:
            private_write(state_path, state)


def process(config, state_path, state, seen, collect, deliver):
    previous = state.get('snapshot', {})
    seen.page(previous.get('issues', {}))
    current = collect(config, previous, seen.page) if collect is snapshot else collect(config, previous)
    seen.page(current['issues'])
    records = seen.sources(config)
    defaults, projects = policies(config)
    seen.coverage = coverage(config, current['issues'], records, defaults, projects)
    if 'snapshot' not in state:
        state.update(snapshot=current, initialized_at=datetime.now(timezone.utc).isoformat())
        seen.changed = True
        return {'initialized': True, 'delivered': 0}

    now = time.time()
    if state.get('retry_at', 0) > now:
        return {'delivered': 0, 'backoff': True}
    retries = {key: until for key, until in state.get('retries', {}).items() if until > now}
    receipts = dict(state.get('receipts', {}))
    delivered = 0
    rejection = None
    deferred = False
    names = None
    for key, record in records.items():
        issue = current['issues'].get(key)
        if not issue or 'decision' not in projects.get(issue.get('project_id'), defaults)['events']:
            continue
        token = eligible(config, key, issue, record, time.time())
        if (not token or token in receipts or record['revision'] < seen.issues.get(key, 0)
                or record['revision'] <= seen.withdrawn.get(token, 0)):
            continue
        legacy = state.get('pending') or state.get('legacy_pending') or {}
        if (record.get('comment_id') in state.get('decisions', {}).get(key, [])
                or record.get('comment_id') in legacy.get('decisions', {}).get(key, [])):
            receipts[token] = {'state': 'legacy'}
            continue
        if retries.get(token, 0) > time.time():
            deferred = True
            continue
        if delivered or rejection:
            time.sleep(1.1)
        if names is None:
            names = project_names(config, current['issues'], [(key, 'decision', None)])
        result = current_decision(config, key, record, seen)
        if not result:
            continue
        live, data = result
        message, = messages(config, {key: live}, [(key, 'decision', data)], names)
        # main 在同一状态文件上持有互斥锁。先落盘再投递，崩溃或回执不明须对账。
        receipts[token] = {'state': 'unknown'}
        state['receipts'] = receipts
        retries.pop(token, None)
        state['retries'] = retries
        private_write(state_path, state)
        try:
            message_id = deliver(config, message)
        except Rejected as exc:
            del receipts[token]
            retries[token] = time.time() + exc.retry_after
            private_write(state_path, state)
            # 同批其他请求仍可送达。最后再报告本次拒收，避免调用者误判全批成功。
            rejection = exc
            continue
        except ChannelRejected as exc:
            del receipts[token]
            state['retry_at'] = time.time() + exc.retry_after
            private_write(state_path, state)
            raise
        receipts[token] = {'state': 'sent', 'message_id': message_id}
        private_write(state_path, state)
        delivered += 1

    # 旧版的延时检查和已渲染批次没有可信请求绑定，隔离留查，绝不直接投递。
    updated = dict(state, snapshot=current)
    if receipts:
        updated['receipts'] = receipts
    if 'retries' in updated:
        updated['retries'] = retries
    updated.pop('retry_at', None)
    if 'pending' in updated:
        updated['legacy_pending'] = updated.pop('pending')
    if updated.get('reviews'):
        updated['reviews'] = {}
    if updated != state:
        state.clear()
        state.update(updated)
        seen.changed = True
    if rejection:
        raise rejection
    if deferred and not delivered:
        return {'delivered': 0, 'backoff': True}
    return {'delivered': delivered}


def rich_nodes(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from rich_nodes(item)
    elif isinstance(value, list):
        for item in value:
            yield from rich_nodes(item)


def rich_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return ''.join(map(rich_text, value))
    if isinstance(value, dict):
        return rich_text(value.get('text', value.get('texts', '')))
    return ''


def preview(config, identifier, summary_file, deliver_preview):
    issue, _ = cli(config, 'issue', 'get', identifier)
    if issue.get('workspace_id') != config['workspace_id']:
        raise Unavailable('Preview issue does not belong to the configured workspace')
    key = issue['id']
    defaults, projects = policies(config)
    policy = projects.get(issue.get('project_id'), defaults)
    if issue['status'] not in policy['review_statuses']:
        raise Unavailable('Preview requires an issue currently awaiting review')
    if summary_file:
        data = summary(summary_file.read_text(), 'review')
        if not data:
            raise Unavailable('Preview file must start with a valid review summary')
    else:
        floor = review_floor(config, key, issue)
        data = next((data for row in reversed(comments_since(config, key, floor))
                     if (data := summary(row.get('content') or '', 'review'))), None)
    issues, events = {key: issue}, [(key, 'review', data)]
    projects = project_names(config, issues, events)
    message, = messages(config, issues, events, projects, preview=True)
    if not deliver_preview:
        print(message['rich_message']['markdown'])
        return
    identity = telegram(config, 'getMe', {})
    if identity.get('username') != config['telegram_bot_username']:
        raise Unavailable('Vault bot does not match the verified native installation')
    result = send_message(config, message)
    blocks = result.get('rich_message', {}).get('blocks', [])
    title = notification_title(issue, data, projects)
    headings = [(row['size'], rich_text(row['text'])) for row in blocks if row.get('type') == 'heading']
    links = [(row['url'], rich_text(row['text'])) for row in rich_nodes(blocks) if row.get('type') == 'url']
    groups = display_sections(data)
    lists = [row['items'] for row in blocks if row.get('type') == 'list']
    bold = {rich_text(row['text']) for row in rich_nodes(blocks) if row.get('type') == 'bold'}
    link_verified = links == [(issue_url(issue_base(config), key), title)]
    layout_verified = (
        link_verified
        and headings == [(2, title), *((3, name) for name in groups)]
        and [len(items) for items in lists] == [len(items) for name, items in groups.items() if name != '验证情况']
        and all(item.get('type') == '1' for items in lists for item in items)
        and {lead for items in groups.values() for lead, _ in items} <= bold
        and ('验证情况' in groups) == any(row.get('type') == 'blockquote' for row in blocks)
    )
    print(json.dumps({'preview_accepted': True, 'message_id': result['message_id'],
                      'issue_link_verified': link_verified, 'layout_verified': layout_verified,
                      'headings': headings}, ensure_ascii=False))
    if not layout_verified:
        raise Unavailable('Preview was accepted but the returned rich text did not match the expected layout')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=CONFIG,
                        help='Private notification configuration file')
    parser.add_argument('--state', type=Path, default=STATE,
                        help='Private notification baseline and delivery state file')
    parser.add_argument('--preview-issue', help='Render the current review notice for this Issue without changing state')
    parser.add_argument('--preview-summary-file', type=Path,
                        help='Supply a reviewed summary for a legacy Issue, for preview only')
    parser.add_argument('--send-preview', action='store_true', help='Send the labeled preview to the verified private chat')
    args = parser.parse_args()
    if (args.preview_summary_file or args.send_preview) and not args.preview_issue:
        parser.error('--preview-summary-file and --send-preview require --preview-issue')
    config = json.loads(args.config.read_text())
    if not config.get('enabled'):
        return
    if not re.fullmatch(r'[1-9][0-9]*', config['telegram_chat_id']):
        raise Unavailable('Only the verified private Telegram destination is supported')
    if 'decision_scope' in config:
        private_directory(args.config.parent)
        if private_json(args.config) != config:
            raise Unavailable('受管配置已变化')
        DecisionStore(config)
    if args.preview_issue:
        preview(config, args.preview_issue, args.preview_summary_file, args.send_preview)
        return
    if 'decision_scope' in config:
        result = tick(config, args.state)
    else:
        args.state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with args.state.with_suffix('.lock').open('a') as lock:
            os.chmod(lock.name, 0o600)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            result = tick(config, args.state)
    if result.get('delivered') or result.get('initialized') or result.get('operations'):
        print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (Unavailable, OSError, ValueError, KeyError, SystemExit) as exc:
        if isinstance(exc, SystemExit):
            raise
        print('Notification check failed: ' + (str(exc) if isinstance(exc, Unavailable)
                                               else type(exc).__name__), flush=True)
        raise SystemExit(1) from None
