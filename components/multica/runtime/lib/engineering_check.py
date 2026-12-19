"""按项目核对工程四席，不调用发布、切换执行机或建状态的入口。"""
from copy import copy, deepcopy
from functools import cached_property
from hashlib import sha256
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from lib import skills
from lib.agents import agent_identity
from lib.bindings import require
from lib.cli import CommandError, select
from lib.config import concurrency_problem
from lib.device import check_flow, device_tag, engineering_steps
from lib.maintenance_release import index
from lib.workflow import last_description_line, workflow_marker

READ_ERRORS = (ValueError, OSError, KeyError, TypeError, AttributeError, subprocess.SubprocessError)


def engineering_tag(flow, spec):
    """标准流返回空串，独立设备返回其标记，非受管流程返回 None。"""
    if flow['is_default']:
        return None
    marker = last_description_line(flow)
    standard = workflow_marker(spec)
    if marker == standard:
        return ''
    prefix = standard[:-1] + '-device-'
    if marker.startswith(prefix):
        tag = marker[len(prefix):-1]
        require(marker.endswith(']') and re.fullmatch('[0-9a-f]{10}', tag), '工程设备标记无效')
        return tag
    return None


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def project_devices(client, project, rows=None):
    if rows is None:
        rows = client('project', 'resource', 'list', project['id'])
    require(isinstance(rows, list), '项目资源应为列表')
    count = project.get('resource_count', len(rows))
    require(type(count) is int and count == len(rows), '项目资源数量不符')
    devices = set()
    for key, row in index(client, rows).items():
        require(nonempty(key) and row['project_id'] == project['id'], '项目资源归属不符')
        ref = row['resource_ref']
        if row['resource_type'] == 'local_directory':
            require(nonempty(ref['daemon_id']) and nonempty(ref['local_path']), '目录资源不完整')
            devices.add(ref['daemon_id'])
        else:
            require(row['resource_type'] == 'github_repo' and nonempty(ref['url']), '无法识别的项目资源')
    return devices


def local_devices(client):
    # 发现阶段只保留设备身份。失效的本机设备不能落入独立远端设备的分支。
    devices = {c.daemon_id: {} for c in client.connections if c.daemon_id}
    for position, connection in enumerate(client.connections):
        source = copy(client)
        source.use_connection(connection)
        try:
            daemon = source('daemon', 'status')
            require(daemon['status'] == 'running' and daemon['server_url'].rstrip('/') == client.server,
                    '本机 daemon 状态或服务地址已变化')
            device = daemon['daemon_id']
            require(nonempty(device), '无法核实本机 daemon')
            if device != connection.daemon_id:
                devices.setdefault(device, {})
                continue
            ws = select(daemon['workspaces'], client.workspace, ('id',), '本机工作区')
            ids = ws['runtimes']
            require(isinstance(ids, list) and all(map(nonempty, ids)) and len(set(ids)) == len(ids),
                    '执行机清单无效')
        except READ_ERRORS:
            # 首个连接同时用于读取 Cloud。其他连接的异常只影响依赖它的席位。
            if position == 0:
                raise
            continue
        # 同一设备的多个 profile 可以分别启动不同的 Runtime。版本回执归属于具体 Runtime。
        for rid in ids:
            devices[device].setdefault(rid, set()).add(daemon.get('cli_version'))
    return devices


def runtime_problem(agent, runtimes, devices, tag, required_devices):
    rid = agent.get('runtime_id')
    if agent.get('runtime_bound') is not True or not nonempty(rid):
        return '执行机未绑定'
    runtime = runtimes.get(rid)
    if not runtime:
        return '执行机不可见'
    if runtime.get('status') != 'online':
        return '执行机离线' if runtime.get('status') == 'offline' else '执行机状态未知'
    if (agent.get('runtime_mode') != 'local' or runtime.get('runtime_mode') != 'local'
            or runtime.get('provider') != 'codex'):
        return '执行机类型不符'
    device = runtime.get('daemon_id')
    if not nonempty(device) or required_devices - {device}:
        return '设备与项目资源不符'
    if tag and device_tag(rid) != tag:
        return '独立设备标记不符'
    # 标准角色可分别绑定不同的本机连接。独立流程还允许另一台设备。
    owners = {key for key, versions in devices.items() if rid in versions}
    if owners != {device}:
        if not tag or owners or device in devices:
            return '设备与本机 daemon 回执不符'
    else:
        versions = devices[device][rid]
        reported = (runtime.get('metadata') or {}).get('cli_version')
        # 多个 profile 可能同时报告同一 Runtime，以该工作区在线记录的版本核实。
        if len(versions) > 1 and not nonempty(reported):
            return f'同一 Runtime 版本回执冲突，Cloud 缺少版本（标识末尾 {rid[-8:]}）'
        if reported and versions != {None} and reported not in versions:
            return f'Cloud 与 daemon 的执行机版本不符（标识末尾 {rid[-8:]}）'
    return ''


