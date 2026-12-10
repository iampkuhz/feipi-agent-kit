"""安装并核对以 registry 为准的 Feitato 项目套件。"""

from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib
from tempfile import TemporaryDirectory

from agent_config import git, installation_lock, project_identity, read_regular, write_atomic
from rollback import RestoreAction, rollback_on_failure
from validate_registry import parse_registry

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from package_skill import (
    FEITATO_BUNDLE_MODE, FEITATO_NOTICE_FILE, FEITATO_SHARED_NOTICES, FEITATO_SKILL_NOTICES, MARKER,
)

ROLE_NAMES = ('feitato_worker', 'feitato_comment_reviewer')
BUNDLE_FORMAT = 2
INSTALL_IGNORE_FILES = (
    b'.agents/.install.lock', b'.agents/feitato-install.json', b'.agents/feitato-notices.txt',
)
DEFAULT_ROLE_CONFIG = b'features.multi_agent_v2 = true\n'
INSTALL_STYLES = {
    '缺失': ('新增', '1;32'),
    '待更新': ('更新', '1;34'),
    '已退役': ('移除退役', '1;33'),
    '已同步': ('跳过', '2'),
}
ROLE_RESOURCES = ('feitato-mode/SKILL.md', 'feitato-mode/worker.md',
                  'feitato-mode/references/project-tool-boundary.md',
                  'feitato-review-code-comments/references/comment-review.md',
                  'feitato-review-instructions/SKILL.md')
INITIALIZATION_PROMPT = '用 $feitato-mode 初始化项目规约。授权修订仓库规约及其引用的说明文档。'


def styled(style, text):
    if sys.stdout.isatty() and not os.environ.get('NO_COLOR') and os.environ.get('TERM') not in (None, '', 'dumb'):
        return f'\033[{style}m{text}\033[0m'
    return text


def project_destination(path):
    directory = (path if path is not None else Path.cwd()).expanduser().resolve(strict=True)
    if not directory.is_dir():
        raise ValueError(f'项目路径须是目录：{directory}')
    result = git(directory, 'rev-parse', '--show-toplevel')
    if result.returncode == 0:
        project = Path(result.stdout.strip()).resolve(strict=True)
        if not directory.is_relative_to(project):
            raise ValueError(f'目标目录 {directory} 不属于 Git 定位的项目 {project}')
    else:
        raise ValueError(f'Feitato 安装需要已初始化的 Git 项目：{directory}')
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


def managed(root, target, owned_skills, legacy_install):
    try:
        linked = target.is_symlink()
        if linked:
            source = Path(os.path.abspath(target.parent / target.readlink()))
        else:
            marker = target / MARKER
            if not target.is_dir() or marker.is_symlink():
                return False
            if not marker.exists():
                return target.name in owned_skills
            if not marker.is_file():
                return False
            source = Path(marker.read_text(encoding='utf-8').strip())
        if not source.is_absolute() or source.parts[-3:] != ('skills', 'feitato', target.name):
            return False
        checkout = source.parents[2].resolve()
        # V1 回执没有 Skill 清单，受管副本在目录中记录绝对来源。
        if legacy_install and not linked and not checkout.exists():
            return True
        return same_repository(root, checkout)
    except (OSError, UnicodeError, ValueError, RuntimeError):
        return False


def package(root, operation, source, destination):
    result = subprocess.run([sys.executable, root/'scripts/package_skill.py',
                             operation, source, destination, FEITATO_BUNDLE_MODE])
    if operation == 'compare' and result.returncode == 1:
        return False
    result.check_returncode()
    return True


