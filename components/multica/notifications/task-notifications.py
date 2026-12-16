#!/usr/bin/env python3
"""Send review and decision summaries to the owner's verified Telegram private chat.

Poll one Multica workspace. Read approved summary blocks only for candidate issues.
"""
import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
from html import escape
import json
import os
from pathlib import Path
import re
import subprocess
import time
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
ISSUE_FIELDS = ('identifier', 'title', 'status', 'last_activity_at', 'created_at', 'project_id')
SUMMARY_FIELDS = {
    'review': ('验收摘要', ('功能', '变化', '验证', '请你')),
    'decision': ('待你决策', ('功能', '情况', '请你')),
}
SECTIONS = {
    'review': ('已完成', '遇到的问题', '需要你支持', '验证情况'),
    'decision': ('当前情况', '遇到的问题', '需要你支持', '验证情况'),
}
EVENT_LABEL = {'review': '待验收', 'decision': '待你决策'}
CLOSED = {'done', 'closed', 'cancelled', 'canceled'}
REVIEW_WAIT = 120
# Only the dedicated user-facing lines can be rendered. Drop blocks containing links
# or obvious credential values, even if the source author labeled them for delivery.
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


def snapshot(config, previous):
    issues, offset = {}, 0
    while True:
        page, _ = cli(config, 'issue', 'list', '--limit', '100', '--offset', str(offset),
                      '--fields', ','.join(('id', *ISSUE_FIELDS)))
        rows = page['issues']
        for row in rows:
            issues[row['id']] = {k: row.get(k) for k in ISSUE_FIELDS}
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


def comment_bounds(issue):
    activity = issue.get('last_activity_at') or issue.get('created_at')
    return instant(activity).replace(microsecond=0) if activity else None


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
    # A previous-format comment already supplies the facts. Preserve its wording
    # and use the first sentence as the lead without inferring missing details.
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


def changes(config, before, after, reviews, decisions, now):
    defaults, projects = policies(config)
    events, waiting, seen = [], {}, {}
    for key, issue in after['issues'].items():
        old = before['issues'].get(key, {})
        policy = projects.get(issue.get('project_id'), defaults)
        prior_ids = decisions.get(key, [])
        review = reviews.get(key)
        if 'review' not in policy['events'] or issue['status'] not in policy['review_statuses']:
            review = None
        elif old.get('status') not in policy['review_statuses']:
            review = {'floor': review_floor(config, key, issue).isoformat(),
                      'deadline': now + REVIEW_WAIT}

        decision_floor = None
        if ('decision' in policy['events'] and issue['status'] not in CLOSED
                and old.get('last_activity_at') != issue.get('last_activity_at')):
            decision_floor = comment_bounds(old) or comment_bounds(issue)
        floors = [floor for floor in (instant(review['floor']) if review else None, decision_floor)
                  if floor is not None]
        rows = comments_since(config, key, min(floors)) if floors else []
        if review:
            for row in reversed(rows):
                if instant(row['created_at']) >= instant(review['floor']):
                    data = summary(row.get('content') or '', 'review')
                    if data:
                        events.append((key, 'review', data))
                        break
            else:
                if now >= review['deadline']:
                    events.append((key, 'review', None))
                else:
                    waiting[key] = review
        if decision_floor is not None:
            current_ids = []
            for row in rows:
                if instant(row['created_at']) < decision_floor:
                    continue
                data = summary(row.get('content') or '', 'decision')
                if data:
                    current_ids.append(row['id'])
                    if row['id'] not in prior_ids:
                        events.append((key, 'decision', data))
            prior_ids = current_ids
        if prior_ids:
            seen[key] = prior_ids
    return events, waiting, seen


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
    # Dynamic comment text is data, including Markdown and Telegram HTML syntax.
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
        sections.append(status + ' · 本轮交付摘要缺失，无法判断是否需要你介入。')
        return '\n\n'.join(sections)
    if data['focus']:
        status += ' · ' + markdown_text(data['focus'])
    sections.append(status)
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
        retry_after = 60
        if exc.code == 429:
            try:
                retry_after = max(60, int(json.load(exc).get('parameters', {}).get('retry_after', 60)))
            except (OSError, ValueError, TypeError):
                pass
        raise Unavailable('Telegram request rejected: HTTP ' + str(exc.code), retry_after) from None
    except (OSError, ValueError):
        raise Unavailable('Telegram ' + method + ' unavailable or outcome unknown; batch retained') from None
    if not data.get('ok'):
        raise Unavailable('Telegram did not acknowledge delivery; batch retained')
    return data['result']


def send_message(config, message):
    # Retained batches carry their format; older plain-text and HTML batches
    # still use sendMessage with the payload that was persisted.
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


def tick(config, state_path, collect=snapshot, deliver=send):
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    workspace = config['workspace_id']
    if state.get('workspace_id', workspace) != workspace:
        raise Unavailable('Notification state belongs to a different workspace')
    pending = state.get('pending')
    if not pending:
        current = collect(config, state.get('snapshot', {}))
        if 'snapshot' not in state:
            state = {'workspace_id': workspace, 'snapshot': current,
                     'initialized_at': datetime.now(timezone.utc).isoformat()}
            private_write(state_path, state)
            return {'initialized': True, 'delivered': 0}
        events, reviews, decisions = changes(config, state['snapshot'], current,
                                             state.get('reviews', {}), state.get('decisions', {}), time.time())
        cursor = {'workspace_id': workspace, 'snapshot': current, 'reviews': reviews, 'decisions': decisions}
        projects = project_names(config, current['issues'], events)
        batch = messages(config, current['issues'], events, projects)
        if not batch:
            if any(state.get(key, {}) != value for key, value in cursor.items()):
                state.update(cursor)
                private_write(state_path, state)
            return {'delivered': 0}
        pending = {'messages': batch, 'next': 0, **cursor,
                   'batch_id': hashlib.sha256(json.dumps(batch).encode()).hexdigest()[:12]}
        state['pending'] = pending
        private_write(state_path, state)
    delivered = 0
    if pending.get('retry_at', 0) > time.time():
        return {'delivered': 0, 'backoff': True}
    while pending['next'] < len(pending['messages']):
        if delivered:
            time.sleep(1.1)
        try:
            message_id = deliver(config, pending['messages'][pending['next']])
        except Unavailable as exc:
            pending['retry_at'] = time.time() + exc.retry_after
            private_write(state_path, state)
            raise
        pending['next'] += 1
        state['last_delivery'] = {'message_id': message_id, 'batch_id': pending['batch_id'],
                                  'at': datetime.now(timezone.utc).isoformat()}
        private_write(state_path, state)
        delivered += 1
    for key in ('workspace_id', 'snapshot', 'reviews', 'decisions'):
        if key in pending:
            state[key] = pending[key]
    del state['pending']
    private_write(state_path, state)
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
    if args.preview_issue:
        preview(config, args.preview_issue, args.preview_summary_file, args.send_preview)
        return
    args.state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with args.state.with_suffix('.lock').open('a') as lock:
        os.chmod(lock.name, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        result = tick(config, args.state)
        if result.get('delivered') or result.get('initialized'):
            print(json.dumps(result))


if __name__ == '__main__':
    try:
        main()
    except (Unavailable, OSError, ValueError, KeyError, SystemExit) as exc:
        if isinstance(exc, SystemExit):
            raise
        print('Notification check failed: ' + (str(exc) if isinstance(exc, Unavailable)
                                               else type(exc).__name__), flush=True)
        raise SystemExit(1) from None
