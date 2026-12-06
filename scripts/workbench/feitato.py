"""安装并核对以 registry 为准的 Feitato 项目套件。"""

from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib
from tempfile import TemporaryDirectory

from agent_config import git, installation_lock, project_identity, read_regular, write_atomic
from feitato_project_rules import REVIEW_ENTRY, audit_fingerprint, rules_plan, verify_rules
from rollback import rollback_on_failure
from validate_registry import parse_registry

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from package_skill import MARKER

ROLE_NAMES = ('feitato_worker', 'feitato_comment_reviewer')
BUNDLE_FORMAT = 1
ROLE_RESOURCES = ('feitato-mode/SKILL.md', 'feitato-mode/worker.md',
                  'feitato-mode/references/project-tool-boundary.md',
                  'feitato-review-code-comments/references/comment-review.md',
                  'feitato-review-instructions/SKILL.md')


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


def project_roles(root, project):
    role_dir = project/'.codex/agents'
    for directory in (role_dir.parent, role_dir):
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError(f'Codex 角色目录须为项目内的实际目录：{directory}')
    receipt_path = project/'.agents/feitato-install.json'
    raw = read_regular(receipt_path)
    receipt = json.loads(raw) if raw is not None else {'format': BUNDLE_FORMAT, 'roles': {}, 'mcp': {}}
    if (receipt.get('format') != BUNDLE_FORMAT or not isinstance(receipt.get('roles'), dict)
            or receipt.get('mcp') != {}):
        raise ValueError(f'Feitato 项目安装回执格式或 MCP 承接记录异常：{receipt_path}')
    roles = {}
    for name in ROLE_NAMES:
        source = root/f'templates/agent/roles/{name}.toml'
        data = source.read_bytes()
        config = tomllib.loads(data.decode('utf-8'))
        if config.get('name') != name or not config.get('developer_instructions'):
            raise ValueError(f'Feitato 角色源码与预期身份不一致：{source}')
        target = role_dir/f'{name}.toml'
        existing = read_regular(target)
        prior = receipt['roles'].get(name, {})
        old_digest = sha256(existing).hexdigest() if existing is not None else None
        owned = prior.get('managed') is True and prior.get('sha256') == old_digest
        if existing is None:
            status = '缺失'
        elif existing == data:
            status = '已同步'
        elif owned:
            status = '待更新'
        else:
            status = '归属冲突'
        roles[target] = (existing, data, status, {'sha256': sha256(data).hexdigest(),
                                                  'managed': owned or existing is None})
    return receipt_path, raw, receipt, roles


def project_role_config(project):
    path = project/'.codex/config.toml'
    original = read_regular(path)
    source = original.decode('utf-8') if original is not None else ''
    current = tomllib.loads(source)
    features = current.get('features', {})
    enabled = features.get('multi_agent_v2')
    if enabled is False:
        line = next((i for i, row in enumerate(source.splitlines(), 1) if 'multi_agent_v2' in row), 1)
        raise ValueError(f'{path}:{line} 显式禁用 Codex 项目派工，保留该设置并停止安装')
    if enabled is True:
        return path, original, original
    newline = '\r\n' if '\r\n' in source else '\n'
    header = re.search(r'^\s*\[features\][ \t]*(?:#[^\r\n]*)?\r?$', source, re.M)
    inline = re.search(r'^[ \t]*features[ \t]*=[ \t]*\{[ \t]*', source, re.M)
    if header:
        offset = header.end()
        if source[offset:offset + 1] == '\n':
            offset += 1
            updated = source[:offset] + 'multi_agent_v2 = true' + newline + source[offset:]
        else:
            updated = source + newline + 'multi_agent_v2 = true' + newline
    elif inline:
        offset = inline.end()
        value = 'multi_agent_v2 = true' + (' ' if source[offset:].startswith('}') else ', ')
        updated = source[:offset] + value + source[offset:]
    else:
        updated = 'features.multi_agent_v2 = true' + newline + source
    expected = {**current, 'features': {**features, 'multi_agent_v2': True}}
    if tomllib.loads(updated) != expected:
        raise ValueError(f'无法保留现有 Codex 配置并追加派工能力：{path}')
    return path, original, updated.encode('utf-8')