def installation_plan(root, destination, owned_skills, legacy_install):
    sources = {entry['name']: root / entry['path'] for entry in parse_registry(root)
               if entry['domain'] == 'feitato'}
    if not sources:
        raise ValueError('registry 没有登记 Feitato 套件')
    plan = {}
    for name, source in sources.items():
        target = destination / name
        if not os.path.lexists(target):
            status = '缺失'
        elif not managed(root, target, owned_skills, legacy_install):
            status = '归属冲突'
        elif package(root, 'compare', source, target):
            status = '已同步'
        else:
            status = '待更新'
        plan[target] = (source, status)
    if destination.is_dir():
        for target in sorted(destination.iterdir()):
            if target not in plan and managed(root, target, owned_skills, legacy_install):
                plan[target] = (None, '已退役')
    return plan


def project_roles(root, project):
    role_dir = project/'.codex/agents'
    for directory in (role_dir.parent, role_dir):
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError(f'Codex 角色目录须为项目内的实际目录：{directory}')
    receipt_path = project/'.agents/feitato-install.json'
    raw = read_regular(receipt_path)
    receipt = json.loads(raw) if raw is not None else {'format': BUNDLE_FORMAT, 'skills': [], 'roles': {}, 'mcp': {}}
    if (not isinstance(receipt, dict) or receipt.get('format') not in (1, BUNDLE_FORMAT)
            or not isinstance(receipt.get('roles'), dict)
            or receipt.get('mcp') != {}):
        raise ValueError(f'Feitato 项目安装回执格式或 MCP 承接记录异常：{receipt_path}')
    if receipt['format'] == 1:
        receipt.setdefault('skills', [])
    skills = receipt.get('skills')
    if (not isinstance(skills, list)
            or any(not isinstance(name, str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]*', name) for name in skills)):
        raise ValueError(f'Feitato Skill 安装归属记录异常：{receipt_path}')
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
        owned = prior.get('managed') is True and (prior.get('sha256') == old_digest or existing == data)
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
    for name, prior in receipt['roles'].items():
        if (name in ROLE_NAMES or not re.fullmatch(r'feitato_[a-z0-9_]+', name)
                or not isinstance(prior, dict) or prior.get('managed') is not True):
            continue
        target = role_dir/f'{name}.toml'
        if target.is_symlink() or not target.is_file():
            continue
        existing = read_regular(target)
        if existing is not None and sha256(existing).hexdigest() == prior.get('sha256'):
            roles[target] = (existing, None, '已退役', None)
    return receipt_path, raw, receipt, roles


def notices_plan(root, project, receipt, skills):
    target = project/'.agents'/FEITATO_NOTICE_FILE
    sources = [root/name for name in FEITATO_SHARED_NOTICES]
    for source in sorted(path for path, _ in skills.values() if path is not None):
        sources.extend(source/name for name in FEITATO_SKILL_NOTICES if (source/name).is_file())
    sections = []
    texts = []
    for path in sources:
        body = path.read_bytes().rstrip()
        if not body:
            raise ValueError(f'套件许可来源为空：{path}')
        if any(body in included for included in texts):
            continue
        texts.append(body)
        sections.append(str(path.relative_to(root)).encode('utf-8') + b'\n\n' + body)
    wanted = b'\n\n'.join(sections) + b'\n'
    before = read_regular(target)
    owned = before is not None and sha256(before).hexdigest() in (
        receipt.get('notices_sha256'), receipt.get('pending_notices_sha256')
    )
    if before is None:
        status = '缺失'
    elif before == wanted:
        status = '已同步'
    elif owned:
        status = '待更新'
    else:
        status = '归属冲突'
    managed_digest = sha256(wanted).hexdigest() if owned or before is None else None
    return target, before, wanted, status, managed_digest


def feature_config_updates(source):
    newline = '\r\n' if '\r\n' in source else '\n'
    setting = 'multi_agent_v2 = true'
    yield 'features.' + setting + newline + source

    declarations = r'(?m)^[ \t]*(?:\[(?!\[)[^\r\n]*(?:\r?\n|$)|[^#=\r\n]+=[ \t]*\{)'
    for match in re.finditer(declarations, source):
        text = match.group()
        header = text.lstrip().startswith('[')
        try:
            if tomllib.loads(text if header else text + '}') != {'features': {}}:
                continue
        except tomllib.TOMLDecodeError:
            continue
        offset = match.end()
        if header:
            prefix = '' if text.endswith('\n') else newline
            yield source[:offset] + prefix + setting + newline + source[offset:]
        else:
            yield source[:offset] + setting + source[offset:]
            separator = ',' if source[offset:offset + 1].isspace() else ', '
            yield source[:offset] + setting + separator + source[offset:]


def project_role_config(project):
    path = project/'.codex/config.toml'
    original = read_regular(path)
    if original is None:
        return path, None, DEFAULT_ROLE_CONFIG
    source = original.decode('utf-8')
    # NaN 不等于自身，比较两份配置时保留浮点数字面量。
    current = tomllib.loads(source, parse_float=str)
    features = current.get('features', {})
    if not isinstance(features, dict):
        raise ValueError(f'Codex 配置的 features 须为 TOML 表：{path}')
    enabled = features.get('multi_agent_v2')
    if enabled is False:
        line = next((i for i, row in enumerate(source.splitlines(), 1) if 'multi_agent_v2' in row), 1)
        raise ValueError(f'{path}:{line} 显式禁用 Codex 项目派工，保留该设置并停止安装')
    if enabled is True:
        return path, original, original
    if enabled is not None:
        raise ValueError(f'Codex 配置的 features.multi_agent_v2 须为布尔值：{path}')
    expected = {**current, 'features': {**features, 'multi_agent_v2': True}}
    for updated in feature_config_updates(source):
        try:
            if tomllib.loads(updated, parse_float=str) == expected:
                return path, original, updated.encode('utf-8')
        except tomllib.TOMLDecodeError:
            continue
    raise ValueError(f'无法保留现有 Codex 配置并追加派工能力：{path}')


def install_ignore_paths(project, plan, roles, config_after):
    paths = [os.fsencode(target.relative_to(project)) + b'/'
             for target, (source, _) in plan.items() if source is not None]
    paths.extend(INSTALL_IGNORE_FILES)
    paths.extend(os.fsencode(target.relative_to(project)) for target, (_, _, _, record) in roles.items()
                 if record and record['managed'])
    if config_after == DEFAULT_ROLE_CONFIG:
        paths.append(b'.codex/config.toml')
    return paths


def unignored_install_paths(project, paths):
    result = subprocess.run(['git', '-C', project, 'check-ignore', '--no-index', '-z', '--stdin'],
                            input=b'\0'.join(paths) + b'\0', capture_output=True)
    if result.returncode not in (0, 1):
        raise ValueError(f'无法检查项目 Git 忽略规则：{os.fsdecode(result.stderr).strip()}')
    ignored = set(result.stdout.split(b'\0'))
    return [path for path in paths if path not in ignored]


def project_install_ignores(project, paths, original):
    missing = unignored_install_paths(project, paths)
    if not missing:
        return original
    content = original or b''
    newline = b'\r\n' if b'\r\n' in content else b'\n'
    if content and not content.endswith(b'\n'):
        content += newline
    return content + b''.join(b'/' + target + newline for target in missing)


def verify_source_files(root):
    for name in ROLE_RESOURCES:
        path = root/'skills/feitato'/name
        if read_regular(path) is None:
            raise ValueError(f'缺少 Feitato 角色或项目规约的运行文件：{path}')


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
    verify_source_files(root)
    project = destination.parent.parent
    _, _, receipt, roles = project_roles(root, project)
    legacy_install = receipt['format'] == 1 and receipt.get('native_project_roles') is True
    plan = installation_plan(root, destination, set(receipt['skills']), legacy_install)
    notice_path, _, _, notice_status, _ = notices_plan(root, project, receipt, plan)
    config_path, config_before, config_after = project_role_config(project)
    # 链接由 Skill 状态报告待更新或归属冲突。安装器移开旧链接后才能检查最终目录。
    directory_plan = {target: entry for target, entry in plan.items() if not target.is_symlink()}
    ignore_paths = install_ignore_paths(project, directory_plan, roles, config_after)
    ignore_path = project/'.gitignore'
    ignore_before = read_regular(ignore_path)
    ignore_after = project_install_ignores(project, ignore_paths, ignore_before)
    issues = [(target, status) for target, (_, status) in plan.items() if status != '已同步']
    role_issues = [(target, status) for target, (_, _, status, _) in roles.items() if status != '已同步']
    pending = issues + role_issues
    if notice_status != '已同步':
        pending.append((notice_path, notice_status))
    if config_before != config_after:
        pending.append((config_path, '待接通派工'))
    if ignore_before != ignore_after:
        pending.append((ignore_path, '待补充 Feitato 忽略规则'))

    if any(status == '归属冲突' for _, status in pending):
        print(styled('1;31', '[归属冲突] Feitato 套件有同名入口需要处理。'))
    elif pending:
        print(styled('1;33', '[待处理] Feitato 套件需同步。'))
    else:
        print(styled('1;32', '[通过] Feitato 套件已同步。'))

    print(f'Feitato 项目安装目录：{destination}')
    for target, status in pending:
        color = '1;31' if status == '归属冲突' else '1;33'
        label = styled(color, f'[{status}]')
        print(f'  {label} {target}')
    print(f'Skills 已同步 {len(plan) - len(issues)} 项，待处理 {len(issues)} 项。')
    print(f'Codex 角色已同步 {len(roles) - len(role_issues)} 项，待处理 {len(role_issues)} 项。')
    print('项目规约初始化在独立 Codex 会话办理。')
    return int(bool(pending))


def entry_identity(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino, info.st_mode


def skill_contents(path):
    # 发布时只移动根目录，子项的身份及修改时间保持不变。
    contents = {}
    for item in path.rglob('*'):
        info = item.lstat()
        contents[item.relative_to(path)] = (info.st_dev, info.st_ino, info.st_ctime_ns)
    return contents


def install_feitato(root, path):
    destination = project_destination(path)
    project = destination.parent.parent
    verify_source_files(root)
    with installation_lock(destination.parent):
        if project_destination(project) != destination:
            raise ValueError(f'项目安装目录在预检期间发生变化：{destination}')
        receipt_path, receipt_before, receipt, roles = project_roles(root, project)
        owned_skills = set(receipt['skills'])
        legacy_install = receipt['format'] == 1 and receipt.get('native_project_roles') is True
        plan = installation_plan(root, destination, owned_skills, legacy_install)
        notice_path, notice_before, notice_after, notice_status, notice_digest = notices_plan(root, project, receipt, plan)
        conflicts = [str(target) for target, (_, status) in plan.items() if status == '归属冲突']
        conflicts.extend(str(target) for target, (_, _, status, _) in roles.items() if status == '归属冲突')
        if notice_status == '归属冲突':
            conflicts.append(str(notice_path))
        if conflicts:
            raise ValueError('Feitato 同名入口归属冲突，已停止安装：\n  ' + '\n  '.join(conflicts))
        config_path, config_before, config_after = project_role_config(project)
        ignore_paths = install_ignore_paths(project, plan, roles, config_after)
        skill_changes = {target: (source, status) for target, (source, status) in plan.items()
                         if status != '已同步'}
        original_skills = {target: None if status == '缺失' else entry_identity(target)
                           for target, (_, status) in skill_changes.items()}
        linked_skills = [target for target, (source, _) in skill_changes.items()
                         if source is not None and target.is_symlink()]
        ignore_path = project/'.gitignore'
        ignore_before = read_regular(ignore_path)
        ignore_after = ignore_before
        if not linked_skills:
            ignore_after = project_install_ignores(project, ignore_paths, ignore_before)
        role_changes = {target: (old, data, status) for target, (old, data, status, _) in roles.items()
                        if status != '已同步'}
        active_skills = sorted(target.name for target, (source, _) in plan.items() if source is not None)
        claims = {**receipt, 'skills': sorted(owned_skills.union(active_skills))}
        if notice_before != notice_after:
            claims['pending_notices_sha256'] = notice_digest
        # 保留 V1 回执格式，安装中断后才能认领尚未替换的旧副本。
        receipt_claimed = (json.dumps(claims, ensure_ascii=False, indent=2) + '\n').encode('utf-8') if claims != receipt else None
        receipt['roles'] = {target.stem: role[3] for target, role in roles.items() if role[3] is not None}
        receipt['format'] = BUNDLE_FORMAT
        receipt['skills'] = active_skills
        receipt['notices_sha256'] = notice_digest
        receipt.pop('pending_notices_sha256', None)
        # This receipt tracks installed files. Old audit fields predate the separate initialization step.
        receipt.pop('instruction_audit', None)
        receipt.pop('native_project_roles', None)
        receipt_after = (json.dumps(receipt, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        # Include every path that may change in the existing rollback transaction.
        changes = [*skill_changes, *role_changes]
        if notice_before != notice_after:
            changes.append(notice_path)
        if config_before != config_after:
            changes.append(config_path)
        if linked_skills or ignore_before != ignore_after:
            changes.append(ignore_path)
        if receipt_before != receipt_after or receipt_claimed is not None:
            changes.append(receipt_path)
        print(f'Feitato 项目安装目录：{destination}', flush=True)
        if changes:
            with TemporaryDirectory(prefix='.feitato-', dir=destination.parent) as temp:
                staging = Path(temp)
                previous = staging/'.previous'
                previous.mkdir()
                staged_skills = {}
                for target, (source, _) in skill_changes.items():
                    if source is None:
                        continue
                    staged = staging/target.name
                    staged.mkdir(mode=0o700)
                    package(root, 'stage', source, staged)
                    staged_skills[target] = entry_identity(staged), skill_contents(staged)
                published_files = {}

                def publish_file(target, data, mode=None):
                    def record(temporary):
                        if mode is not None:
                            temporary.chmod(mode)
                        # 在原子替换前记下身份，回执的两次发布都可能是最后一次成功写入。
                        published_files.setdefault(target, {})[entry_identity(temporary)] = data

                    write_atomic(target, data, before_replace=record)

                def vacate_skill(target):
                    prior = previous/target.name
                    expected = None if os.path.lexists(prior) else original_skills[target]
                    current = entry_identity(target)
                    if current != expected or (
                        current is not None and not managed(root, target, owned_skills, legacy_install)
                    ):
                        raise ValueError(f'Skill 在安装期间出现归属冲突：{target}')
                    if current is not None:
                        target.rename(prior)

                def restore_action(target):
                    if target in skill_changes:
                        if target in staged_skills and not (staging/target.name).exists():
                            try:
                                identity, contents = staged_skills[target]
                                if entry_identity(target) == identity and skill_contents(target) == contents:
                                    return RestoreAction.REPLACE
                            except OSError:
                                pass
                            return RestoreAction.KEEP_BACKUP
                        if os.path.lexists(previous/target.name):
                            return RestoreAction.IF_ABSENT
                        return RestoreAction.SKIP
                    if target not in published_files:
                        return RestoreAction.SKIP
                    publication = published_files[target]
                    if publication is None:
                        return RestoreAction.IF_ABSENT
                    try:
                        identity = entry_identity(target)
                        if identity in publication and read_regular(target) == publication[identity]:
                            return RestoreAction.REPLACE
                    except (OSError, ValueError):
                        pass
                    return RestoreAction.KEEP_BACKUP

                with rollback_on_failure(changes, restore=restore_action):
                    destination.mkdir(exist_ok=True)
                    # 移开已备份的旧链接，Git 才能按目录路径判定。补规则后再发布 Skill。
                    for target in linked_skills:
                        vacate_skill(target)
                    if linked_skills:
                        ignore_after = project_install_ignores(project, ignore_paths, ignore_before)
                    if ignore_before != ignore_after:
                        if read_regular(ignore_path) != ignore_before:
                            raise ValueError(f'项目 .gitignore 在安装期间发生变化：{ignore_path}')
                        ignore_mode = ignore_path.stat().st_mode & 0o777 if ignore_before is not None else 0o644
                        publish_file(ignore_path, ignore_after, ignore_mode)
                        print(f'  {ignore_path.name}', flush=True)
                    receipt_current = receipt_before
                    if receipt_claimed is not None:
                        if read_regular(receipt_path) != receipt_current:
                            raise ValueError(f'安装回执在安装期间发生变化：{receipt_path}')
                        publish_file(receipt_path, receipt_claimed)
                        receipt_current = receipt_claimed
                    if notice_before != notice_after:
                        if read_regular(notice_path) != notice_before:
                            raise ValueError(f'套件许可文件在安装期间发生变化：{notice_path}')
                        publish_file(notice_path, notice_after)
                        print(f'  {notice_path.name}', flush=True)
                    for target, (source, status) in skill_changes.items():
                        vacate_skill(target)
                        if source is not None:
                            (staging/target.name).replace(target)
                        action, color = INSTALL_STYLES[status]
                        print(f'  {styled(color, f"[{action}]")} {target.name}', flush=True)
                    for target, (old, data, status) in role_changes.items():
                        if read_regular(target) != old:
                            raise ValueError(f'角色在安装期间发生变化：{target}')
                        if data is None:
                            published_files[target] = None
                            target.unlink()
                        else:
                            target.parent.mkdir(parents=True, exist_ok=True)
                            publish_file(target, data)
                        action, color = INSTALL_STYLES[status]
                        print(f'  {styled(color, f"[{action}角色]")} {target.stem}', flush=True)
                    if config_before != config_after:
                        if read_regular(config_path) != config_before:
                            raise ValueError(f'项目 Codex 配置在安装期间发生变化：{config_path}')
                        config_path.parent.mkdir(parents=True, exist_ok=True)
                        config_mode = config_path.stat().st_mode & 0o777 if config_before is not None else 0o600
                        publish_file(config_path, config_after, config_mode)
                    verify_bundle_files(project, roles)
                    if read_regular(ignore_path) != ignore_after:
                        raise ValueError(f'Feitato 忽略规则写入后内容不一致：{ignore_path}')
                    unignored = unignored_install_paths(project, ignore_paths)
                    if unignored:
                        paths = '、'.join(os.fsdecode(target) for target in unignored)
                        raise ValueError(f'项目 Git 忽略规则未生效：{paths}')
                    if read_regular(notice_path) != notice_after:
                        raise ValueError(f'Feitato 套件许可文件安装字节不一致：{notice_path}')
                    for target, (source, _) in skill_changes.items():
                        if source is not None and not package(root, 'compare', source, target):
                            raise ValueError(f'Feitato 安装副本与当前来源不一致：{target}')
                    if receipt_current != receipt_after:
                        if read_regular(receipt_path) != receipt_current:
                            raise ValueError(f'安装回执在安装期间发生变化：{receipt_path}')
                        publish_file(receipt_path, receipt_after)
        totals = []
        for status, (action, color) in INSTALL_STYLES.items():
            count = sum(value == status for _, value in plan.values())
            totals.append(styled(color if count else '2', f'{action} {count}'))
        print(' · '.join(totals))
        print(f"套件安装：完成。Codex 角色 {len(receipt['roles'])} 项，MCP 无安装项。")
        print('项目规约初始化：本次安装未执行。')
        print(f'\n{styled("1;36", "初始化提示词")}')
        print(f'目标仓库：{project}')
        print('复制两条 --- 之间的内容，粘贴到该目录的新 Codex 会话。')
        print(f'\n---\n{styled("36", INITIALIZATION_PROMPT)}\n---')
