"""Multica 原生命令与显式授权的管理 API。"""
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
    # 池化 Run 的任务令牌由原生 CLI 在每次调用时加载。
    return bool(os.environ.get('MULTICA_TASK_ID') or os.environ.get('MULTICA_TASK_ENV_FILE')
                or os.environ.get('MULTICA_TOKEN', '').startswith('mat_'))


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


def workspace_names(command):
    try:
        rows = run_json([*command, 'workspace', 'list', '--output', 'json'])
    except (ValueError, OSError, subprocess.SubprocessError):
        # 名称只用于展示。可选范围始终以 daemon 报告的 UUID 为准。
        return {}
    return {row['id']: row.get('name') for row in rows or []}


@dataclass
class WorkspaceConnection:
    command: list[str]
    config_path: Path
    profile: str
    name: str | None
    runtime_ids: set[str]


def choose_numbered(labels, *, heading, prompt, cancelled):
    if len(labels) == 1:
        return 0
    print(heading)
    for number, label in enumerate(labels, 1):
        print(f'  {number}. {label}')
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
    def __init__(self):
        if in_task_context() or os.environ.get('MULTICA_DAEMON_PORT'):
            raise CommandError('在运行 Multica daemon 的管理员终端发布配置')
        cli = os.environ.get('MULTICA_CLI_PATH') or 'multica'
        root = Path.home() / '.multica'
        workspaces = {}
        for profile in ('', *(p.parent.name for p in sorted((root / 'profiles').glob('*/config.json')))):
            command = [cli, '--profile', profile] if profile else [cli]
            daemon = run_json([*command, 'daemon', 'status', '--output', 'json'])
            if daemon.get('status') != 'running' or not daemon.get('workspaces'):
                continue
            command[0] = daemon_cli(daemon, cli)
            server = daemon['server_url'].rstrip('/')
            command.extend(('--server-url', server))
            config_dir = root / 'profiles' / profile if profile else root
            names = workspace_names(command)
            for workspace in daemon['workspaces']:
                workspace_id = str(UUID(workspace['id']))
                connection = WorkspaceConnection(
                    [*command, '--workspace-id', workspace_id], config_dir / 'config.json',
                    profile or 'default', names.get(workspace_id), set(workspace['runtimes']))
                workspaces.setdefault((server, workspace_id), []).append(connection)
        if not workspaces:
            raise CommandError('本机正在运行的 Multica daemon 未连接任何工作区')

        labels = []
        for (_, workspace_id), connections in workspaces.items():
            name = next((connection.name for connection in connections if connection.name), '工作区名称未取得')
            labels.append(f'{name}（{workspace_id}）')
        options = [f'{label} · CLI profile {", ".join(connection.profile for connection in connections)}'
                   for label, connections in zip(labels, workspaces.values())]
        index = choose_numbered(options, heading='本机已连接多个 Multica 工作区：',
                                prompt='选择要发布的工作区', cancelled='未选择工作区，发布已取消')
        self.server, self.workspace = list(workspaces)[index]
        self.connections = workspaces[self.server, self.workspace]
        connection = self.connections[0]
        self.use_connection(connection)
        print(f'发布工作区：{labels[index]} · CLI profile {connection.profile}', flush=True)

    def use_connection(self, connection):
        self.command = connection.command
        self.config_path = connection.config_path

    def choose_runtime(self):
        runtimes = {}
        lookup_error = None
        workspace_command = self.command
        for connection in self.connections:
            if not connection.runtime_ids.difference(runtimes):
                continue
            self.command = connection.command
            try:
                rows = self('runtime', 'list')
            except (ValueError, OSError, subprocess.SubprocessError) as error:
                lookup_error = error
                continue
            for row in rows:
                if (row['id'] in connection.runtime_ids and row.get('workspace_id') == self.workspace
                        and row.get('provider') == 'codex' and row.get('runtime_mode') == 'local'
                        and row.get('status') == 'online'):
                    runtimes.setdefault(row['id'], (row, connection))
        self.command = workspace_command
        if not runtimes:
            if lookup_error is not None:
                raise lookup_error
            raise CommandError('当前 daemon 和所选工作区没有符合条件的在线本地 Codex runtime')
        candidates = list(runtimes.values())
        labels = [f'{row.get("name") or "runtime 名称未取得"}（{row["id"]}）' for row, _ in candidates]
        index = choose_numbered(labels, heading='所选工作区有多个可用的本地 Codex runtime：',
                                prompt='选择目标 runtime', cancelled='未选择 runtime，发布已取消')
        runtime, connection = candidates[index]
        self.use_connection(connection)
        print(f'Agent 目标 Runtime：{labels[index]} · CLI profile {connection.profile}')
        return runtime['id']

    def __call__(self, *args, data=None, output=True):
        try:
            return run_json([*self.command, *args, '--output', 'json'], data=data, output=output)
        except CommandError as error:
            raise CommandError(f'multica {" ".join(args[:2])} 失败：{error}') from error

    def admin_token(self):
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
            raise CommandError(f'无法取得 Agent Runtime {runtime_id} 的本机 Skill 清单')
        return current.get('skills') or []

    def set_runtime_skill(self, agent_id, payload):
        self.admin_request('PUT', f'agents/{UUID(agent_id)}/runtime-skills/enabled', payload)