def role_sources(root):
    for name in ROLE_RESOURCES:
        path = root/'skills/feitato'/name
        if read_regular(path) is None:
            raise ValueError(f'缺少 Feitato 角色或项目规约的运行文件：{path}')
    return (root/'skills/feitato/feitato-review-instructions/SKILL.md').read_bytes()


def verify_bundle_files(project, roles):
    for target, (_, wanted, _, _) in roles.items():
        if read_regular(target) != wanted:
            raise ValueError(f'Feitato 角色安装字节不一致：{target}')
    for name in ROLE_RESOURCES:
        target = project/'.agents/skills'/name
        if read_regular(target) is None:
            raise ValueError(f'Feitato 项目安装后缺运行文件：{target}')


def doctor_feitato(root, path):
    destination = project_destination(path)
    plan = installation_plan(root, destination)
    project = destination.parent.parent
    _, _, receipt, roles = project_roles(root, project)
    _, config_before, config_after = project_role_config(project)
    instructions = rules_plan(project)
    fingerprint = audit_fingerprint(project, instructions, role_sources(root))
    print(f'Feitato 项目安装目录：{destination}')
    issues = [(target, status) for target, (_, status) in plan.items() if status != '已同步']
    role_issues = [(target, status) for target, (_, _, status, _) in roles.items() if status != '已同步']
    for target, status in issues + role_issues:
        print(f'  [{status}] {target}')
    rules_ready = (receipt.get('instruction_audit') == fingerprint and receipt.get('native_project_roles') is True
                   and instructions[1] == instructions[2])
    print(f'已同步 {len(plan) - len(issues)} 项，待处理 {len(issues)} 项。')
    print(f'Codex 角色已同步 {len(roles) - len(role_issues)} 项，项目规约{"已验收" if rules_ready else "待验收"}。')
    if config_before != config_after:
        print(f'  [待接通派工] {project}/.codex/config.toml')
    return int(bool(issues or role_issues or not rules_ready or config_before != config_after))


