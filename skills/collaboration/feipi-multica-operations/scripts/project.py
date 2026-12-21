#!/usr/bin/env python3
"""查询 Multica 项目与任务，定位并显式启用仓库协作。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from urllib.parse import quote, urlsplit
import uuid


class ContextError(ValueError):
    pass


BEGIN, END = '<!-- multica:begin -->', '<!-- multica:end -->'
KEY_LINE = re.compile(r'^Multica 项目键：`([a-z0-9_-]+)`\s*$', re.MULTILINE)


def in_task():
    # 工作区和个人 CLI 登录同样可由终端指定，不足以识别后台任务。
    return any(os.environ.get(k) for k in (
        'MULTICA_AGENT_ID', 'MULTICA_TASK_ID', 'MULTICA_DAEMON_PORT',
        'MULTICA_TASK_CONFIG_ROOT', 'MULTICA_TASK_ENV_FILE'))


def task_scope(profile=None, workspace_id=None, server_url=None):
    """只核对路由。认证及复用会话的每轮覆盖由官方 CLI 处理。"""
    env = os.environ
    if server_url and env.get('MULTICA_SERVER_URL') and server_url.rstrip('/') != env['MULTICA_SERVER_URL'].rstrip('/'):
        raise ContextError('绑定不能切换当前服务。')
    if not in_task():
        return
    # 没有固定的执行者或 daemon 时，失效的覆盖文件会让 CLI 重新使用个人配置。
    if env.get('MULTICA_TASK_ENV_FILE') and not (env.get('MULTICA_AGENT_ID') or env.get('MULTICA_DAEMON_PORT')):
        raise ContextError('任务文件缺少执行者归属，禁止切换到个人工作区。')
    if profile or (workspace_id and workspace_id != env.get('MULTICA_WORKSPACE_ID')):
        raise ContextError('任务身份不能切换个人 profile、服务或工作区。')


def task_file(path):
    # 只取本轮执行编号，不解析、转发或缓存令牌。
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ContextError('任务文件权限异常。')
            data = json.load(stream)
    except (OSError, ValueError) as exc:
        raise ContextError('无法核验任务文件或权限。') from exc
    if not isinstance(data, dict) or data.get('active') is not True or not isinstance(data.get('env'), dict):
        raise ContextError('任务文件失效。')
    return data['env'].get('MULTICA_TASK_ID')


def task_identity():
    """仅限必须与原卡活动 Run 比对的操作。不能从指派反推自身 Run。"""
    if not in_task():
        return
    env = os.environ
    # 与 CLI 一样，复用会话只认当轮文件中的 Run。不能拿旧环境去否决新一轮。
    turn = env.get('MULTICA_TASK_ENV_FILE')
    run = task_file(turn) if turn else env.get('MULTICA_TASK_ID')
    identity = env.get('MULTICA_WORKSPACE_ID'), env.get('MULTICA_AGENT_ID'), run
    if not all(isinstance(value, str) and value.strip() for value in identity):
        raise ContextError('无法核实工作区、执行人或本轮 Run，未执行接续。')
    return identity


def binary_path():
    return os.environ.get('MULTICA_CLI_PATH') or 'multica'


def machine():
    path = Path(os.environ.get('MULTICA_MACHINE_CONFIG',
                              str(Path.home() / '.config/feipi-multica/machine.json')))
    value = json.loads(path.read_text())
    if value.get('schema') != 1 or not isinstance(value.get('projects'), dict):
        raise ContextError('机器绑定缺少 schema=1 或 projects；请使用 Multica 运维入口配置。')
    task_scope(workspace_id=value.get('workspace_id'), server_url=value.get('server_url'))
    for key in ('server_url', 'app_url'):
        url = urlsplit(value.get(key, ''))
        if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ContextError(key + ' 必须是无凭据、无查询参数的 HTTP(S) 地址。')
    if not value.get('workspace_id') or (not in_task() and not value.get('profile')):
        raise ContextError('机器绑定缺少 workspace_id 或 profile。')
    return value


def cli(config, *args):
    task_scope(workspace_id=config.get('workspace_id'), server_url=config.get('server_url'))
    command = [binary_path()]
    if not in_task() and config.get('profile'):
        command += ['--profile', config['profile']]
    # 终端使用 CLI 自己的 profile。目录映射无权为它另指定服务地址。
    if config.get('_explicit'):
        command += ['--workspace-id', config['workspace_id']]
    return run_json(command, args)


def run_json(command, args):
    result = subprocess.run([*command, *map(str, args), '--output', 'json'],
                            capture_output=True, text=True, timeout=30)
    if result.returncode:
        error = result.stderr.lower()
        kind, advice = 'cli', '核对该子命令帮助和服务状态'
        for patterns, category, next_step in (
                (('agent execution context requires', 'unauthorized', 'not signed in', 'not authenticated', 'task token was rejected', '尚未登录', 'task token 已被拒绝'), 'authentication', '核对当前身份；后台不回退个人凭据'),
                (('forbidden', 'not have permission', '无权访问'), 'permission', '核对当前身份对目标项目的权限'),
                (('unknown flag', 'unknown command'), 'unsupported', '核对已安装 CLI 版本和子命令帮助'),
                (('connection refused', 'could not reach', '无法访问 multica'), 'connection', '检查所选服务地址和连通性'),
                (('request conflict', '请求冲突'), 'conflict', '读回目标并核对并发变更'),
                (('no server configured',), 'configuration', '选择已配置的 CLI profile'),
                (('not found', '未找到请求的资源'), 'not-found', '核对目标 UUID 和所属工作区')):
            if any(pattern in error for pattern in patterns):
                kind, advice = category, next_step
                break
        raise ContextError('Multica ' + ' '.join(args[:2]) + ' 失败 [' + kind + ']（退出码 '
                           + str(result.returncode) + '）；' + advice + '。')
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise ContextError('原生 CLI 没有返回有效 JSON。') from exc


def within(path, root):
    return path == root or root in path.parents


def git_paths(directory):
    result = subprocess.run(['git', '-C', str(directory), 'rev-parse', '--show-toplevel', '--git-common-dir'],
                            capture_output=True, text=True, timeout=5)
    if result.returncode:
        return None, None
    top, common = result.stdout.strip().splitlines()
    common = (directory / common).resolve()
    # 仅识别原生 worktree；不能按同名目录或相同 origin 猜测绑定。
    main = common.parent if common.name == '.git' else None
    return Path(top).resolve(), main


def locate(config, directory, key=None):
    current = Path(directory).expanduser().resolve(strict=True)
    if not current.is_dir():
        raise ContextError('当前路径不是目录。')
    top, main = git_paths(current)
    matches = []
    for name, binding in config['projects'].items():
        if key and name != key:
            continue
        for role in ('root', 'release'):
            if not binding.get(role):
                continue
            root = Path(binding[role]).expanduser().resolve()
            if within(current, root):
                if top and within(top, root) and top != root:
                    continue  # 嵌套 Git 仓库须独立绑定，不能借用外层项目。
                matches.append((name, binding, role, root, root))
            elif top and main == root:
                matches.append((name, binding, role + '-worktree', root, top))
    if len(matches) != 1:
        raise ContextError('当前目录没有唯一项目绑定；核对 machine.json 的 projects，歧义时指定 --project 项目键。')
    name, binding, role, root, entry_root = matches[0]
    if not re.fullmatch('[a-z0-9_-]+', name) or not binding.get('id'):
        raise ContextError('项目键或项目 ID 无效。')
    entry = entry_root / 'AGENTS.md'
    content = entry.read_text() if entry.exists() else ''
    keys = KEY_LINE.findall(content)
    if keys and keys != [name]:
        raise ContextError('仓库 AGENTS.md 的项目键与目录绑定不一致或重复。')
    return {'directory': str(current), 'directory_role': role, 'bound_root': str(root),
            'entry_file': str(entry), 'project_key': name, 'project_id': binding['id'],
            'enabled': keys == [name]}


def bound_project(config, directory, key=None):
    value = locate(config, directory, key)
    # 检查当前 CLI 工作区，而非仅证明能够读取另一个指定工作区。
    workspace = cli(config, 'workspace', 'get')
    if workspace.get('id') != config['workspace_id'] or not workspace.get('slug'):
        raise ContextError('CLI 当前工作区与机器绑定不一致；未切换工作区、未发送写入。')
    project = cli(config, 'project', 'get', value['project_id'])
    if project.get('id') != value['project_id'] or project.get('workspace_id') != workspace['id']:
        raise ContextError('服务端项目身份与本机绑定不一致。')
    value.update(workspace_id=workspace['id'], project_title=project.get('title'),
                 workspace_url=config['app_url'].rstrip('/') + '/' + quote(workspace['slug'], safe=''))
    value['project_url'] = value['workspace_url'] + '/projects/' + quote(value['project_id'], safe='')
    if not in_task():
        value['profile'] = config['profile']
    value['notice'] = '项目身份已核实；复用以上 ID/URL，不为定位项目扫描客户端、会话、记忆或凭据目录。主动协作仍须遵守仓库限定的客户端和工作范围。'
    return value, project


def context(config, directory, key=None):
    return bound_project(config, directory, key)[0]


def native_workspace(profile, workspace_id, *, details=False):
    task_scope(profile, workspace_id)
    if in_task():
        workspace_id = os.environ.get('MULTICA_WORKSPACE_ID')
    binary = binary_path()
    command = [binary] + (['--profile', profile] if profile else [])
    if workspace_id:
        command += ['--workspace-id', workspace_id]
    # 已有任务工作区时，直接核对目标对象的 workspace_id。仅目录页展示名称和 slug。
    if in_task() and workspace_id and not details:
        return {'id': workspace_id}, lambda *args: run_json(command, args)
    workspace = run_json(command, ('workspace', 'get'))
    if not isinstance(workspace, dict) or not workspace.get('id') or (workspace_id and workspace['id'] != workspace_id):
        raise ContextError('无法核实所选工作区的身份。')
    workspace = {k: workspace.get(k) for k in ('id', 'name', 'slug')}
    pinned = [binary] + (['--profile', profile] if profile else []) + ['--workspace-id', workspace['id']]
    return workspace, lambda *args: run_json(pinned, args)


PROJECT_FIELDS = ('id', 'title', 'status', 'lead_id', 'lead_type', 'start_date',
                  'due_date', 'issue_count', 'done_count', 'resource_count', 'updated_at')


def project_summary(item, workspace_id, project_id=None):
    if (not isinstance(item, dict) or not item.get('id') or item.get('workspace_id') != workspace_id
            or (project_id is not None and item['id'] != project_id)):
        raise ContextError('服务端返回的项目身份与请求范围不一致。')
    return {k: item.get(k) for k in PROJECT_FIELDS}


def catalog(workspace, query, status=None):
    args = ('--status', status) if status else ()
    rows = query('project', 'list', *args)
    if not isinstance(rows, list):
        raise ContextError('原生 CLI 没有返回预期的项目清单。')
    return {'workspace': workspace, 'projects': [project_summary(p, workspace['id']) for p in rows]}


def overview(ctx, item, query, limit, offset, status, resources, full_description):
    summary = project_summary(item, ctx['workspace_id'], ctx['project_id'])
    summary['description'], summary['description_truncated'] = clip(
        item.get('description'), sys.maxsize if full_description else 1600)
    if ctx.get('project_url'):
        summary['url'] = ctx['project_url']
    page = issue_page(query, ctx, limit, offset, status)
    result = {'workspace_id': ctx['workspace_id'], 'project': summary,
              'issue_page': {'issues': [issue_summary(ctx, row) for row in page['issues']],
                             'total': page.get('total'), 'offset': offset, 'status_filter': status,
                             'has_more': page['has_more'], 'next_offset': page['next_offset']}}
    if resources:
        rows = query('project', 'resource', 'list', ctx['project_id'])
        if not isinstance(rows, list):
            raise ContextError('原生 CLI 没有返回预期的项目资源清单。')
        result['resources'] = []
        for row in rows:
            if (not isinstance(row, dict) or not row.get('id') or row.get('project_id') != ctx['project_id']
                    or row.get('workspace_id') != ctx['workspace_id']):
                raise ContextError('服务端返回的资源不属于当前项目或工作区。')
            result['resources'].append({k: row.get(k) for k in ('id', 'resource_type', 'label', 'resource_ref')})
    return result


def issue_summary(ctx, issue):
    if (not isinstance(issue, dict) or not issue.get('id') or issue.get('project_id') != ctx['project_id']
            or issue.get('workspace_id') != ctx['workspace_id']):
        raise ContextError('Issue 不属于当前项目或工作区；拒绝关联。')
    result = {k: issue.get(k) for k in ('id', 'identifier', 'title', 'status', 'assignee_id', 'parent_issue_id', 'updated_at')}
    if ctx.get('workspace_url'):
        result['url'] = ctx['workspace_url'] + '/issues/' + quote(issue['id'], safe='')
    return result


def issue_page(query, ctx, limit, offset, status=None):
    fields = 'id,identifier,title,status,status_category,assignee_id,parent_issue_id,updated_at,project_id,workspace_id'
    args = ('--status', status) if status else ()
    page = query('issue', 'list', '--project', ctx['project_id'], '--fields', fields,
                 '--limit', limit, '--offset', offset, *args)
    if not isinstance(page, dict) or not isinstance(page.get('issues'), list) or not isinstance(page.get('has_more'), bool):
        raise ContextError('原生 CLI 没有返回完整的 Issue 分页信息。')
    if page['has_more'] and not page['issues']:
        raise ContextError('分页返回空页但仍声明更多数据，不能确认查询完整。')
    return {**page, 'next_offset': offset + len(page['issues']) if page['has_more'] else None}


def find(config, ctx, query, limit, offset):
    page = issue_page(lambda *args: cli(config, *args), ctx, limit, offset)
    rows = page['issues']
    # 不把模糊匹配或一页无结果视为确定不存在；不自动创建或合并 Issue。
    matches = [issue_summary(ctx, item) for item in rows
               if not query or query.casefold() in ((item.get('title') or '') + ' ' + (item.get('identifier') or '')).casefold()]
    return {'project_url': ctx.get('project_url'), 'issues': matches, 'match_scope': 'title-and-identifier',
            'scanned': len(rows), 'offset': offset, 'has_more': page['has_more'],
            'next_offset': page['next_offset'],
            'notice': '标题匹配只用于找候选；分页未读完不能认定不存在，候选需 read 核对范围。'}


PR_EVENTS = ('checks', 'merged', 'conflicts')
ISSUE_STATES = ('done', 'ended', 'in_review', 'blocked')


def wakeup_deadline(value):
    if isinstance(value, str) and re.fullmatch(
            r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)', value):
        try:
            return datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            pass
    return None


def wakeup_validity(rule, condition, deadline, now):
    if rule.get('timed_out_at') or rule.get('disabled_at') or (deadline and deadline <= now):
        return 'expired'
    if rule.get('last_error') or rule.get('paused_reason'):
        return 'unavailable'
    if condition['type'] not in ('pull_request', 'other_issue'):
        return 'unknown'
    # 条件事件的 next_fire_at 是平台下次求值时间，不能与定时规则的输入混淆。
    incompatible = ('filter_task_id', 'filter_agent_id', 'filter_actor_id', 'filter_actor_type',
                    'interval_seconds', 'cron_expression', 'at', 'after_seconds')
    if (not deadline or rule.get('kind') != 'event' or rule.get('on_timeout') not in ('wake', 'end')
            or rule.get('event_types') not in (None, [])
            or any(rule.get(k) is not None for k in incompatible)):
        return 'invalid'
    mode, limit = rule.get('mode'), rule.get('max_fires')
    if mode == 'once':
        if limit is not None:
            return 'invalid'
        limit = 1
    elif mode != 'continuous' or type(limit) is not int or not 1 <= limit <= 1000:
        return 'invalid'
    raw = rule['condition']
    if condition['type'] == 'pull_request':
        if not condition['event'] or raw.keys() - {'type', 'event'}:
            return 'invalid'
    elif (not condition['state'] or not condition['issue_id'] or condition['issue_id'] == rule['issue_id']
          or raw.keys() - {'type', 'issue_id', 'state', 'identifier'}):
        return 'invalid'
    count = rule.get('fire_count')
    if count is None:
        return 'unknown'
    return 'current' if type(count) is int and 0 <= count < limit else 'invalid'


def wakeup_uuid(value):
    """只投影平台的完整 UUID，不回显任意文本或嵌套字段。"""
    if not isinstance(value, str) or len(value) != 36:
        return None
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        return None
    return str(parsed) if parsed.int and str(parsed) == value.lower() else None


def wakeup_summary(rule, now):
    """只投影接手证据。有效期和条件结构不能证明事件已发生。"""
    def choice(value, options):
        return value if value in options else None

    raw = rule.get('condition')
    raw = raw if isinstance(raw, dict) else {}
    kind = choice(raw.get('type'), ('pull_request', 'other_issue', 'children_done', 'issue_field', 'blockers_done'))
    condition = dict(type=kind, issue_id=None, state=None, event=None)
    if kind == 'pull_request':
        condition['event'] = choice(raw.get('event'), (*PR_EVENTS, 'checks_finished'))
    elif kind == 'other_issue':
        condition['state'] = choice(raw.get('state'), ISSUE_STATES)
        condition['issue_id'] = wakeup_uuid(raw.get('issue_id'))
    deadline = wakeup_deadline(rule.get('expires_at'))
    events = rule.get('event_types')
    if isinstance(events, list):
        events = [e for e in events if isinstance(e, str) and len(e) <= 128 and re.fullmatch(
            r'(task|issue|comment|attachment|reaction)\.[a-z_]+', e)]
    else:
        events = None
    evidence = {k: wakeup_uuid(rule.get(k)) for k in ('id', 'agent_id', 'filter_task_id', 'source_task_id')}
    validity = wakeup_validity(rule, condition, deadline, now)
    return dict(evidence, kind=choice(rule.get('kind'), ('event', 'at', 'every', 'cron')),
                mode=choice(rule.get('mode'), ('once', 'continuous')), event_types=events,
                expires_at=rule['expires_at'] if deadline else None,
                on_timeout=choice(rule.get('on_timeout'), ('wake', 'end')), condition=condition,
                validity=validity if evidence['id'] and evidence['agent_id'] else 'invalid')


def wait_route(result, expect_issue, expect_pr, receiver):
    """仅核对入口，不能判断上游交付、特定 PR 或授权。"""
    if (not result['relations_complete'] or result['status'] in ('done', 'cancelled')
            or result['status_category'] in ('done', 'closed')):
        return 'unknown'
    if expect_issue and result['status'] != 'backlog' and any(
            b['id'] == expect_issue[0] for b in result['waiting_for']):
        result['checks'].append('已有同一上游的原生前置，不叠加唤醒，解阻后另验交付')
        if not result['assignee_id'] or result['assignee_type'] not in ('agent', 'squad'):
            return 'unknown'
        if receiver and (result['assignee_type'] != 'agent' or receiver != result['assignee_id']):
            return 'mismatch'
        return 'native' if expect_issue[1] in ('done', 'ended') else 'mismatch'
    if not receiver and result['assignee_type'] == 'agent':
        receiver = result['assignee_id']
    matches = []
    for rule in result['wakeups']:
        if rule['validity'] != 'current':
            continue
        condition = rule['condition']
        if expect_issue:
            same = (condition['type'] == 'other_issue'
                    and (condition['issue_id'], condition['state']) == tuple(expect_issue))
        else:
            event = condition['event']
            same = (condition['type'] == 'pull_request'
                    and ('checks' if event == 'checks_finished' else event) == expect_pr)
        if same:
            matches.append(rule)
    if len(matches) > 1:
        return 'ambiguous'
    if matches and matches[0]['agent_id'] == receiver:
        return 'condition'
    return 'mismatch'


def handoff(config, ctx, issue, *, expect_issue=None, expect_pr=None, receiver=None, item=None, history_required=False):
    """只查本卡的原生关系与接手证据，不派发、不自动推定验收成功。"""
    if item is None:
        item = cli(config, 'issue', 'get', issue)
    result = issue_summary(ctx, item)
    key = item['id']
    if issue not in (key, item.get('identifier')):
        raise ContextError('工单编号与实际返回不符。')

    def rows(*args):
        data = cli(config, 'issue', *args)
        if not isinstance(data, list) or any(
                not isinstance(r, dict) or not r.get('id') or r.get('issue_id') != key
                or r.get('workspace_id') != ctx['workspace_id'] for r in data):
            raise ContextError('无法确认执行或唤醒记录归属。')
        return data

    blockers = item.get('blocked_by', [])
    if not isinstance(blockers, list) or not all(isinstance(b, dict) for b in blockers):
        raise ContextError('阻塞关系格式异常。')
    pending = [b for b in blockers if b.get('closed') is not True]
    complete = ('blocked_by' in item and type(item.get('blocked_count')) is int
                and all(isinstance(b.get('id'), str) and b['id'] and b.get('closed') is False
                        and b.get('via') in ('manual', 'stage') for b in pending)
                and len({b['id'] for b in pending}) == item.get('blocked_count'))
    active = rows('runs', key, '--active')
    rules = rows('wakeup', 'list', key)
    history = [] if active and not history_required else rows('runs', key)
    last = history[0] if history else {}
    now = datetime.now(timezone.utc)
    result.update(assignee_type=item.get('assignee_type'), revision=item.get('revision'),
                  status_category=item.get('status_category'),
                  blocked_count=item.get('blocked_count'), relations_complete=complete,
                  waiting_for=[{k: b.get(k) for k in ('id', 'identifier', 'via', 'status')} for b in pending],
                  active_runs=[{k: r.get(k) for k in ('id', 'agent_id', 'status')} for r in active],
                  last_run={k: last.get(k) for k in ('id', 'agent_id', 'status', 'attempt',
                                                     'max_attempts', 'failure_reason')} if last else None,
                  wakeups=[wakeup_summary(r, now) for r in rules if r.get('enabled') is True])
    checks = []
    if active:
        checks.append('已有在途 Run，核对本轮身份，不重复派发')
    if not complete:
        checks.append('前置不可见或计数不符，先核实关系')
    if item['status'] == 'backlog':
        checks.append('Backlog 不走系统解阻，区分仅登记与已承诺等待，核对单卡条件')
    elif item.get('status_category') not in ('done', 'closed'):
        if not item.get('assignee_id') or item.get('assignee_type') not in ('agent', 'squad'):
            checks.append('缺少原生接手席，成员通知不会启动 Agent')
        elif pending:
            checks.append('等待系统解阻，取消或移除仍需核验交付')
        elif item['status'] == 'blocked':
            checks.append('核对外部等待、原阶段和恢复证据')
    if last.get('status') == 'failed':
        attempt, limit = last.get('attempt'), last.get('max_attempts')
        if isinstance(limit, int) and isinstance(attempt, int) and attempt >= limit > 0:
            checks.append('最近一次运行重试耗尽，核对候选和失败原因后交协调席排障')
        else:
            checks.append('核对平台重试与后继，不自动补发')
    if history_required:
        result['last_terminal'] = next(({k: r.get(k) for k in ('id', 'agent_id', 'status', 'completed_at')}
                                        for r in history if r.get('status') in
                                        ('completed', 'succeeded', 'failed', 'cancelled', 'canceled')), None)
    result['checks'] = checks
    if expect_issue or expect_pr:
        result['wait_route'] = wait_route(result, expect_issue, expect_pr, receiver)
    return result


def clip(value, limit):
    text = value or ''
    return text[:limit], len(text) > limit


def source_post(config, issue, source):
    """同一根评论分别从索引取活动信息、从原帖取未截断的内容。"""
    with ThreadPoolExecutor(max_workers=2) as pool:
        index = pool.submit(cli, config, 'issue', 'comment', 'list', issue, '--roots-only', '--summary')
        posts = cli(config, 'issue', 'comment', 'list', issue, '--thread', source, '--tail', '0')
        rows = index.result()
    roots = [row for row in rows if row['id'] == source]
    if len(roots) != 1 or len(posts) != 1:
        raise ContextError('未找到唯一根评论和原帖，请复核线程。')
    root, post = roots[0], posts[0]
    if (any(row.get('issue_id') != issue or row.get('parent_id') or row.get('deleted_at') for row in (root, post))
            or any(row.get('workspace_id', config['workspace_id']) != config['workspace_id'] for row in (root, post))
            or ('source_task_id' in root and 'source_task_id' in post and root['source_task_id'] != post['source_task_id'])
            or (not root.get('content_truncated') and root.get('content') != post.get('content'))
            or any(not post.get(k) or post[k] != root.get(k)
                   for k in ('id', 'author_type', 'author_id', 'revision', 'created_at'))
            or post.get('content_truncated') or not isinstance(post.get('content'), str)):
        raise ContextError('原帖归属、修订或完整性无法确认，请回查。')
    return rows, post, [k for k in ('last_activity_at', 'reply_count') if root.get(k) is None]


def read(config, ctx, issue, thread=None, limit=5, full_description=False, with_runs=False, *, item=None, source=None):
    if item is None:
        item = cli(config, 'issue', 'get', issue)
    value = issue_summary(ctx, item)
    value['description'], value['description_truncated'] = clip(item.get('description'),
                                                               sys.maxsize if full_description else 1600)
    if with_runs:
        runs = cli(config, 'issue', 'runs', item['id'], '--active')
        value['active_runs'] = [{k: run.get(k) for k in ('id', 'agent_id', 'status', 'trigger_comment_id', 'started_at')} for run in runs]
    args = ('--thread', thread, '--tail', str(limit)) if thread else ('--roots-only', '--summary')
    if source:
        comments, value['source'], value['missing_activity_fields'] = source_post(config, item['id'], source)
    else:
        comments = cli(config, 'issue', 'comment', 'list', item['id'], *args)
    comments.sort(key=lambda c: (c.get('last_activity_at') or c.get('created_at') or '', c['id']), reverse=True)
    selected = comments  # 根索引保留所有轻量摘要；limit 仅限制展开线程的回复。
    value['comments'] = []
    for c in selected:
        text, truncated = clip(c.get('content'), 1600 if thread else 360)
        value['comments'].append({**{k: c.get(k) for k in ('id', 'parent_id', 'author_type', 'source_task_id',
                                                          'created_at', 'last_activity_at', 'reply_count')},
                                  'content': text, 'content_truncated': truncated or bool(c.get('content_truncated')),
                                  'attachments': [{k: a.get(k) for k in ('id', 'filename')} for a in c.get('attachments') or []]})
    value['comments_mode'] = 'thread-tail' if thread else 'all-root-previews'
    value['comments_may_be_incomplete'] = bool(thread or value.get('missing_activity_fields')) or any(
        c.get('content_truncated') or c.get('reply_count') for c in value['comments'])
    value['read_more'] = '按评论 ID 使用 read ISSUE --thread ID；完整需求用 --full-description；完整线程/更早评论用原生 CLI 游标。'
    return value


def enable(ctx, apply=False):
    if in_task():
        raise ContextError('后台任务不能修改仓库协作入口。')
    path = Path(ctx['entry_file'])
    if path.is_symlink():
        raise ContextError('AGENTS.md 是符号链接，需在真实规则维护源手工接入。')
    old = path.read_bytes() if path.exists() else b''
    content = old.decode('utf-8')
    block = (BEGIN + '\n## Multica 任务协作\n\nMultica 项目键：`' + ctx['project_key'] + '`\n\n'
             '本项目的实质执行工作使用 $feipi-multica-operations，先解析当前目录与项目，'
             '查询并关联已有 Issue，再在开始、范围或阻塞变化、交付时回写。普通咨询和仅讨论方案不建任务。'
             '当前聊天执行不另派后台；派发须有明确授权。项目自身的验收与 Git 规则继续有效。\n' + END + '\n')
    if BEGIN in content or END in content:
        if content.count(BEGIN) != 1 or content.count(END) != 1 or content.index(BEGIN) > content.index(END):
            raise ContextError('现有 Multica 入口块不完整，请先核对，未覆盖原文件。')
        if not ctx['enabled']:
            raise ContextError('现有 Multica 入口块缺少有效项目键，请在规则维护源核对。')
        old_block = block.replace('$feipi-multica-operations', 'feipi-multica-manage-tasks Skill')
        if old_block not in content:
            return {'entry_file': str(path), 'changed': False, 'enabled': True}
        updated = content.replace(old_block, block, 1)
        preview = {'replace': block}
    elif ctx['enabled']:
        return {'entry_file': str(path), 'changed': False, 'enabled': True}
    else:
        updated = content + ('\n\n' if old else '') + block
        preview = {'append': block}
    result = {'entry_file': str(path), 'project_url': ctx['project_url'], 'changed': True,
              'applied': apply, **preview}
    if apply:
        backup_root = Path(os.environ.get('MULTICA_ENTRY_BACKUPS',
                                         str(Path.home() / '.local/state/multica/entry-backups')))
        backup_root.mkdir(parents=True, mode=0o700, exist_ok=True)
        backup = backup_root / (str(uuid.uuid4()) + '.md')
        with backup.open('xb') as stream:
            os.chmod(backup, 0o600)
            stream.write(old)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.multica-entry-')
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(updated.encode('utf-8'))
            os.chmod(tmp, stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644)
            if (path.read_bytes() if path.exists() else b'') != old:
                raise ContextError('AGENTS.md 已被其他操作修改，未覆盖。')
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        result['backup'] = str(backup)
    return result


def full_uuid(value):
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise argparse.ArgumentTypeError('需要完整 UUID；先查清单核对目标。') from exc


def project_query(args):
    if args.action == 'overview' and not args.project_id:
        if args.profile or args.workspace_id:
            raise ContextError('按目录查询使用机器绑定；指定 profile 或工作区时须提供项目 UUID。')
        config = machine()
        ctx, item = bound_project(config, args.directory or '.', args.project)
        query = lambda *params: cli(config, *params)
    else:
        if args.action == 'overview' and (args.directory or args.project):
            raise ContextError('项目 UUID 与目录绑定二选一。')
        workspace, query = native_workspace(args.profile, args.workspace_id, details=args.action == 'projects')
        if args.action == 'projects':
            return catalog(workspace, query, args.status)
        ctx = {'workspace_id': workspace['id'], 'project_id': args.project_id}
        item = query('project', 'get', args.project_id)
    return overview(ctx, item, query, args.limit, args.offset, args.issue_status,
                    args.resources, args.full_description)


def explicit_project(profile, workspace_id, project_id):
    workspace, query = native_workspace(profile, workspace_id)
    item = query('project', 'get', project_id)
    project_summary(item, workspace['id'], project_id)
    config = {'profile': profile, 'workspace_id': workspace['id'], '_explicit': True}
    return config, {'workspace_id': workspace['id'], 'project_id': project_id,
                    'enabled': False, 'source': 'explicit-platform-project'}


def assessment(data):
    """只根据可见运行证据分类。业务验收和恢复决定由调用者处理。"""
    if data['active_runs']:
        return '运行中'
    if data.get('status_category') in ('done', 'closed', 'canceled', 'cancelled'):
        return '已结束'
    if not data['relations_complete']:
        return '依赖未知'
    if data['waiting_for']:
        return '等待依赖'
    if any(w['validity'] in ('invalid', 'expired', 'unavailable') for w in data['wakeups']):
        return '唤醒异常'
    if data['wakeups']:
        return '已配置唤醒，待核实' if any(w['validity'] != 'current' for w in data['wakeups']) else '等待事件'
    if (data.get('last_run') or {}).get('status') == 'failed':
        return '最近运行失败'
    if data.get('status_category') == 'blocked':
        return '阻塞待核实'
    if data.get('assignee_type') in ('user', 'member'):
        return '人工负责'
    return '暂无在途运行，待核实'


def diagnose(a, config, ctx, item):
    data = handoff(config, ctx, a.issue, item=item, history_required=True)
    details = read(config, ctx, a.issue, a.thread, a.limit, a.full_description, item=item, source=getattr(a, "source", None))
    if not a.thread:
        details['comments_omitted'] = max(0, len(details['comments']) - a.limit)
        details['comments'] = details['comments'][:a.limit]
        details['comments_may_be_incomplete'] |= bool(details['comments_omitted'])
    project = cli(config, 'project', 'get', ctx['project_id'])
    project_summary(project, ctx['workspace_id'], ctx['project_id'])
    workflow = None
    if project.get('workflow_id'):
        wf = cli(config, 'workflow', 'get', project['workflow_id'])
        if wf.get('workspace_id') != ctx['workspace_id'] or wf.get('id') != project['workflow_id']:
            raise ContextError('工作流归属不符。')
        workflow = {k: wf.get(k) for k in ('id', 'name')}
    return dict(details, **data, project=project['title'], workflow=workflow,
                stage=item.get('status_name'), assessment=assessment(data))


def health(profile, workspace_id):
    workspace, query = native_workspace(profile, workspace_id)
    config = dict(profile=profile, workspace_id=workspace['id'], _explicit=True)
    projects = catalog(workspace, query)['projects']

    def inspect_project(project):
        ctx = dict(project_id=project['id'], workspace_id=workspace['id'])
        seen, counts, findings = set(), Counter(), []
        report = dict(project=project['title'], project_id=project['id'], counts=counts, findings=findings)
        try:
            total = None
            while True:
                page = issue_page(query, ctx, 100, len(seen))
                if total is None:
                    total = page.get('total')
                if page.get('total') != total:
                    raise ContextError('分页时工单数量变化')
                for row in page['issues']:
                    card = issue_summary(ctx, row)
                    if card['id'] in seen:
                        raise ContextError('分页返回重复工单')
                    seen.add(card['id'])
                    category = row.get('status_category')
                    if category in ('done', 'closed', 'canceled', 'cancelled', 'backlog'):
                        counts[category] += 1
                        continue
                    try:
                        evidence = handoff(config, ctx, card['id'])
                        state = assessment(evidence)
                        counts[state] += 1
                        if state not in ('运行中', '已结束', '等待事件'):
                            findings.append(dict(issue=evidence['identifier'], state=state,
                                                 status=evidence['status'], last_run=evidence['last_run'],
                                                 waiting_for=evidence['waiting_for'], wakeups=evidence['wakeups']))
                    except (ValueError, OSError, subprocess.TimeoutExpired):
                        counts['未知'] += 1
                        findings.append(dict(issue=card['identifier'], state='读取失败'))
                if not page['has_more']:
                    break
            if total is not None and total != len(seen):
                raise ContextError('分页数量不符')
        except (ValueError, OSError, subprocess.TimeoutExpired):
            report['error'] = '项目分页失败或范围变化，需复核'
        report['scanned'] = len(seen)
        return report

    with ThreadPoolExecutor(max_workers=5) as pool:
        reports = list(pool.map(inspect_project, projects))
    return dict(workspace=workspace, projects=reports, scanned=sum(r['scanned'] for r in reports),
                complete=all('error' not in r and not r['counts']['未知'] for r in reports))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('context', 'find', 'read', 'handoff', 'enable'):
        p = sub.add_parser(action)
        p.add_argument('--directory', default='.', help='实际工作目录，默认当前目录')
        p.add_argument('--project', help='机器 projects 中的逻辑键；仍核对目录归属')
        if action != 'enable':
            p.add_argument('--project-id', type=full_uuid, help='明确的平台项目 UUID；无需目录映射')
            p.add_argument('--profile', help='已配置的 CLI profile；后台不允许切换')
            p.add_argument('--workspace-id', type=full_uuid, help='明确的工作区 UUID')
        if action == 'find':
            p.add_argument('--query', default='', help='当前页的标题/编号包含匹配，不是语义去重')
            p.add_argument('--limit', type=int, default=50, choices=range(1, 101), metavar='1..100')
            p.add_argument('--offset', type=int, default=0)
        if action in ('read', 'handoff'):
            p.add_argument('issue')
        if action == 'handoff':
            expected = p.add_mutually_exclusive_group()
            expected.add_argument('--expect-issue', nargs=2, metavar=('UUID', 'STATE'),
                                  help='核对上游原生依赖或指定工单状态，状态取 ' + '/'.join(ISSUE_STATES))
            expected.add_argument('--expect-pr', choices=PR_EVENTS, help='只核对本卡任一直接关联 PR 的事件')
            p.add_argument('--expect-agent', type=full_uuid, help='指定唤醒接收人，默认本卡受派 Agent')
        if action == 'read':
            selection = p.add_mutually_exclusive_group()
            selection.add_argument('--source', type=full_uuid, help='展开指定根评论的完整原帖，同时核对线程索引')
            selection.add_argument('--thread', help='需要展开的评论线程 ID')
            p.add_argument('--limit', type=int, default=5, choices=range(1, 21), metavar='1..20')
            p.add_argument('--full-description', action='store_true')
            p.add_argument('--diagnose', action='store_true', help='合并读取工作流、运行、依赖、唤醒及近期评论')
            p.add_argument('--runs', action='store_true', help='按需读取活动运行')
        if action == 'enable':
            p.add_argument('--apply', action='store_true', help='默认只预览；显式追加仓库入口，不创建项目或派发任务')
    projects = sub.add_parser('projects', help='查询本机 CLI 工作区的项目清单')
    projects.add_argument('--status', help='项目状态键')
    summary = sub.add_parser('overview', help='按项目 UUID 或当前目录查看项目与一页任务')
    summary.add_argument('project_id', nargs='?', type=full_uuid, metavar='PROJECT_UUID')
    summary.add_argument('--directory', help='目录绑定模式的实际工作目录，默认当前目录')
    summary.add_argument('--project', help='目录绑定模式的机器项目键')
    summary.add_argument('--limit', type=int, default=10, choices=range(1, 51), metavar='1..50')
    summary.add_argument('--offset', type=int, default=0)
    summary.add_argument('--issue-status', help='只过滤当前页的 Issue 查询，不改变项目总计')
    summary.add_argument('--resources', action='store_true', help='按需查看附加资源')
    summary.add_argument('--full-description', action='store_true')
    health_parser = sub.add_parser('health', help='只读检查工作区在用项目的在途工单')
    for p in (projects, summary, health_parser):
        p.add_argument('--profile', help='本机 CLI profile，省略时沿用原生默认')
        p.add_argument('--workspace-id', type=full_uuid, help='工作区 UUID，省略时核对当前工作区')
    a = parser.parse_args()
    if getattr(a, 'offset', 0) < 0:
        raise ContextError('offset 不能为负。')
    if a.action == 'health':
        result = health(a.profile, a.workspace_id)
    elif a.action in ('projects', 'overview'):
        result = project_query(a)
    else:
        item = None
        if (getattr(a, 'diagnose', False) or getattr(a, 'source', None)) and not (a.project_id or a.project) and a.directory == '.':
            workspace, query = native_workspace(a.profile, a.workspace_id)
            item = query('issue', 'get', a.issue)
            if not isinstance(item, dict) or not item.get('project_id'):
                raise ContextError('无法核实项目归属。')
            config = dict(profile=a.profile, workspace_id=workspace['id'], _explicit=True)
            ctx = dict(project_id=item['project_id'], workspace_id=workspace['id'])
        elif getattr(a, 'project_id', None):
            if a.project:
                raise ContextError('平台项目 UUID 与本机项目键二选一。')
            config, ctx = explicit_project(a.profile, a.workspace_id, a.project_id)
        else:
            if getattr(a, 'profile', None) or getattr(a, 'workspace_id', None):
                raise ContextError('显式 profile/工作区需配合 --project-id，或使用已有目录绑定。')
            config = machine()
            ctx = context(config, a.directory, a.project)
        if a.action == 'context':
            result = ctx
        elif a.action == 'find':
            result = find(config, ctx, a.query, a.limit, a.offset)
        elif a.action == 'handoff':
            if a.expect_issue:
                try:
                    a.expect_issue[0] = full_uuid(a.expect_issue[0])
                except argparse.ArgumentTypeError as exc:
                    parser.error(str(exc))
                if a.expect_issue[1] not in ISSUE_STATES:
                    parser.error('未知的上游状态')
            if a.expect_agent and not (a.expect_issue or a.expect_pr):
                parser.error('请同时给出期望的工单条件或 PR 事件')
            result = handoff(config, ctx, a.issue, expect_issue=a.expect_issue,
                             expect_pr=a.expect_pr, receiver=a.expect_agent)
        elif a.action == 'read' and a.diagnose:
            if item is None:
                item = cli(config, 'issue', 'get', a.issue)
            result = diagnose(a, config, ctx, item)
        elif a.action == 'read':
            result = read(config, ctx, a.issue, a.thread, a.limit, a.full_description, a.runs, item=item, source=getattr(a, "source", None))
        else:
            result = enable(ctx, a.apply)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print('项目协作失败：' + str(exc), file=sys.stderr)
        sys.exit(1)
