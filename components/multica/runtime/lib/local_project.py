"""只在本地独立副本旁安装运行入口，不在工作区指定负责人或流程。"""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from lib import project_run
from lib.cli import CommandError
from lib.project_run import environment, origin_hash, resource_repo


def local_plan(client, project, resources, daemon):
    if (project.get('archived_at') or project['visibility'] != 'private'
            or project['workspace_id'] != client.workspace or len(resources) != 1
            or not (project.get('description') or '').strip()):
        raise CommandError('需要有项目说明和唯一资源的私有项目')
    pid = project['id']
    repo = resource_repo(resources[0], client.workspace, pid, daemon)
    if not repo.is_absolute() or repo.resolve(strict=True) != repo or repo.parent.parent != (
            Path.home() / '.local/share/multica/projects') or repo.name != 'repo':
        raise CommandError('只允许本机独立项目副本')
    binding = dict(workspace=client.workspace, project=pid, daemon=daemon,
                   server=client.server.rstrip('/'), origin=origin_hash(repo))
    environment(repo, binding['origin'])
    target = repo.parent / 'project-run'
    header = '# FeiPi project-run v1 ' + json.dumps(binding, sort_keys=True)
    source = Path(project_run.__file__).read_text(encoding='utf-8')
    content = header + '\n' + source.replace('\nBINDING = None ', f'\nBINDING = {binding!r} ', 1)
    if target.is_symlink():
        raise CommandError('本机入口不能是符号链接')
    current = None
    if target.exists():
        if (not target.is_file() or target.stat().st_uid != os.getuid()
                or target.stat().st_mode & 0o077 or target.stat().st_nlink != 1):
            raise CommandError('本机入口属主、类型或权限异常')
        current = target.read_text(encoding='utf-8')
        if not current.startswith(header + '\n'):
            raise CommandError('入口不属于此项目或仓库来源有变化，请先核对')
    return target, current, content


def prepare(client, project, resources, daemon):
    path, current, content = local_plan(client, project, resources, daemon)
    if current == content:
        print(f'本机入口已是当前版本，未写入：{path}')
        return
    print(f'仅在本机{"更新" if current else "安装"}项目运行入口：{path}')
    print('不修改 Git、项目负责人、工作流、工单和 Agent。')
    if input('确认安装？[y/N] ').strip().lower() not in ('y', 'yes'):
        print('已取消。')
        return
    pid = project['id']
    repo = path.parent / 'repo'
    with project_run.write_domain(repo) as check:
        latest = local_plan(client, client('project', 'get', pid),
                            client('project', 'resource', 'list', pid), client('daemon', 'status')['daemon_id'])
        if latest != (path, current, content):
            raise CommandError('确认后本机绑定或入口发生变化，取消安装')
        check()
        project_run.check_previous(repo)
        with TemporaryDirectory(dir=path.parent) as folder:
            staged = Path(folder) / path.name
            staged.write_text(content, encoding='utf-8')
            os.chmod(staged, 0o700)
            if current is None:
                os.link(staged, path)
            else:
                staged.replace(path)
        if path.read_text(encoding='utf-8') != content:
            raise CommandError('项目入口读回失败')
    print('已核对本机入口。请在 Multica 项目页面选择负责人和工作流。')
