"""Multica 原生命令与显式授权的管理 API。"""
import json
import os
import subprocess
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID


class CommandError(ValueError):
    pass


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


class Multica:
    def __init__(self, args):
        binary = args.cli or os.environ.get('MULTICA_CLI_PATH') or os.environ.get('MULTICA_CLI_BIN') or 'multica'
        self.command = [binary]
        if args.profile:
            self.command.extend(('--profile', args.profile))
        self.server = args.server_url
        if self.server:
            self.command.extend(('--server-url', self.server))
        workspace = select(self('workspace', 'list'), args.workspace, ('id', 'slug', 'name'), '工作区')
        self.workspace = workspace['id']
        self.command.extend(('--workspace-id', self.workspace))
        self.runtime = select(self('runtime', 'list'), args.runtime, ('id', 'name', 'custom_name'), 'runtime')
        if self.runtime.get('workspace_id') not in (None, self.workspace):
            raise CommandError('runtime 不属于目标工作区')

    def __call__(self, *args, data=None, output=True):
        try:
            return run_json([*self.command, *args, '--output', 'json'], data=data, output=output)
        except CommandError as error:
            raise CommandError(f'multica {" ".join(args[:2])} 失败：{error}') from error

    def admin_token(self):
        token = os.environ.get('MULTICA_ADMIN_TOKEN')
        url = urlsplit(self.server or '')
        if not token or url.scheme != 'https' or not url.hostname or url.username or url.path not in ('', '/') or url.query or url.fragment:
            raise CommandError('管理本机 Skill 禁用项须显式提供 HTTPS --server-url 和 MULTICA_ADMIN_TOKEN')
        if os.environ.get('MULTICA_TOKEN') or os.environ.get('MULTICA_TASK_ID'):
            raise CommandError('配置发布须在管理员终端运行')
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

    def runtime_skills(self):
        runtime_id = str(UUID(self.runtime['id']))
        endpoint = f'runtimes/{runtime_id}/local-skills'
        if self.runtime.get('runtime_mode') != 'local' or self.runtime.get('provider') not in ('codex', 'claude'):
            raise CommandError('禁用继承 Skill 需要本地 Codex 或 Claude runtime')
        current = self.admin_request('POST', endpoint)
        request_id = str(UUID(current['id']))
        deadline = monotonic() + 30
        while current['status'] in ('pending', 'running') and monotonic() < deadline:
            sleep(0.5)
            current = self.admin_request('GET', f'{endpoint}/{request_id}')
        if (current['status'] != 'completed' or current['id'] != request_id
                or current['runtime_id'] != runtime_id or current.get('supported') is not True):
            raise CommandError('无法取得目标 runtime 的本机 Skill 清单，未应用 Agent 配置')
        return current.get('skills') or []

    def set_runtime_skill(self, agent_id, payload):
        self.admin_request('PUT', f'agents/{UUID(agent_id)}/runtime-skills/enabled', payload)


def add_target_options(parser):
    parser.add_argument('--workspace', required=True, help='工作区名称、slug 或 UUID')
    parser.add_argument('--runtime', required=True, help='runtime 名称或 UUID')
    parser.add_argument('--profile', help='原生 CLI 登录 profile')
    parser.add_argument('--cli', help='原生 Multica CLI 路径')
    parser.add_argument('--server-url', help='明确指定 Multica 服务')
    parser.add_argument('--name-prefix', default='', help='给同一组角色加名前缀')
    parser.add_argument('--preview', action='store_true', help='显示选中的对象和动作')
