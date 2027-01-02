"""Multica 原生命令与显式授权的管理 API。"""
from collections import Counter
from copy import copy
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID


class CommandError(ValueError):
    pass


def in_task_context():
    # 区分后台操作和管理员入口。具体请求是否获准由 CLI 判定。
    return any(os.environ.get(key) for key in (
        'MULTICA_AGENT_ID', 'MULTICA_TASK_ID', 'MULTICA_DAEMON_PORT',
        'MULTICA_TASK_CONFIG_ROOT', 'MULTICA_TASK_ENV_FILE'))


def run_json(command, *, data=None, output=True):
    result = subprocess.run(command, input=data, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise CommandError(f'{command[0]} 命令失败（退出码 {result.returncode}）')
    if output:
        return json.loads(result.stdout)


def select(rows, reference, fields, label):
    matches = [row for row in rows if any(
        isinstance(row.get(field), str) and row[field].casefold() == reference.casefold()
        for field in fields)]
    if len(matches) != 1:
        raise CommandError(f'{label}须精确匹配一项：{reference}')
    return matches[0]


class RefuseRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def daemon_cli(daemon, discovery_cli):
    pid = daemon.get('pid')
    if type(pid) is not int or pid < 1:
        return discovery_cli
    if sys.platform == 'darwin':
        process = subprocess.run(['ps', '-p', str(pid), '-o', 'comm='], capture_output=True, text=True, timeout=5)
        executable = process.stdout.strip() if process.returncode == 0 else ''
    elif sys.platform.startswith('linux'):
        try:
            executable = os.readlink(f'/proc/{pid}/exe')
        except OSError:
            executable = ''
    else:
        executable = ''
    path = Path(executable)
    if path.is_absolute() and path.name == 'multica' and os.access(path, os.X_OK):
        return executable
    return discovery_cli


def workspace_labels(command, profile):
    try:
        rows = run_json([*command, 'workspace', 'list', '--output', 'json'])
        if not isinstance(rows, list):
            raise ValueError('返回值不是列表')
    except (CommandError, OSError, subprocess.SubprocessError, ValueError) as error:
        if isinstance(error, subprocess.TimeoutExpired):
            reason = '查询超时'
        elif isinstance(error, CommandError):
            reason = str(error)
        elif isinstance(error, OSError):
            reason = '无法执行 CLI'
        else:
            reason = '返回格式异常'
        print(f'CLI profile {profile} 的 workspace list 失败（{reason}），仅按已连接的工作区 ID 选择。', file=sys.stderr)
        return {}
    labels = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            workspace_id = str(UUID(str(row.get('id'))))
        except ValueError:
            continue
        labels[workspace_id] = row.get('name'), row.get('slug')
    return labels


@dataclass
class WorkspaceConnection:
    command: list[str]
    config_path: Path
    profile: str
    name: str | None
    slug: str | None
    runtime_ids: set[str]
    daemon_id: str | None


def choose_numbered(labels, *, heading, prompt, cancelled):
    if len(labels) == 1:
        return 0
    print(heading)
    width = len(str(len(labels)))
    for number, label in enumerate(labels, 1):
        print(f'  {number:>{width}}. {label}')
    choices = {str(number) for number in range(1, len(labels) + 1)}
    while True:
        try:
            choice = input(f'{prompt}（1-{len(labels)}）：').strip()
        except (EOFError, KeyboardInterrupt):
            raise CommandError(cancelled) from None
        if choice in choices:
            return int(choice) - 1
        print(f'请输入 1 到 {len(labels)} 之间的序号。')


class Multica:
    def __init__(self, *, purpose='发布工作区'):
        if in_task_context():
            raise CommandError('在运行 Multica daemon 的管理员终端发布配置')
        cli = os.environ.get('MULTICA_CLI_PATH') or 'multica'
        root = Path.home() / '.multica'
        workspaces = {}
        for profile in ('', *(p.parent.name for p in sorted((root / 'profiles').glob('*/config.json')))):
            command = [cli, '--profile', profile] if profile else [cli]
            daemon = run_json([*command, 'daemon', 'status', '--output', 'json'])
            if daemon.get('status') != 'running' or not daemon.get('workspaces'):
                continue
            server = daemon['server_url'].rstrip('/')
            command.extend(('--server-url', server))
            config_dir = root / 'profiles' / profile if profile else root
            labels = workspace_labels(command, profile or 'default')
            # 发现工作区后，后续管理操作仍沿用 daemon 对应的 CLI。
            command[0] = daemon_cli(daemon, cli)
            for workspace in daemon['workspaces']:
                workspace_id = str(UUID(workspace['id']))
                name, slug = labels.get(workspace_id, (None, None))
                connection = WorkspaceConnection(
                    [*command, '--workspace-id', workspace_id], config_dir / 'config.json',
                    profile or 'default', name, slug, set(workspace['runtimes']),
                    daemon.get('daemon_id'))
                workspaces.setdefault((server, workspace_id), []).append(connection)
        if not workspaces:
            raise CommandError('本机正在运行的 Multica daemon 未连接任何工作区')

        labels, slugs = [], []
        for connections in workspaces.values():
            slug = next((connection.slug for connection in connections if connection.slug), None)
            name = next((connection.name for connection in connections if connection.name), None)
            labels.append(name or slug or '工作区名称未取得')
            slugs.append(slug)
        totals = Counter(labels)
        labels = [f'{name}（{slug}）' if totals[name] > 1 and slug and slug != name else name
                  for name, slug in zip(labels, slugs)]
        profiles = [', '.join(connection.profile for connection in connections)
                    for connections in workspaces.values()]
        totals = Counter(zip(labels, profiles))
        labels = [f'{label} · {urlsplit(server).netloc.rsplit("@", 1)[-1]}' if totals[label, profile] > 1 else label
                  for label, profile, (server, _) in zip(labels, profiles, workspaces)]
        totals = Counter(zip(labels, profiles))
        labels = [f'{label} · 标识末尾 {workspace_id[-8:]}' if totals[label, profile] > 1 else label
                  for label, profile, (_, workspace_id) in zip(labels, profiles, workspaces)]
        options = [f'{label} · CLI profile {profile}' for label, profile in zip(labels, profiles)]
        if len(set(options)) != len(options):
            raise CommandError('无法区分同名工作区，请在 Multica 核对工作区名称或 slug')
        index = choose_numbered(options, heading='本机已连接多个 Multica 工作区：',
                                prompt='选择要发布的工作区', cancelled='未选择工作区，发布已取消')
        self.server, self.workspace = list(workspaces)[index]
        self.connections = workspaces[self.server, self.workspace]
        connection = self.connections[0]
        self.use_connection(connection)
        self.runtime_labels = {}
        self.runtime_candidates = None
        self.runtime_connections = {}
        self.runtime_lookup_error = None
        self.workspace_label = labels[index]
        if purpose:
            print(f'{purpose}：{labels[index]} · CLI profile {connection.profile}', flush=True)

    def use_connection(self, connection):
        self.command = connection.command
        self.config_path = connection.config_path

    def load_runtimes(self):
        if self.runtime_candidates is not None:
            return
        candidates, names = {}, {}
        workspace_command = self.command
        for connection in self.connections:
            if not connection.runtime_ids.difference(self.runtime_connections) and names:
                continue
            self.command = connection.command
            try:
                rows = self('runtime', 'list')
            except (ValueError, OSError, subprocess.SubprocessError) as error:
                self.runtime_lookup_error = error
                continue
            for row in rows:
                if row.get('workspace_id') != self.workspace:
                    continue
                names.setdefault(row['id'], row.get('name') or '未命名执行机')
                if (row['id'] in connection.runtime_ids and row.get('provider') in ('codex', 'qoder')
                        and row.get('runtime_mode') == 'local'
                        and row.get('status') == 'online'):
                    self.runtime_connections.setdefault(row['id'], (row['provider'], connection))
                    if row['provider'] == 'codex':
                        candidates.setdefault(row['id'], connection)
        self.command = workspace_command
        self.runtime_candidates = candidates
        totals = Counter(names.values())
        counters = Counter()
        for runtime_id, name in names.items():
            if totals[name] > 1:
                counters[name] += 1
                name = f'{name}（{counters[name]}）'
            self.runtime_labels[runtime_id] = name

    def runtime_name(self, runtime_id):
        if not runtime_id:
            return '未绑定'
        self.load_runtimes()
        if runtime_id not in self.runtime_labels:
            unknown = sum(name.startswith('名称未取得的执行机') for name in self.runtime_labels.values())
            self.runtime_labels[runtime_id] = f'名称未取得的执行机（{unknown + 1}）'
        return self.runtime_labels[runtime_id]

    def choose_runtime(self, *, agent=None, current=None, provider='codex'):
        self.load_runtimes()
        available = {uid: link for uid, (kind, link) in self.runtime_connections.items() if kind == provider}
        label = {'codex': 'Codex', 'qoder': 'Qoder'}[provider]
        if not available:
            if self.runtime_lookup_error is not None:
                raise self.runtime_lookup_error
            raise CommandError(f'当前 daemon 和所选工作区没有符合条件的在线本地 {label} runtime')
        candidates = [key for key in available if key != current]
        if not candidates:
            raise CommandError(f'没有其他可切换的本机 {label} Runtime')
        labels = [self.runtime_name(runtime_id) for runtime_id in candidates]
        subject = agent or 'Agent'
        heading = (f'{agent} 当前 Runtime：{self.runtime_name(current)}' if agent
                   else 'Agent 可用的 Runtime：')
        index = choose_numbered(labels, heading=heading, prompt=f'选择 {subject} 的目标 Runtime',
                                cancelled='未选择 Runtime，发布已取消')
        runtime_id = candidates[index]
        connection = available[runtime_id]
        print(f'{subject} 目标 Runtime：{labels[index]} · CLI profile {connection.profile}')
        return runtime_id

    def for_runtime(self, runtime_id):
        connection = self.runtime_connections.get(runtime_id, (None, None))[1]
        if connection is None:
            return self
        scoped = copy(self)
        scoped.use_connection(connection)
        return scoped

    def __call__(self, *args, data=None, output=True):
        try:
            if args[:2] == ('attachment', 'download'):
                # CLI 0.15.0 的下载子命令无 --output，调用方核对下载文件本身。
                return run_json([*self.command, *args], data=data, output=False)
            return run_json([*self.command, *args, '--output', 'json'], data=data, output=output)
        except CommandError as error:
            raise CommandError(f'multica {" ".join(args[:2])} 失败：{error}') from error

    def admin_token(self):
        # 仅限 CLI 未提供的本机 Skill 管理 HTTP 接口，此处由调用方直接构建认证头。
        url = urlsplit(self.server)
        if url.scheme != 'https' or not url.hostname or url.username or url.path or url.query or url.fragment:
            raise CommandError('管理本机 Skill 需要当前 Multica daemon 使用 HTTPS')
        if os.environ.get('MULTICA_TOKEN'):
            raise CommandError('配置发布使用当前 daemon 的登录身份，须移除 MULTICA_TOKEN 覆盖')
        config = json.loads(self.config_path.read_text(encoding='utf-8'))
        token = config.get('token')
        if (config.get('server_url', '').rstrip('/') != self.server
                or not isinstance(token, str) or not token or token.startswith('mat_')):
            raise CommandError('当前 daemon 缺少同一服务的管理员登录')
        return token

    def admin_request(self, method, path, payload=None):
        token = self.admin_token()
        request = Request(
            f'{self.server.rstrip("/")}/api/{path}',
            data=None if payload is None else json.dumps(payload).encode(), method=method,
            headers={'Authorization': f'Bearer {token}', 'X-Workspace-ID': self.workspace,
                     'Content-Type': 'application/json'})
        try:
            with build_opener(RefuseRedirect).open(request, timeout=15) as response:
                return None if response.status == 204 else json.load(response)
        except HTTPError as error:
            raise CommandError(f'Multica Skill 管理请求失败（{method}，HTTP {error.code}）') from error
        except (TimeoutError, URLError) as error:
            raise CommandError('无法连接 Multica Skill 管理接口') from error

    def runtime_skills(self, runtime_id):
        runtime_id = str(UUID(runtime_id))
        endpoint = f'runtimes/{runtime_id}/local-skills'
        current = self.admin_request('POST', endpoint)
        request_id = current['id']
        if not isinstance(request_id, str) or not re.fullmatch(r'[0-9a-fA-F-]{32,36}', request_id):
            raise CommandError('Multica 返回无效的本机 Skill 查询 ID')
        deadline = monotonic() + 30
        while current['status'] in ('pending', 'running') and monotonic() < deadline:
            sleep(0.5)
            current = self.admin_request('GET', f'{endpoint}/{request_id}')
        if (current['status'] != 'completed' or current['id'] != request_id
                or current['runtime_id'] != runtime_id or current.get('supported') is not True):
            raise CommandError(f'无法取得 Agent Runtime「{self.runtime_name(runtime_id)}」的本机 Skill 清单')
        return current.get('skills') or []

    def set_runtime_skill(self, agent_id, payload):
        self.admin_request('PUT', f'agents/{UUID(agent_id)}/runtime-skills/enabled', payload)