def install_feitato(root, path):
    destination = project_destination(path)
    project = destination.parent.parent
    skill_bytes = role_sources(root)
    with installation_lock(destination.parent):
        if project_destination(project) != destination:
            raise ValueError(f'项目安装目录在预检期间发生变化：{destination}')
        plan = installation_plan(root, destination)
        receipt_path, receipt_before, receipt, roles = project_roles(root, project)
        conflicts = [str(target) for target, (_, status) in plan.items() if status == '归属冲突']
        conflicts.extend(str(target) for target, (_, _, status, _) in roles.items() if status == '归属冲突')
        if conflicts:
            raise ValueError('Feitato 同名入口归属冲突，已停止安装：\n  ' + '\n  '.join(conflicts))
        config_path, config_before, config_after = project_role_config(project)
        instructions = rules_plan(project)
        agents_path, agents_before, agents_after, _, _, _ = instructions
        fingerprint = audit_fingerprint(project, instructions, skill_bytes)
        audit_changed = (receipt.get('instruction_audit') != fingerprint or agents_before != agents_after
                         or config_before != config_after or not receipt.get('native_project_roles'))
        skill_changes = {target: (source, status) for target, (source, status) in plan.items()
                         if status != '已同步'}
        role_changes = {target: (old, data, status) for target, (old, data, status, _) in roles.items()
                        if status != '已同步'}
        receipt.update({'roles': {target.stem: role[3] for target, role in roles.items()},
                        'instruction_audit': fingerprint, 'native_project_roles': True})
        receipt_after = (json.dumps(receipt, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        # Include every path that may change in the existing rollback transaction.
        changes = [*skill_changes, *role_changes]
        if config_before != config_after:
            changes.append(config_path)
        if agents_before != agents_after:
            changes.append(agents_path)
        if receipt_before != receipt_after:
            changes.append(receipt_path)
        print(f'Feitato 项目安装目录：{destination}', flush=True)
        if changes or audit_changed:
            with TemporaryDirectory(prefix='.feitato-', dir=destination.parent) as temp:
                staging = Path(temp)
                for target, (source, _) in skill_changes.items():
                    if source is None:
                        continue
                    staged = staging/target.name
                    staged.mkdir(mode=0o700)
                    package(root, 'stage', source, staged)
                    marker = staged/MARKER
                    marker.write_text(f'{source}\n', encoding='utf-8')
                    marker.chmod(0o600)
                published = set()
                expected_files = {target: data for target, (_, data, _) in role_changes.items()}
                expected_files.update({agents_path: agents_after, receipt_path: receipt_after, config_path: config_after})

                def should_restore(target):
                    if target not in published:
                        return False
                    if target not in expected_files:
                        return True
                    try:
                        return read_regular(target) == expected_files[target]
                    except ValueError:
                        return False

                with rollback_on_failure(changes, restore=should_restore):
                    destination.mkdir(exist_ok=True)
                    for target, (source, status) in skill_changes.items():
                        published.add(target)
                        if target.is_symlink():
                            target.unlink()
                        elif target.is_dir():
                            shutil.rmtree(target)
                        if source is not None:
                            (staging/target.name).replace(target)
                        action = {'缺失': '新增', '待更新': '更新', '已退役': '移除退役'}[status]
                        print(f'  [{action}] {target.name}', flush=True)
                    for target, (old, data, _) in role_changes.items():
                        if read_regular(target) != old:
                            raise ValueError(f'角色在安装期间发生变化：{target}')
                        target.parent.mkdir(parents=True, exist_ok=True)
                        published.add(target)
                        write_atomic(target, data)
                    if config_before != config_after:
                        if read_regular(config_path) != config_before:
                            raise ValueError(f'项目 Codex 配置在安装期间发生变化：{config_path}')
                        config_path.parent.mkdir(parents=True, exist_ok=True)
                        config_mode = config_path.stat().st_mode & 0o777 if config_before is not None else 0o600
                        published.add(config_path)
                        write_atomic(config_path, config_after)
                        config_path.chmod(config_mode)
                    if agents_before != agents_after:
                        if read_regular(agents_path) != agents_before:
                            raise ValueError(f'项目规约在安装期间发生变化：{agents_path}')
                        original_mode = agents_path.stat().st_mode & 0o777 if agents_before is not None else 0o644
                        published.add(agents_path)
                        write_atomic(agents_path, agents_after)
                        agents_path.chmod(original_mode)
                    verify_bundle_files(project, roles)
                    if audit_changed:
                        if read_regular(project/REVIEW_ENTRY) != skill_bytes:
                            raise ValueError(f'安装版项目规约审阅入口版本失配：{project/REVIEW_ENTRY}')
                        verify_rules(project, instructions, staging)
                    if audit_fingerprint(project, rules_plan(project), skill_bytes) != fingerprint:
                        raise ValueError(f'项目规约在验收期间发生变化：{project}')
                    if receipt_before != receipt_after:
                        if read_regular(receipt_path) != receipt_before:
                            raise ValueError(f'安装回执在安装期间发生变化：{receipt_path}')
                        published.add(receipt_path)
                        write_atomic(receipt_path, receipt_after)
        counts = {status: sum(value == status for _, value in plan.values())
                  for status in ('缺失', '待更新', '已退役', '已同步')}
        print(f"新增 {counts['缺失']} · 更新 {counts['待更新']} · "
              f"移除退役 {counts['已退役']} · 跳过 {counts['已同步']}")
        print(f'Codex 角色 {len(roles)} 项，项目规约已验收，MCP 无安装项。')
