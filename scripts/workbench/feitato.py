"""安装并核对以 registry 为准的 Feitato 项目套件。"""

from functools import lru_cache
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_config import git, installation_lock, project_identity
from rollback import rollback_on_failure
from validate_registry import parse_registry

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from package_skill import MARKER


def project_destination(path):
    directory = (path if path is not None else Path.cwd()).expanduser().resolve(strict=True)
    if not directory.is_dir():
        raise ValueError(f'项目路径须是目录：{directory}')
    result = git(directory, 'rev-parse', '--show-toplevel')
    if result.returncode == 0:
        project = Path(result.stdout.strip()).resolve(strict=True)
        if not directory.is_relative_to(project):
            raise ValueError(f'目标目录 {directory} 不属于 Git 定位的项目 {project}')
    elif path is not None and git(directory, 'rev-parse', '--git-dir').returncode != 0:
        project = directory
    else:
        raise ValueError('请从 Git 项目内运行，或传入明确的项目根目录')
    home = Path.home().resolve()
    if project == home or any(project.is_relative_to(home / name) for name in ('.agents', '.codex')):
        raise ValueError(f'Feitato 只允许安装到项目目录：{project}')
    destination = project / '.agents/skills'
    for parent in (destination.parent, destination):
        if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
            raise ValueError(f'安装目录须为项目内的实际目录：{parent}')
    return destination


@lru_cache(maxsize=None)
def same_repository(root, other):
    if root == other:
        return True
    try:
        owner, identity = project_identity(other)
        return owner == other and not identity.startswith('none/') and identity == project_identity(root)[1]
    except (OSError, ValueError):
        return False


def managed(root, target):
    try:
        if target.is_symlink():
            source = Path(os.path.abspath(target.parent / target.readlink()))
        else:
            marker = target / MARKER
            if not target.is_dir() or marker.is_symlink() or not marker.is_file():
                return False
            source = Path(marker.read_text(encoding='utf-8').strip())
        return (source.is_absolute()
                and source.parts[-3:] == ('skills', 'feitato', target.name)
                and same_repository(root, source.parents[2].resolve()))
    except (OSError, UnicodeError, ValueError, RuntimeError):
        return False


def package(root, operation, source, destination):
    result = subprocess.run([sys.executable, root/'scripts/package_skill.py',
                             operation, source, destination, 'copy'])
    if operation == 'compare' and result.returncode == 1:
        return False
    result.check_returncode()
    return True


def installation_plan(root, destination):
    sources = {entry['name']: root / entry['path'] for entry in parse_registry(root)
               if entry['domain'] == 'feitato'}
    if not sources:
        raise ValueError('registry 没有登记 Feitato 套件')
    plan = {}
    for name, source in sources.items():
        target = destination / name
        if not os.path.lexists(target):
            status = '缺失'
        elif not managed(root, target):
            status = '归属冲突'
        elif package(root, 'compare', source, target):
            status = '已同步'
        else:
            status = '待更新'
        plan[target] = (source, status)
    if destination.is_dir():
        for target in sorted(destination.iterdir()):
            if target not in plan and managed(root, target):
                plan[target] = (None, '已退役')
    return plan


def doctor_feitato(root, path):
    destination = project_destination(path)
    plan = installation_plan(root, destination)
    print(f'Feitato 项目安装目录：{destination}')
    issues = [(target, status) for target, (_, status) in plan.items() if status != '已同步']
    for target, status in issues:
        print(f'  [{status}] {target}')
    print(f'已同步 {len(plan) - len(issues)} 项，待处理 {len(issues)} 项。')
    return int(bool(issues))


def install_feitato(root, path):
    destination = project_destination(path)
    with installation_lock(destination.parent):
        if project_destination(destination.parent.parent) != destination:
            raise ValueError(f'项目安装目录在预检期间发生变化：{destination}')
        plan = installation_plan(root, destination)
        conflicts = [str(target) for target, (_, status) in plan.items() if status == '归属冲突']
        if conflicts:
            raise ValueError('Feitato 同名入口归属冲突，已停止安装：\n  ' + '\n  '.join(conflicts))
        changed = {target: (source, status) for target, (source, status) in plan.items()
                   if status != '已同步'}
        print(f'Feitato 项目安装目录：{destination}', flush=True)
        if changed:
            with TemporaryDirectory(prefix='.feitato-', dir=destination.parent) as temp:
                staging = Path(temp)
                for target, (source, _) in changed.items():
                    if source is None:
                        continue
                    staged = staging / target.name
                    staged.mkdir(mode=0o700)
                    package(root, 'stage', source, staged)
                    marker = staged / MARKER
                    marker.write_text(f'{source}\n', encoding='utf-8')
                    marker.chmod(0o600)

                with rollback_on_failure(changed):
                    destination.mkdir(exist_ok=True)
                    for target, (source, status) in changed.items():
                        if target.is_symlink():
                            target.unlink()
                        elif target.is_dir():
                            shutil.rmtree(target)
                        if source is not None:
                            (staging / target.name).replace(target)
                        action = {'缺失': '新增', '待更新': '更新', '已退役': '移除退役'}[status]
                        print(f'  [{action}] {target.name}', flush=True)
        counts = {status: sum(value == status for _, value in plan.values())
                  for status in ('缺失', '待更新', '已退役', '已同步')}
        print(f"新增 {counts['缺失']} · 更新 {counts['待更新']} · "
              f"移除退役 {counts['已退役']} · 跳过 {counts['已同步']}")