class EngineeringCheck:
    """同一次核对复用共享声明和只读回执，项目资源逐项核对。"""

    def __init__(self, client, roles, spec, versions):
        self.client, self.roles, self.spec, self.versions = client, roles, spec, versions
        self.packages = {}
        self.catalog = None
        self.details = {}

    @cached_property
    def inventory(self):
        devices = local_devices(self.client)
        runtimes = index(self.client, self.client('runtime', 'list'))
        catalog = self.catalog if self.catalog is not None else index(self.client, self.client('skill', 'list'))
        return devices, runtimes, catalog

    @cached_property
    def expected(self):
        spec = deepcopy(self.spec)
        engineering_steps(self.client, spec)
        return spec

    @cached_property
    def sources(self):
        return skills.workspace_skill_sources(self.roles)

    def package(self, name, row):
        # 按实际上传的文件集比较，同版修订不能靠版本号或旧回执放行。
        saved = self.client('skill', 'get', row['id'])
        require(saved['workspace_id'] == self.client.workspace and saved['id'] == row['id']
                and saved['name'] == name and saved.get('updated_at')
                and saved['updated_at'] == row['updated_at'], '技能读回变化')
        remote = {item['path']: item['content_hash'] for item in saved['files']}
        require(len(remote) == len(saved['files']) and 'SKILL.md' not in remote, '技能文件重复')
        remote['SKILL.md'] = saved['content_hash']
        with TemporaryDirectory() as root:
            staged = skills.stage_skill(self.sources[name], Path(root) / name)
        local = {path: sha256(body.encode()).hexdigest() for path, body in staged.items()}
        if remote.get(skills.VERSION_PATH) != local[skills.VERSION_PATH]:
            return f'{name} 版本文件有差异（Kit v{self.versions[name]}）'
        return f'{name} 内容有差异' if local != remote else ''

    def skill_problems(self, agent, names, catalog):
        attached = agent['skills']
        if (not isinstance(attached, list) or len(attached) != len(names) or {s['name'] for s in attached} != set(names)
                or any(s.get('enabled') is not True for s in attached)):
            return ['技能缺失、重复或未启用']
        problems = []
        for binding in attached:
            name = binding['name']
            row = catalog.get(binding['id'])
            if not nonempty(binding['id']) or not row or row['name'] != name:
                problems.append(f'技能 {name} 身份不符')
                continue
            sid = row['id']
            if sid not in self.packages:
                try:
                    self.packages[sid] = self.package(name, row)
                except READ_ERRORS:
                    self.packages[sid] = f'无法核实技能 {name}'
            if self.packages[sid]:
                problems.append(self.packages[sid])
        return problems

    def seat_problems(self, agent, role, tag, devices):
        local, runtimes, catalog = self.inventory
        problems = []
        reason = runtime_problem(agent, runtimes, local, tag, devices)
        if reason:
            problems.append(reason)
        if agent_identity(agent)[1] != role['version'] or agent['instructions'] != role['instructions']:
            problems.append('角色版本或指令有差异')
        if tag and (agent['permission_mode'] != 'private' or agent['visibility'] != 'private'
                    or agent.get('invocation_targets') or agent.get('custom_env_key_count')):
            problems.append('设备角色权限有差异')
        limit = 1 if tag else role.get('max_concurrent_tasks')
        if limit is not None and (reason := concurrency_problem(agent, limit)):
            problems.append(reason)
        return problems + self.skill_problems(agent, role['workspace_skills'], catalog)

    def row(self, project, flow, agents, tag, *, resources=None):
        try:
            devices = project_devices(self.client, project, resources)
        except READ_ERRORS:
            raise CommandError('无法核实项目资源') from None
        try:
            spec = self.expected.copy()
        except READ_ERRORS:
            raise CommandError('无法核实工程状态目录') from None
        if tag:
            spec['name'] += ' · ' + tag
        problems, ids = {}, {}
        for step in spec['steps']:
            if not step.get('handler'):
                continue
            key = step['handler']['id']
            role = self.roles[key]
            alias = f'device-{tag}-{key}' if tag else key
            matches = [a for a in agents.values() if agent_identity(a)[0] == alias and not a.get('archived_at')]
            label = role['name']
            if len(matches) != 1:
                problems.setdefault('角色缺失或重复', []).append(label)
                continue
            agent, = matches
            ids[key] = agent['id']
            try:
                differences = self.seat_problems(agent, role, tag, devices)
            except READ_ERRORS:
                raise CommandError('无法核实工程执行机或技能清单') from None
            for difference in differences:
                problems.setdefault(difference, []).append(label)
        try:
            check_flow(flow, spec, ids)
        except (KeyError, CommandError):
            problems['工程流程或指派有差异'] = []
        if problems:
            reasons = tuple(' · '.join(filter(None, ('、'.join(seats), reason)))
                            for reason, seats in problems.items())
            self.details.setdefault(reasons, []).append(project['title'])
        result = '待核对' if problems else '一致'
        return project['title'], flow['name'], '按阶段分派', '独立设备四席' if tag else '工程四席', result
