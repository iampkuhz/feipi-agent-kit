"""安装与只读核对共用同一份本机入口预览。"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from typing import Optional

from lib import project_run
from lib.cli import CommandError
from lib.project_run import environment, origin_hash, resource_repo


ENTRY_MODE = 0o700


@dataclass(frozen=True)
class LocalPlan:
    path: Path
    version: str
    resource_id: Optional[str]
    content: bytes
    current: Optional[tuple[bytes, int]]

    def difference(self):
        if self.current is None:
            return '缺失'
        data, mode = self.current
        reasons = []
        if data != self.content:
            if self.version == 'v2' and data.startswith(b'# FeiPi project-run v1 '):
                reasons.append('已安装 v1，待切换')
            elif data.replace(b'\r\n', b'\n') == self.content:
                reasons.append('仅换行不同')
            else:
                reasons.append('字节不同')
        if mode != ENTRY_MODE:
            reasons.append(f'权限为 {mode:04o}，预期 {ENTRY_MODE:04o}')
        return '，'.join(reasons)


def read_entry(target, headers=None):
    try:
        info = target.lstat()
    except FileNotFoundError:
        return None
    mode = stat.S_IMODE(info.st_mode)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise CommandError('入口含链接或不是普通文件')
    if info.st_uid != os.getuid() or mode & ~0o700 or not mode & stat.S_IRUSR:
        raise CommandError('入口属主或权限异常')
    with os.fdopen(os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if (not os.path.samestat(info, opened) or info.st_mode != opened.st_mode
                or info.st_uid != opened.st_uid or opened.st_nlink != 1):
            raise CommandError('读取前入口发生变化')
        # 仅在核对归属时接受 CRLF。未知绑定不再读取正文，安装一致性仍逐字节比较。
        if headers:
            first = stream.readline(max(map(len, headers)) + 2)
            header = first.removesuffix(b'\n').removesuffix(b'\r')
            if not first.endswith(b'\n') or header not in headers:
                # 只细分报错。不能凭相同的路径、项目或 Git 来源接受新的目录对象。
                launch = rb'"launch": "[0-9a-f]{64}"'
                if (first.endswith(b'\n') and headers[0].startswith(b'# FeiPi project-run v2 ')
                        and re.split(launch, header) == re.split(launch, headers[0])):
                    raise CommandError('隔离入口的绑定已变化，请核对资源来源、资源 ID 和 '
                                       'run、repo、.git 的设备号与 inode，保留旧入口')
                raise CommandError('入口不属于此项目或仓库来源有变化，请先核对')
        else:
            first = b''
        data = first + stream.read()
        try:
            data.decode('utf-8')
        except UnicodeDecodeError:
            raise CommandError('入口编码未知，保留现场') from None
        return data, mode


def local_resource(client, project, resources, daemon):
    count = project.get('resource_count', len(resources))
    if (project.get('archived_at') or project['visibility'] != 'private'
            or project['workspace_id'] != client.workspace or type(count) is not int
            or count != 1 or len(resources) != 1
            or not (project.get('description') or '').strip()):
        raise CommandError('需要有项目说明和唯一资源的私有项目')
    repo = resource_repo(resources[0], client.workspace, project['id'], daemon)
    if (repo.parent.parent != Path.home() / '.local/share/multica/projects'
            or not re.fullmatch('[a-zA-Z0-9_-]+', repo.parent.name)):
        raise CommandError('只允许本机独立项目副本')
    return repo


def check_private_dirs(repo):
    for name in ('data', 'cache', 'tmp'):
        info = (repo.parent / name).lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o700):
            raise CommandError(f'{name} 须为当前用户的无链接目录，权限 0700')


def check_location(repo):
    # 先逐级拒绝链接和不可信目录，再运行 Git。不能用 resolve 探查资源指定的任意路径。
    folder = Path.home()
    for name in (repo / '.git').relative_to(folder).parts:
        folder = folder / name
        info = folder.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022):
            raise CommandError('项目目录含链接、属主或权限异常')
    if any(os.environ.get(k) for k in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR', 'GIT_INDEX_FILE')):
        raise CommandError('请清除其他 Git 副本的环境覆盖')
    for name in ('.git/HEAD', '.git/config', 'AGENTS.md'):
        info = (repo / name).lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_nlink != 1 or info.st_mode & 0o022):
            raise CommandError(f'{name} 含链接、类型、权限或属主异常')
    check_private_dirs(repo)


def local_plan(client, project, resources, daemon):
    repo = local_resource(client, project, resources, daemon)
    check_location(repo)
    launch = project_run.launch_id(repo, resources[0])
    binding = dict(workspace=client.workspace, project=project['id'], daemon=daemon,
                   server=client.server.rstrip('/'), origin=origin_hash(repo))
    environment(repo, binding['origin'])
    target = repo.parent / 'project-run'
    original = '# FeiPi project-run v1 ' + json.dumps(binding, sort_keys=True)
    version = 'v2' if launch else 'v1'
    if launch:
        # v1 交付工具不核对实际 Run 目录，不能让旧版接收隔离项目。
        binding['launch'] = launch
    header = f'# FeiPi project-run {version} ' + json.dumps(binding, sort_keys=True)
    source = Path(project_run.__file__).read_text(encoding='utf-8')
    content = (header + '\n' + source.replace('\nBINDING = None ', f'\nBINDING = {binding!r} ', 1)).encode()
    # 终端操作包不执行本机脚本。完整性标记检测残缺，安装预览仍须与 Kit 原件逐字节核对。
    content += b'\n# FeiPi sha256 ' + hashlib.sha256(content).hexdigest().encode() + b'\n'
    current = read_entry(target, (header.encode(), original.encode()))
    # v1 不改变存量头部，确认窗口仍须拒绝同路径资源被替换。
    return LocalPlan(target, version, resources[0].get('id'), content, current)


def prepare(client, project, resources, daemon):
    plan = local_plan(client, project, resources, daemon)
    path = plan.path
    reason = plan.difference()
    if not reason:
        print(f'本机入口已是当前版本，未写入：{path}')
        return
    print(f'仅在本机{"更新" if plan.current else "安装"}项目运行入口：{path}')
    print(f'本机入口 {plan.version} {reason}')
    isolated = plan.version == 'v2'
    if isolated:
        print('隔离预览：原生运行目录 run，命令及交付目录 repo。固定本机目录和资源标识。')
    print('不修改 Git、项目负责人、工作流、工单和 Agent。')
    if input('确认安装？[y/N] ').strip().lower() not in ('y', 'yes'):
        print('已取消。')
        return
    install_plan(client, project, plan)
    print('已核对本机入口。请在 Multica 项目页面选择负责人和工作流。')


def install_plan(client, project, plan):
    path = plan.path
    isolated = plan.version == 'v2'
    pid = project['id']
    repo = path.parent / 'repo'
    with project_run.write_domain(repo, isolated=isolated) as check:
        latest = local_plan(client, client('project', 'get', pid),
                            client('project', 'resource', 'list', pid), client('daemon', 'status')['daemon_id'])
        if latest != plan:
            raise CommandError('确认后本机绑定或入口发生变化，取消安装')
        check()
        project_run.check_previous(repo)
        if isolated:
            # 首次切换不能把未核实的命令或上一张卡的改动带到新的归属范围。
            receipt = project_run.read_receipt(path.parent / '.project-run.json')
            index = project_run.inspect_git('-C', str(repo), 'ls-files', '--stage', '-v', '-z')
            if (any((path.parent / 'run').iterdir())
                    or any(not row.startswith(b'H ') for row in index.split(b'\0') if row)
                    or (receipt and (receipt['pending'] or receipt['state']['changes']))
                    or project_run.inspect_git('-C', str(repo), 'status', '--porcelain=v2', '-z',
                                               '--untracked-files=all', '--ignore-submodules=none')):
                raise CommandError('运行目录非空、上次命令待核或副本有变更，保留现场')
        with TemporaryDirectory(dir=path.parent) as folder:
            staged = Path(folder) / path.name
            staged.write_bytes(plan.content)
            os.chmod(staged, ENTRY_MODE)
            check()
            # 目录锁核对的是目录对象。原目录在确认后仍可能被 chmod。
            check_private_dirs(repo)
            if read_entry(path) != plan.current:
                raise CommandError('安装前入口已变化，保留现场')
            if plan.current is None:
                os.link(staged, path)
            else:
                staged.replace(path)
        if read_entry(path) != (plan.content, ENTRY_MODE):
            raise CommandError('项目入口读回失败')
