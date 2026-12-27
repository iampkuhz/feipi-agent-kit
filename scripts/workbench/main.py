#!/usr/bin/env python3
"""个人工作台：固定组件、明确方向、复用组件原有能力。"""
import argparse
from contextlib import suppress
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import urllib.request

MIN_PYTHON = (3, 6) if sys.argv[1:3] in (['install', 'linux'], ['doctor', 'linux']) else (3, 11)
if sys.version_info < MIN_PYTHON:
    # 管理终端可能先找到 macOS 自带的 Python。仅对 Multica 复用 PATH 中可用的新版解释器。
    if sys.argv[1:2] == ['multica']:
        for minor in range(11, 16):
            candidate = shutil.which(f'python3.{minor}')
            if candidate and not subprocess.call([candidate, '-I', '-c',
                                                  'import sys; sys.exit(sys.version_info < (3, 11))']):
                os.execv(candidate, [candidate, '-B', *sys.argv])
    sys.exit(f'工作台需要 Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} 或更新版本'
             f'（当前 {sys.version.split()[0]}）。请将新版 python3 放在 PATH 前面。')

ROOT = Path(__file__).resolve().parents[2]
# 工作台与脱离源码运行的自启脚本共用同一就绪合同。
sys.path.insert(0, str(ROOT/'tools/runtime'))
sys.path.insert(0, str(ROOT/'scripts/harness'))
from validate_registry import SEGMENT, parse_registry
from service_health import wait_service
from rollback import rollback_on_failure
import zsh_config
from agent_config import (MODES, current_project, initialize_project, installation_lock,
                          profile_mappings, profile_receipt, profile_updates, session_brief, write_atomic)

HOME = Path.home()
STATE = HOME / '.local/state/feipi-workbench'
RUNTIME = HOME / '.local/share/feipi-workbench'
ENV_HISTORY_LABEL = 'com.feipi.env-history'
MAC_DESKTOP = {
    'desktop/karabiner/karabiner.json': '.config/karabiner/karabiner.json',
    'desktop/iterm2/profile.json': 'Library/Application Support/iTerm2/DynamicProfiles/dotfiles.json',
}
COMPONENTS = ('mac', 'linux', 'skills', 'services', 'openclaw', 'openclash', 'codex')
SERVICE_SCRIPTS = {'litellm': 'gateway/litellm/scripts/litellm.sh',
                   'searxng': 'search/searxng/scripts/searxng.sh',
                   'crawl4ai': 'crawl/crawl4ai/scripts/crawl4ai.sh',
                   'diagrams': 'diagram/diagrams.sh',
                   'fastmcp': 'gateway/fastmcp/scripts/fastmcp.sh',
                   'otel': 'gateway/otel/scripts/otel.sh'}
SERVICE_ACTIONS = {name: ('up', 'down', 'restart', 'status', 'logs') for name in SERVICE_SCRIPTS}
SERVICE_ACTIONS['omlx'] = ('up', 'down', 'restart', 'status', 'logs')
SERVICE_ACTIONS['openclaw'] = ('up', 'down', 'restart', 'status', 'logs')
SERVICE_ACTIONS['podman'] = ('check', 'ensure')
SERVICE_ACTIONS['startup'] = ('install', 'start', 'check')


def run(args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def private_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_name(path.name + '.new')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    temp.chmod(0o600)
    os.replace(temp, path)


def source_git(*args):
    """仅用于读取工作台源码清单和安装回执的提交号。"""
    git = ['git', '-C', str(ROOT)]
    env = dict(os.environ, LC_ALL='C')
    result = subprocess.run([*git, *args], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    denied = result.stderr.rstrip().endswith((b': Permission denied', b': Operation not permitted'))
    if result.returncode == 128 and denied:
        # 由 Git 自己定位系统配置。只有它重现同一权限错误时，才为本次查询跳过系统配置。
        system = subprocess.run([*git, 'config', '--system', '--list', '--name-only'], env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if system.returncode and system.stderr == result.stderr:
            return subprocess.check_output([*git, *args], env=dict(os.environ, GIT_CONFIG_NOSYSTEM='1'))
    if result.stderr:
        sys.stderr.write(os.fsdecode(result.stderr))
    result.check_returncode()
    return result.stdout


def source_files(directory):
    """沿用 Git 忽略规则，包括用户尚未提交的源码，排除缓存与私有目录。"""
    data = source_git('ls-files', '--cached', '--others', '--exclude-standard', '-z', '--',
                      str(directory.relative_to(ROOT)))
    return sorted({ROOT / name for name in data.decode().split('\0') if name and (ROOT/name).is_file()})


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def skill_selections():
    path = STATE/'skills.json'
    return json.loads(path.read_text()).get('selections', {}) if path.is_file() else {}


def mappings(component, selections=None):
    """列出用于配置发布或状态比较的仓库文件与运行目标。"""
    result = {}
    base = ROOT / 'components' / component
    if component == 'codex':
        return profile_mappings(ROOT, codex_home())
    if component == 'linux':
        package = base/'zsh'
        for relative, src in zsh_config.shared_files(ROOT, source_files):
            result['zsh/'+str(relative)] = (src, RUNTIME/'linux/dotfiles'/relative)
        modules = [src for src in source_files(package/'.interactive_zsh_config')
                   if src.parent == package/'.interactive_zsh_config' and src.match('[0-9][0-9]-*.zsh')]
        if not modules:
            raise ValueError('缺少 Linux Zsh 配置模块')
        for src in [package/'.zshrc', *modules]:
            if not src.is_file() or src.resolve() != package.resolve()/src.relative_to(package):
                raise ValueError('Linux 配置来源无效：' + str(src))
            result[str(src.relative_to(base))] = (src, RUNTIME/'linux/dotfiles'/src.relative_to(package))
        editor = base/'neovim/init.lua'
        if not editor.is_file() or editor.resolve() != base.resolve()/'neovim/init.lua':
            raise ValueError('Linux Neovim 配置来源无效：' + str(editor))
        result['neovim/init.lua'] = (editor, RUNTIME/'linux/dotfiles/init.lua')
    elif component == 'mac':
        for relative, src in zsh_config.shared_files(ROOT, source_files):
            result['zsh/'+str(relative)] = (src, HOME/relative)
        result['zsh/.zshrc'] = (base/'zsh/.zshrc', HOME/'.zshrc')
        for package, directory in [('zsh', '.interactive_zsh_config'), ('neovim', '.config'), ('qwen', '.qwen')]:
            for src in source_files(base/package/directory):
                relative = src.relative_to(base/package)
                if any(part == '.env' or part.startswith('.env.') for part in relative.parts):
                    continue
                if not src.resolve().is_relative_to((base/package).resolve()):
                    raise ValueError('dotfile 来源越过包目录：' + str(src))
                result[str(src.relative_to(base))] = (src, HOME/relative)
        for relative, target in MAC_DESKTOP.items():
            result[relative] = (base/relative, HOME/target)
    elif component == 'openclaw':
        for rel in ['openclaw.json', 'scripts/transcribe-audio-omlx.sh']:
            result[rel] = (base/rel, HOME/'.openclaw'/rel)
        manifest = json.loads((base/'templates/workspace/manifest.json').read_text())
        for rel in manifest['files']:
            if Path(rel).is_absolute() or '..' in Path(rel).parts:
                raise ValueError('workspace manifest 路径越界')
            result['templates/workspace/'+rel] = (base/'templates/workspace'/rel, HOME/'.openclaw/workspace'/rel)
    elif component == 'services':
        for src in source_files(ROOT/'tools'):
            if any(x in src.parts for x in ['config', 'settings', 'compose']):
                rel = str(src.relative_to(ROOT))
                result[rel] = (src, RUNTIME/'services'/rel)
        for src in source_files(ROOT/'runtimes/fastmcp'):
            if src.suffix == '.py' or src.name in ('Containerfile', 'pyproject.toml'):
                rel = str(src.relative_to(ROOT))
                result[rel] = (src, RUNTIME/'services'/rel)
    elif component == 'skills':
        skill_entries = {ROOT / entry['path']: entry for entry in parse_registry(ROOT)}
        skill_clients = ('codex', 'cursor', 'claude', 'qwen', 'qoder', 'openclaw')
        if selections is None:
            selections = skill_selections()
        clients = {client: HOME/('.'+client)/'skills' for client in (*skill_clients, 'agents')}
        clients['codex'] = codex_home()/'skills'
        clients['openclaw'] = Path(os.environ.get('OPENCLAW_HOME', HOME/'.openclaw'))/'skills'
        selected_by_client = {client: selections.get(str(path.resolve())) for client, path in clients.items()}
        project_clients = {client: ROOT/('.agents' if client == 'codex' else '.'+client)/'skills'
                           for client in skill_clients}
        for src in source_files(ROOT/'skills'):
            directory = next((parent for parent in src.parents if parent in skill_entries), None)
            if directory is None or skill_entries[directory]['domain'] == 'feitato':
                continue
            relative = src.relative_to(directory)
            if any(part in ('maintenance', 'tests', 'evals', 'node_modules', '__pycache__')
                   for part in relative.parts) or relative.suffix == '.pyc':
                continue
            entry = skill_entries[directory]
            name = entry['name']
            if entry['install-scope'] == 'project':
                destinations = {client: path for client, path in project_clients.items()
                                if (path / name / 'SKILL.md').is_file()}
            else:
                destinations = {}
                for client, path in clients.items():
                    selected = selected_by_client[client]
                    if entry['domain'] == 'life':
                        enabled = name in (selected or ()) or (path/name).is_dir()
                    elif selected is not None:
                        enabled = '*' in selected or name in selected
                    else:
                        enabled = path.parent.is_dir() and client != 'agents'
                    if enabled:
                        destinations[client] = path
            for client, destination in destinations.items():
                result[f'{client}/{name}/{relative}'] = (src, destination/name/relative)
    return result


def differences(component):
    changed = []
    local = profile_receipt(STATE/'mac.json').get('local_desktop', []) if component == 'mac' else []
    for name, (src, live) in mappings(component).items():
        if (name in MAC_DESKTOP and name in local and not live.is_symlink()
                and live.is_file() and live.resolve() == HOME.resolve()/MAC_DESKTOP[name]):
            print('使用本机桌面配置：' + str(live))
            continue
        linked = component != 'mac' or (
            live.is_symlink() and live.resolve() == (RUNTIME/'mac/dotfiles'/live.relative_to(HOME)).resolve()
        )
        if not linked or digest(src) != digest(live):
            changed.append(name)
            print(('缺少运行文件' if not live.exists() else '存在差异') + ': ' + name)
    if not changed:
        print(component + ': 受管配置内容一致。')
    return changed


def snapshot(source, target, files=None):
    stage = target.with_name(target.name+'.new')
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True, mode=0o700)
    if files is None:
        files = {src: src.relative_to(source) for src in source_files(source)}
    for src, relative in files.items():
        dst = stage/relative
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    if target.exists():
        shutil.rmtree(target)
    os.replace(stage, target)


def receipt(component, pairs, **metadata):
    private_json(STATE/(component+'.json'), {
        'source': str(ROOT), 'component': component, **metadata,
        'head': source_git('rev-parse', 'HEAD').decode('ascii').strip(),
        'applied_at': datetime.datetime.now().astimezone().isoformat(),
        'files': {name: digest(src) for name, (src, _) in pairs.items()},
        'note': '包含未提交工作，以文件摘要为准；不代表真实功能验收通过。'})


def codex_home():
    return Path(os.environ.get('CODEX_HOME', str(HOME/'.codex'))).expanduser().resolve()


def install_codex():
    target = codex_home()
    pairs = profile_mappings(ROOT, target)
    record = STATE/'codex.json'
    with installation_lock(STATE):
        previous = profile_receipt(record)
        updates = profile_updates(pairs, previous, target)
        wanted = {name: digest(source) for name, (source, _) in pairs.items()}
        if updates or previous.get('codex_home') != str(target) or previous.get('files') != wanted:
            target.mkdir(parents=True, exist_ok=True, mode=0o700)
            with rollback_on_failure([*updates, record]):
                for path, content in updates.items():
                    write_atomic(path, content)
                receipt('codex', pairs, codex_home=str(target))
    print('Codex 命名档位已就绪：feipi-develop、feipi-review。')


def linux_nvim_entry():
    """已有 Neovim 配置由用户维护。只在空入口发布默认配置。"""
    config = Path(os.environ.get('XDG_CONFIG_HOME') or HOME/'.config')
    directory = config/'nvim'
    entry = directory/'init.lua'
    if not config.is_absolute():
        raise ValueError('XDG_CONFIG_HOME 必须是绝对路径')
    if config.is_symlink() or directory.is_symlink() or os.path.lexists(directory/'init.vim'):
        return None
    if os.path.lexists(entry):
        if not entry.is_symlink() or Path(os.readlink(entry)) != RUNTIME/'linux/dotfiles/init.lua':
            return None
    return entry


class LinuxConfigConflict(ValueError):
    """本机配置尚未发布，错误中已给出对应的处理步骤。"""


def linux_changes_message(pairs, changes):
    lines = ['以下文件有本机改动。继续安装会先备份，再换成仓库版本。原改动不会自动生效。']
    for name, (path, _) in sorted(changes.items()):
        entry = HOME/path.name
        label = f'~/{path.name} → ' if entry.is_symlink() and entry.resolve() == path else ''
        lines.append(f'  {label}{path}')
        if name in pairs:
            source = pairs[name][0].relative_to(ROOT)
            lines.append('  在仓库根目录查看差异（仓库 → 本机）')
            lines.append(f'  git diff --no-index -- {shlex.quote(str(source))} {shlex.quote(str(path))}')
        else:
            lines.append('  仓库已移除此文件，继续后只保留备份。')
    return '\n'.join(lines)


def linux_config_current(pairs, changes=None):
    """只接管入口及有回执的运行副本，避免覆盖用户手改的模块。"""
    runtime = RUNTIME/'linux'
    package = runtime/'dotfiles'
    entries = [HOME/name for name in ('.zshenv', '.zprofile', '.zshrc')]
    for directory in (HOME/'.local', RUNTIME.parent, RUNTIME, runtime, STATE.parent, STATE,
                      runtime/'custom', runtime/'custom/themes', runtime/'custom/plugins', package):
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError('Linux 发布目录冲突：' + str(directory))
    zsh_config.check_entries(HOME)
    zsh_config.local_entries(HOME, pairs)
    for entry in entries:
        if entry.is_symlink():
            if Path(os.readlink(entry)) != (package/entry.name).relative_to(HOME):
                raise LinuxConfigConflict(f'保留已有的外部链接 {entry} → {os.readlink(entry)}\n'
                                          '请先核对并移走该链接，再运行 ./workbench install linux。')
        elif entry.exists() and not entry.is_file():
            raise ValueError('Zsh 入口冲突：' + str(entry))
    record = profile_receipt(STATE/'linux.json')
    if record and record.get('component') != 'linux':
        raise ValueError('Linux 组件安装回执不符')
    known = record.get('files', {})
    if not known and package.is_dir() and any(package.iterdir()):
        raise LinuxConfigConflict(f'没有找到上次安装的文件记录，已保留整个运行目录 {package}\n'
                                  f'请检查 {STATE / "linux.json"}。确认记录丢失后，将运行目录整体移到备份位置，'
                                  '再运行 ./workbench install linux。')
    wanted = {name: digest(src) for name, (src, _) in pairs.items()}
    modified = {}
    for path in sorted(package.rglob('*')):
        if (path.parent == package and path.name in ('.zsh_config', '.interactive_zsh_config', '.shared_zsh_config')
                and path.is_dir() and not path.is_symlink()):
            continue
        name = 'neovim/init.lua' if path == package/'init.lua' else 'zsh/' + str(path.relative_to(package))
        if path.is_symlink() or not path.is_file() or name not in known:
            raise LinuxConfigConflict(
                f'无法确认由工作台管理，已保留 {path}\n'
                f'请核对并将该项移到 {package} 之外，再运行 ./workbench install linux。')
        actual = digest(path)
        if actual != known[name] and actual != wanted.get(name):
            modified[name] = (path, actual)
    editor = linux_nvim_entry()
    if modified:
        if changes is None:
            raise LinuxConfigConflict(linux_changes_message(pairs, modified) +
                                      '\n请运行 ./workbench install linux 选择是否备份并继续。')
        changes.update(modified)
        return False
    return all(p.is_symlink() for p in entries) and (editor is None or editor.is_symlink()) and known == wanted and all(
        digest(target) == wanted[name] for name, (_, target) in pairs.items())


def check_zsh(pairs, scratch):
    # 一次编译整组文件，不执行用户配置。用户目录安装的 Zsh 不依赖系统模块路径。
    run(['zsh', '-fc', 'zcompile -U "$@"', 'zsh', Path(scratch)/'check.zwc',
         *(source for name, (source, _) in pairs.items() if name.startswith('zsh/'))])


def confirm_linux_changes(pairs, changes):
    summary = linux_changes_message(pairs, changes)
    if sys.stdin.isatty() and sys.stderr.isatty():
        print(summary, file=sys.stderr)
        print('备份上述文件并继续安装？输入 y 继续，回车保留现状并退出 [y/N] ', end='', file=sys.stderr, flush=True)
        if sys.stdin.readline().strip().lower() in ('y', 'yes'):
            return
        raise LinuxConfigConflict('已取消安装，原配置未变。需要时重新运行 ./workbench install linux。')
    raise LinuxConfigConflict(summary + '\n无交互终端，已保留原配置。确认要备份并替换时，运行 ./workbench install linux --backup-and-replace。')


def backup_linux_changes(package, changes):
    backup = Path(tempfile.mkdtemp(prefix='linux-backup-', dir=str(STATE)))
    for path, expected in changes.values():
        target = backup/path.relative_to(package)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target, follow_symlinks=False)
        if target.is_symlink() or digest(target) != expected:
            raise LinuxConfigConflict(f'备份校验失败，未替换 {path}。请检查后重新运行 ./workbench install linux。')
    print(f'已备份本机改动到 {backup}，请按需从中迁移个人设置。', flush=True)


def install_linux(*, backup_and_replace=False):
    if sys.platform != 'linux':
        raise ValueError('请在支持的 Linux 系统上安装终端组件')
    base = ROOT/'components/linux'
    package = RUNTIME/'linux/dotfiles'
    entry, record = HOME/'.zshrc', STATE/'linux.json'
    print('正在检查 Linux 终端配置和本机改动…', flush=True)
    pairs = mappings('linux')
    changes = {}
    linux_config_current(pairs, changes)
    if changes and not backup_and_replace:
        confirm_linux_changes(pairs, changes)
    print('正在检查系统依赖，缺少的软件包需要联网安装…', flush=True)
    run(['bash', base/'bootstrap/packages.sh', 'install'])
    with installation_lock(STATE, '.linux.lock'), tempfile.TemporaryDirectory(prefix='linux-zsh-') as scratch:
        # 插件更新独立于配置回滚，先排除源码中已有的语法错误。
        check_zsh(pairs, scratch)
        print('正在检查 Zsh 插件和开发工具的上游版本…', flush=True)
        run(['bash', base/'bootstrap/ohmyzsh.sh', 'install'])
        run(['bash', base/'bootstrap/tools.sh', 'install'])
        # 下载期间源码可能已变，最终检查、发布和回执使用同一份副本。
        checked = {}
        for name, (source, target) in mappings('linux').items():
            copy = Path(scratch)/name
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, copy)
            checked[name] = (copy, target)
        check_zsh(checked, scratch)
        editor = linux_nvim_entry()
        if editor is None:
            print('保留本机 Neovim 配置。')
        current_changes = {}
        current = linux_config_current(checked, current_changes)
        if current_changes != changes:
            raise LinuxConfigConflict('安装期间本机配置再次变化，未替换配置。请重新运行 ./workbench install linux 核对。')
        if current:
            print('终端配置已是最新，保留现有文件。')
        else:
            print('正在发布 Linux 终端配置…', flush=True)
            stage = package.with_name('dotfiles.new')
            for path in (stage, record.with_name('linux.json.new')):
                if os.path.lexists(path):
                    raise ValueError('发布临时路径已存在：' + str(path))
            if changes:
                backup_linux_changes(package, changes)
            if entry.is_file() and not entry.is_symlink():
                backup = Path(tempfile.mkdtemp(prefix='linux-backup-', dir=str(STATE)))/'.zshrc'
                shutil.copy2(entry, backup)
                print('已备份原有 Zsh 配置：' + str(backup), flush=True)
            entries = [HOME/name for name in ('.zshenv', '.zprofile', '.zshrc')]
            originals = zsh_config.local_entries(HOME, checked)
            paths = [package, stage, *entries, *originals.values(), record, record.with_name('linux.json.new')]
            if editor is not None and not editor.is_symlink():
                paths.append(editor)
            with rollback_on_failure(paths):
                snapshot(base, package, {src: target.relative_to(package) for src, target in checked.values()})
                zsh_config.preserve_entries(STATE, originals, [])
                for path in entries:
                    if not path.is_symlink():
                        with suppress(FileNotFoundError):
                            path.unlink()
                        path.symlink_to((package/path.name).relative_to(HOME))
                if editor is not None and not editor.is_symlink():
                    editor.parent.mkdir(parents=True, exist_ok=True)
                    editor.symlink_to(package/'init.lua')
                receipt('linux', checked)
    print('Linux 终端配置已就绪。运行 ./workbench doctor linux 检查安装。')
    print(f'运行 {shlex.quote(shutil.which("zsh"))} -l 试用，未更改登录 Shell。')


def install(component, agent=None, skill=None, group=None, *, full=False):
    if group:
        if component != 'skills' or skill or group != 'life':
            raise ValueError('请单独指定 Skill 分组 life')
        members = [entry['name'] for entry in parse_registry(ROOT) if entry['domain'] == group]
        if not members:
            raise ValueError('分组中没有可安装的 Skill')
        for member in members:
            install('skills', agent, member)
        return
    if (agent is not None or skill is not None) and component != 'skills':
        raise ValueError('--agent/--skill 只适用于 install skills')
    if skill is not None and not re.fullmatch(SEGMENT, skill):
        raise ValueError(f'无效的 Skill 名称：{skill!r}')
    skill_args = []
    if agent:
        skill_args += ['--agent', agent]
    if skill:
        skill_args += ['--skill', skill]
    if component == 'codex':
        install_codex()
        return
    if component == 'linux':
        install_linux()
        return
    if component == 'openclash':
        run([sys.executable, ROOT/'components/openclash/router.py', 'apply'])
        return
    base = ROOT/'components'/component
    pairs = {} if component == 'skills' else mappings(component)
    if component == 'mac':
        runtime = RUNTIME/'mac'
        if full:
            mac_link_conflicts(pairs)
            run(['bash', base/'bootstrap/run.sh'])
            # 依赖安装或用户并发编辑后再次检查，避免覆盖刚出现的文件。
            pairs = mappings(component)
        replace, standalone, local_desktop = mac_link_conflicts(pairs)
        # 私有文件不进入 Stow 包、受管摘要或回滚清单，失败时也不改写它们。
        pairs = {name: pair for name, pair in pairs.items() if name not in local_desktop}
        detach = [path for path in local_desktop.values() if path.is_symlink()]
        originals = zsh_config.local_entries(HOME, pairs)
        changed = zsh_config.mac_changes(HOME, runtime/'dotfiles', profile_receipt(STATE/'mac.json').get('files', {}))
        storage = zsh_config.storage_link(HOME)
        runtime_files = {src: Path('dotfiles')/target.relative_to(HOME) for src, target in pairs.values()}
        env_history = Path('bootstrap/env-history.py')
        runtime_files[base/env_history] = env_history
        history_plist = HOME/'Library/LaunchAgents'/(ENV_HISTORY_LABEL+'.plist')
        # 父目录是旧目录链接时，只备份该链接，避免通过它写入子文件。
        paths = [runtime, history_plist, STATE/'mac.json', *originals.values(), *replace, *detach, *(
            target for _, target in pairs.values() if not any(parent in replace for parent in target.parents)
        )]
        if storage:
            paths.append(storage[0])
    elif component == 'skills':
        clients = {'codex': '.codex', 'cursor': '.cursor', 'claudecode': '.claude', 'qwen': '.qwen',
                   'qoder': '.qoder', 'openclaw': '.openclaw', '': '.agents'}
        selected = [agent] if agent else [name for name in clients if name]
        roots = []
        for name in selected:
            if name == 'codex':
                base = Path(os.environ.get('CODEX_HOME', str(HOME/'.codex')))
            elif name == 'openclaw':
                base = Path(os.environ.get('OPENCLAW_HOME', str(HOME/'.openclaw')))
            else:
                base = HOME/clients[name]
            if agent or base.is_dir():
                roots.append(base/'skills')
        if not roots:
            roots = [HOME/'.agents/skills']
        paths = roots
        selections = skill_selections()
        user_scope = True
        if skill:
            entry = next((entry for entry in parse_registry(ROOT) if entry['name'] == skill), None)
            if entry is None:
                raise ValueError('未找到唯一 skill：'+skill)
            if entry['domain'] == 'feitato':
                raise ValueError('Feitato 只支持整套项目安装：workbench install feitato [项目目录]')
            source = ROOT/entry['path']
            if entry['install-scope'] == 'project':
                user_scope = False
                directory = '.agents' if agent in (None, 'codex') else clients[agent]
                roots = [ROOT/directory/'skills']
                skill_args += ['--dir', str(ROOT)]
            # 与安装器一致，只扫描被选 skill 的运行脚本中的直接共享依赖。
            shared = set()
            for script in source.rglob('*.sh'):
                if any(x in ('maintenance', 'tests', 'evals', 'node_modules') for x in script.relative_to(source).parts):
                    continue
                for name in re.findall(r'\$REPO_ROOT/([A-Za-z0-9._-]+)', script.read_text()):
                    if name != 'skills' and not name.startswith('.') and (ROOT/name).exists():
                        shared.add(name)
            paths = [p/skill for p in roots] + [p.parent/name for p in roots for name in sorted(shared)]
        if user_scope:
            for root in roots:
                key = str(root.resolve())
                selected_names = set(selections.get(key, []))
                if key not in selections and any(root.glob('feipi-*/.feipi-agent-kit-source')):
                    selected_names.add('*')
                selections[key] = sorted(selected_names | {skill or '*'})
    elif component == 'services':
        run(['bash', ROOT/'scripts/bootstrap/setup.sh'])
        paths = [RUNTIME/'services']
    else:
        paths = [t for _, t in pairs.values()] + [HOME/'.openclaw/.env']
    with rollback_on_failure(paths):
        if component == 'mac':
            # 桌面应用可能沿受管链接原地保存。发布会重建运行目录，先把改动转为本机文件。
            for path in detach:
                with tempfile.TemporaryDirectory(dir=path.parent, prefix='.desktop-') as tmp:
                    saved = Path(tmp)/'saved'
                    shutil.copy2(path, saved)
                    os.replace(saved, path)
            for path in local_desktop.values():
                print('保留本机桌面配置：' + str(path), flush=True)
            if standalone:
                STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
                backup = Path(tempfile.mkdtemp(prefix='mac-links-', dir=str(STATE)))/'links.json'
                private_json(backup, {str(p.relative_to(HOME)): os.readlink(p) for p in sorted(standalone)})
                print('已记录旧 dotfiles 链接，原仓库保留：' + str(backup), flush=True)
            zsh_config.preserve_entries(STATE, originals, changed)
            if storage:
                link, target = storage
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(os.path.relpath(target, link.parent))
            snapshot(base, runtime, runtime_files)
            for path in replace:
                path.unlink()
            stow = ['stow', '--dir', runtime.resolve(), '--target', HOME.resolve(), '--no-folding']
            # 独立 HOME 屏蔽用户 .stowrc，同时避免 Stow 展开路径时读取空 HOME。
            environment = dict(os.environ, HOME=str(runtime.resolve()))
            environment.pop('STOW_DIR', None)
            run([*stow, '--simulate', 'dotfiles'], cwd=runtime, env=environment)
            run([*stow, 'dotfiles'], cwd=runtime, env=environment)
            receipt(component, pairs, local_desktop=sorted(local_desktop))
            run([sys.executable, runtime/env_history, 'install'])
            print('Mac 配置已发布，新开终端或 Agent 会话生效。')
            if not full:
                print('本次未更新软件。按需运行 ./workbench upgrade mac。')
            return
        elif component == 'skills':
            run(['bash', ROOT/'scripts/install_skills.sh', '--copy', *skill_args])
            receipt_client = 'claude' if agent == 'claudecode' else agent
            optional = {entry['name'] for entry in parse_registry(ROOT) if entry['domain'] == 'life'}
            pairs = {name: pair for name, pair in mappings(component, selections).items()
                     if (not agent or name.split('/')[0] == receipt_client)
                     and (not skill or name.split('/')[1] == skill)
                     and (skill or name.split('/')[1] not in optional)
                     and (skill or not pair[1].is_relative_to(ROOT))}
        elif component == 'services':
            snapshot(ROOT/'tools', RUNTIME/'services/tools')
            snapshot(ROOT/'runtimes/fastmcp', RUNTIME/'services/runtimes/fastmcp')
            print('运行定义已安装。对需要更新的服务执行 ./workbench service <名称> restart。')
        else:
            run(['bash', base/'scripts/deploy.sh', '--yes'])
        if component == 'skills':
            receipt(component, pairs, selections=selections)
        else:
            receipt(component, pairs)


def doctor(component):
    failed = False
    if component is not None:
        chosen = [component]
    elif sys.platform == 'linux':
        chosen = [name for name in COMPONENTS if name == 'linux' or
                  (name != 'mac' and (STATE/(name+'.json')).exists())]
    else:
        chosen = [name for name in COMPONENTS if name != 'linux' and
                  (name != 'codex' or (STATE/'codex.json').exists())]
    for name in chosen:
        print('\n['+name+']', flush=True)
        if name in ('mac', 'openclaw', 'services'):
            changed = differences(name)
            failed |= bool(changed)
        if name == 'linux':
            bootstrap = ROOT/'components/linux/bootstrap'
            try:
                run(['bash', bootstrap/'packages.sh', 'check'])
                if not linux_config_current(mappings(name)):
                    print('Linux 终端入口、运行副本或回执不一致，请检查后重新安装。', file=sys.stderr)
                    failed = True
                else:
                    print('Linux 终端入口、运行副本和回执一致。')
                run(['bash', bootstrap/'ohmyzsh.sh', 'check'])
                run(['bash', bootstrap/'tools.sh', 'check'])
            except (OSError, ValueError, subprocess.CalledProcessError) as exc:
                print('Linux 终端检查未通过：' + str(exc), file=sys.stderr)
                failed = True
        elif name == 'codex':
            target = codex_home()
            record = STATE/'codex.json'
            installed = profile_receipt(record)
            pairs = profile_mappings(ROOT, target)
            wanted = {name: digest(source) for name, (source, _) in pairs.items()}
            failed |= bool(differences(name))
            if (any(live.is_symlink() for _, live in pairs.values())
                    or installed.get('codex_home') != str(target)
                    or installed.get('files') != wanted):
                print('Codex 档位的来源或安装位置无法确认。')
                failed = True
        elif name == 'mac':
            package = RUNTIME/'mac/dotfiles'
            if not changed and (package/'.zshenv').is_file():
                try:
                    zsh_config.check_mac_environment(HOME, package, ENV_HISTORY_LABEL)
                    print('共享 Zsh、子进程和环境历史监听配置正常。')
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    print('Mac 开发环境检查失败：' + str(error))
                    failed = True
            for command in ['brew', 'git', 'stow', 'zsh', 'nvim', 'node', 'python3', 'podman']:
                found = shutil.which(command)
                if not found:
                    # SSH/launchd 不读取交互 PATH；只读探测 Homebrew 原生位置，避免误报需重装。
                    found = shutil.which(command, path='/opt/homebrew/bin:/usr/local/bin')
                if command == 'node' and not found and (Path(os.environ.get('NVM_DIR', str(HOME/'.nvm')))/'nvm.sh').is_file():
                    checked = subprocess.run(['bash', str(ROOT/'components/mac/bootstrap/environment.sh'), 'check'],
                                             capture_output=True, text=True, timeout=30)
                    if checked.returncode == 0:
                        found = checked.stdout.splitlines()[0]
                print(('发现' if found else '缺少')+': '+command+((' → '+found) if found else '；先 workbench install mac --full'))
                failed |= not bool(found)
        elif name == 'skills':
            print('更新技能：./workbench install skills')
            failed |= bool(differences(name))
            installed = mappings(name)
            optional = {entry['name'] for entry in parse_registry(ROOT) if entry['domain'] == 'life'}
            for skill in sorted(optional & {key.split('/')[1] for key in installed}):
                from local_cli import skill_dependencies
                print(f'更新选装技能：./workbench install skills --skill {skill}')
                skill_dependencies(RUNTIME, skill)
            linked = {str(live.parent) for _, live in installed.values()
                      if live.is_symlink() or any(p.is_symlink() for p in live.parents if p != HOME)}
            if linked:
                print('发现源码链接模式；执行 workbench install skills 恢复实拷。'); failed = True
        elif name == 'services':
            failed |= not services_ready()
        elif name == 'openclaw':
            try:
                status = openclaw_status()
                ok = status['service']['runtime']['status'] == 'running' and status['rpc']['ok']
                print('Gateway: '+('运行且 RPC 可连接；真实交互需另验' if ok else '未就绪'))
                failed |= not ok
            except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
                print('Gateway 状态未能核实'); failed = True
        elif name == 'openclash':
            proc = subprocess.run(['python3', str(ROOT/'components/openclash/router.py'), 'doctor'])
            failed |= proc.returncode != 0
        if not (STATE/(name+'.json')).exists():
            print('无工作台安装回执；不能认定已接管。'); failed = True
    print('\n这是配置/服务层检查；真实使用证据见 docs/workbench-validation.md。')
    return int(failed)


def services_ready():
    """当前工作流必需 LiteLLM；其他服务按需启用，不以未启动判错。"""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://localhost:4000/health/readiness', timeout=5) as response:
            ready = response.status == 200
        data = json.loads(subprocess.check_output(['podman', 'inspect', 'litellm-proxy-podman'], text=True, stderr=subprocess.DEVNULL))
        owned = any(m.get('Source') == str(RUNTIME/'services/tools/gateway/litellm/config/config.yaml')
                    and m.get('Destination') == '/app/config.yaml' for m in data[0].get('Mounts', []))
        print('LiteLLM：就绪='+str(ready)+'；配置挂载来自运行副本='+str(owned))
        print('SearXNG / Crawl4AI / OTel 按需启用；未启动不视为当前工作流缺项。')
        return ready and owned
    except (OSError, ValueError, subprocess.CalledProcessError):
        print('LiteLLM 未就绪或来源未接管：先 workbench install services，再 service litellm restart；检查私有 env 和 Podman。')
        return False


def openclaw_gateway(*args):
    environment = ROOT/'components/mac/bootstrap/environment.sh'
    return ['bash', '-c', 'set -e; source "$1"; shift; exec openclaw gateway "$@"', '--', environment, *args]


def openclaw_status(*args):
    result = run(openclaw_gateway('status', '--json', *args), capture_output=True, text=True, timeout=30)
    return json.loads(result.stdout)


def openclaw_service(action):
    if action == 'logs':
        run(['tail', '-n', '50', HOME/'Library/Logs/openclaw/gateway.log'])
    elif action == 'status':
        run(openclaw_gateway('status', '--require-rpc'), timeout=30)
    elif action == 'down':
        run(openclaw_gateway('stop', '--force'), timeout=60)
    else:
        status = openclaw_status('--no-probe')
        gateway = status.get('gateway', {})
        port = gateway.get('port')
        if gateway.get('bindMode') != 'loopback' or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError('仅支持有效本机回环地址上的 OpenClaw Gateway。')
        installed = status.get('service', {})
        if not installed.get('command'):
            run(openclaw_gateway('install'), timeout=60)
        elif installed.get('runtime', {}).get('status') != 'running':
            run(openclaw_gateway('start'), timeout=60)
        elif action == 'restart':
            run(openclaw_gateway('restart'), timeout=60)
        wait_service('openclaw', f'http://127.0.0.1:{port}/readyz', seconds=45)


def service(component, args):
    allowed = SERVICE_ACTIONS.get(component, ())
    if not args or args[0] not in allowed:
        raise ValueError(component + ' 支持的操作为 ' + ' / '.join(allowed))
    action, *extra = args
    if extra and not (component == 'litellm' and action == 'logs' and extra in (['postgres'], ['all'])):
        raise ValueError('额外参数仅用于 service litellm logs postgres 或 logs all。')
    if component == 'podman':
        run([sys.executable, ROOT/'tools/runtime/podman.py', *args])
    elif component == 'omlx':
        run([sys.executable, ROOT/'scripts/workbench/omlx_service.py', *args])
    elif component == 'openclaw':
        openclaw_service(action)
    elif component == 'startup':
        script = RUNTIME/'services/tools/runtime/startup.py'
        if not script.is_file():
            raise ValueError('先 workbench install services，发布独立自启运行副本。')
        if args == ['install']:
            plist = HOME/'Library/LaunchAgents/com.feipi.podman-services.plist'
            with rollback_on_failure([plist]):
                run([sys.executable, script, *args])
        else:
            run([sys.executable, script, *args])
    elif component in SERVICE_SCRIPTS:
        script = RUNTIME/'services/tools'/SERVICE_SCRIPTS[component]
        if not script.exists():
            raise ValueError('尚未安装运行定义：先 ./workbench install services')
        run(['bash', script, *args])
        endpoints = {'litellm': 'http://localhost:4000/health/readiness',
                     'searxng': 'http://127.0.0.1:8873/healthz',
                     'fastmcp': 'http://127.0.0.1:18080/healthz',
                     'crawl4ai': 'http://127.0.0.1:11235/health'}
        if component in endpoints and action in ('up', 'restart'):
            wait_service(component, endpoints[component])


def mac_link_conflicts(pairs):
    """接受已知旧发布与同内容副本，拒绝覆盖其他用户文件。"""
    runtime = RUNTIME/'mac'
    package = runtime/'dotfiles'
    legacy = {HOME/target for target, source in [
        ('.zsh_config', 'zsh/.zsh_config'), ('bin', 'zsh/bin'), ('.config/nvim', 'neovim/.config/nvim'),
    ] if (HOME/target).is_symlink() and (HOME/target).resolve() == (runtime/source).resolve()}
    old_root = zsh_config.standalone_mac_root(HOME, ROOT/'components/mac')
    if old_root == runtime.resolve():
        old_root = None
    standalone = set(zsh_config.retired_mac_links(HOME, old_root)) if old_root else set()
    legacy.update(standalone)
    replace = sorted(legacy)
    local_desktop = {}
    known = profile_receipt(STATE/'mac.json').get('files', {})
    zsh_config.check_entries(HOME)
    originals = zsh_config.local_entries(HOME, pairs)
    zsh_config.mac_changes(HOME, package, known)
    for path in (runtime, runtime.parent, runtime.parent.parent, HOME/'Library/LaunchAgents'):
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError('发布目录存在冲突：' + str(path))
    for name, (source, target) in pairs.items():
        relative = target.relative_to(HOME)
        parents = [HOME/parent for parent in relative.parents if parent != Path('.')]
        for parent in reversed(parents):
            if parent in legacy:
                break
            if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
                raise ValueError('配置父路径存在冲突：' + str(parent))
        if any(parent in legacy for parent in parents):
            continue
        expected = (package/relative).resolve()
        if target.is_symlink():
            resolved = target.resolve()
            # 仅识别工作台运行目录里的已发布链接。外部链接继续按原有冲突规则检查。
            if (name in MAC_DESKTOP and resolved in (package.resolve()/relative, runtime.resolve()/name)
                    and target.is_file() and digest(target) not in (known.get(name), digest(source))):
                local_desktop[name] = target
                continue
            if resolved == expected and not target.readlink().is_absolute():
                continue
            if (old_root and (name == 'zsh/.zshrc' or name.startswith(('neovim/', 'qwen/')))
                    and resolved == old_root/name):
                standalone.add(target)
            elif resolved not in (expected, source.resolve(), (runtime/name).resolve()):
                raise ValueError(f'配置链接存在冲突：{target} -> {os.readlink(target)}。'
                                 '未改动原链接，请核对来源并保留需要的个人配置。')
            replace.append(target)
        elif target in originals:
            replace.append(target)
        elif name in MAC_DESKTOP and target.is_file():
            local_desktop[name] = target
        elif target.exists():
            current = digest(target)
            if current is None or current not in (digest(source), digest(runtime/name), known.get(name)):
                raise ValueError('配置文件已存在且内容不同，请先检查：' + str(target))
            replace.append(target)
    targets = {target for _, target in pairs.values()}
    for old in package.rglob('*'):
        target = HOME/old.relative_to(package)
        parents = (parent for parent in target.parents if parent != HOME and HOME in parent.parents)
        if (old.is_file() and target not in targets and target.is_symlink()
                and not any(parent.is_symlink() for parent in parents) and target.resolve() == old.resolve()):
            replace.append(target)
    return replace, standalone, local_desktop


def interrupt_feitato_install(_signum, _frame):
    # 让第一次终止请求进入安装回滚，避免再次终止打断恢复。
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise InterruptedError('收到终止信号')


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(prog='./workbench', description='个人工作台')
    sub = p.add_subparsers(dest='action')
    sub.add_parser('multica', help='装配当前 Multica 工作区工程配置')
    if sys.argv[1:2] == ['multica']:
        entry = ROOT/'components/multica/runtime/main.py'
        # 让发布入口独自处理 Ctrl+C，避免外层收到同一信号后终止写入查回。
        os.execv(sys.executable, [sys.executable, '-B', str(entry), *sys.argv[2:]])
    doctor_parser = sub.add_parser('doctor', help='检查配置与运行状态')
    doctor_parser.add_argument('component', choices=(*COMPONENTS, 'feitato', 'cli'), nargs='?')
    doctor_parser.add_argument('path', nargs='?', type=Path, help='Feitato 项目目录或 CLI 名称')
    install_parser = sub.add_parser('install', help='准备依赖并发布组件配置')
    # Python 3.6 的 add_subparsers 尚不接受 required 关键字。
    install_components = install_parser.add_subparsers(dest='component')
    install_components.required = True
    for component in COMPONENTS:
        parser = install_components.add_parser(component, allow_abbrev=False)
        if component in ('mac', 'linux'):
            parser.add_argument('--h', action='help', help=argparse.SUPPRESS)
        if component == 'mac':
            parser.description = '默认仅发布本地配置和环境历史，不联网升级。单独更新软件用 ./workbench upgrade mac。'
            parser.add_argument('--full', action='store_true', help='新机先联网安装和更新软件，再发布配置')
        elif component == 'linux':
            parser.description = ('检查并安装 Zsh、插件和开发工具，发布终端配置。发现受管文件有本机改动时询问是否备份并替换，'
                                  '默认保留并退出。安装后运行 ./workbench doctor linux 检查。')
            parser.add_argument('--backup-and-replace', action='store_true',
                                help='无需询问，先备份有改动的受管配置，再用仓库版本替换。原改动不会自动生效')
        elif component == 'skills':
            parser.add_argument('--agent', choices=('codex', 'cursor', 'claudecode', 'qwen', 'qoder', 'openclaw'),
                                help='限定目标客户端')
            selection = parser.add_mutually_exclusive_group()
            selection.add_argument('--skill', help='限定已注册的技能')
            selection.add_argument('--group', choices=('life',), help='仅安装选装分组及其 CLI 依赖')
    upgrade_parser = sub.add_parser('upgrade', help='更新 Mac 软件或受管命令行工具')
    upgrades = upgrade_parser.add_subparsers(dest='component')
    upgrades.required = True
    mac_upgrade = upgrades.add_parser('mac', help='补装并升级 Mac 软件，不发布配置', allow_abbrev=False)
    mac_upgrade.add_argument('scope', nargs='?', choices=('brew', 'tools', 'apps'),
                             help='brew 开发清单，tools 语言工具、Agent CLI 和 Zsh 插件，apps 桌面应用。省略时全部更新')
    for group in (install_components, upgrades):
        cli = group.add_parser('cli', help='用户级命令行工具', allow_abbrev=False)
        selection = cli.add_mutually_exclusive_group(required=True)
        selection.add_argument('name', nargs='?', help='点名工具，如 opencli 或 bdpan')
        selection.add_argument('--group', help='显式选择可选组，life 为生活类（bdpan）')
        cli.add_argument('version', nargs='?', help='默认最新稳定版，可指定完整版本，OpenCLI 还支持通配范围')
    feitato_parser = install_components.add_parser('feitato', help='整套安装项目级 Feitato 和 Codex 角色，打印规约初始化提示词')
    feitato_parser.add_argument('path', nargs='?', type=Path, help='项目目录，默认当前 Git 项目')
    project_parser = sub.add_parser('project', help='初始化或检查本机项目绑定')
    project_actions = project_parser.add_subparsers(dest='operation')
    project_actions.required = True
    for operation in ('init', 'doctor'):
        project_actions.add_parser(operation).add_argument('path', nargs='?', type=Path, default=Path.cwd())
    session_parser = sub.add_parser('session', help='为指定项目生成一次性会话简报')
    session_parser.add_argument('mode', choices=MODES)
    session_parser.add_argument('path', nargs='?', type=Path, default=Path.cwd())
    session_parser.add_argument('--base', help='只读审阅的基线提交')
    session_parser.add_argument('--head', help='只读审阅的候选提交')
    verify_parser = sub.add_parser('verify', help='在本机独立副本中运行指定提交的项目 Gate')
    verify_parser.add_argument('--project', type=Path, default=Path.cwd(), help='项目目录，默认当前 Git 项目')
    verify_parser.add_argument('--head', required=True, help='待验收的本地提交或引用')
    verify_parser.add_argument('command', nargs=argparse.REMAINDER, metavar='-- 命令 [参数 ...]')
    service_parser = sub.add_parser('service', help='管理工作台托管的本地服务')
    services = service_parser.add_subparsers(dest='component')
    services.required = True
    for component, actions in SERVICE_ACTIONS.items():
        parser = services.add_parser(component, help=' / '.join(actions))
        if component == 'litellm':
            operations = parser.add_subparsers(dest='operation')
            operations.required = True
            for operation in actions:
                operation_parser = operations.add_parser(operation)
                if operation == 'logs':
                    operation_parser.add_argument('log_scope', choices=('postgres', 'all'), nargs='?',
                                                  help='省略时查看网关日志')
        else:
            parser.add_argument('operation', choices=actions)
    a = p.parse_args()
    if a.action is None:
        p.print_help()
    elif getattr(a, 'component', None) == 'cli':
        from local_cli import manage, manage_group
        if a.action == 'doctor':
            return manage(RUNTIME, a.action, str(a.path))
        if a.group is not None:
            if a.version is not None:
                p.error('指定版本时请点名一个 CLI')
            return manage_group(RUNTIME, a.action, a.group)
        return manage(RUNTIME, a.action, a.name, a.version if a.version is not None else 'latest')
    elif a.action == 'upgrade' and a.component == 'mac':
        run(['bash', ROOT/'components/mac/bootstrap/run.sh', *([a.scope] if a.scope else [])])
    elif a.action == 'doctor':
        if a.component == 'feitato':
            from feitato import doctor_feitato
            return doctor_feitato(ROOT, a.path)
        if a.path is not None:
            doctor_parser.error('项目目录只适用于 doctor feitato')
        return doctor(a.component)
    elif a.action == 'install':
        if a.component == 'mac':
            if (sys.platform != 'darwin' or os.getuid() == 0 or not os.environ.get('HOME')
                    or not HOME.is_absolute() or HOME == Path('/') or not HOME.is_dir()):
                raise ValueError('请以 macOS 普通用户在有效的 HOME 下安装配置。')
            if not a.full:
                missing = [name for name in ('git', 'stow') if not shutil.which(name)]
                if missing:
                    raise ValueError('缺少 '+', '.join(missing)+'，请先准备这些工具或运行 ./workbench install mac --full。')
            install('mac', full=a.full)
        elif a.component == 'linux':
            try:
                install_linux(backup_and_replace=a.backup_and_replace)
            except LinuxConfigConflict as exc:
                print('Linux 安装未完成。' + str(exc), file=sys.stderr)
                return 1
            except subprocess.CalledProcessError as exc:
                if len(exc.cmd) < 2 or exc.cmd[0] != 'bash':
                    raise
                stage = {'packages.sh': '系统依赖', 'ohmyzsh.sh': 'Zsh 插件', 'tools.sh': '开发工具'}
                name = stage.get(Path(exc.cmd[1]).name, '依赖')
                print(f'Linux 安装未完成。{name}准备失败，尚未替换终端配置。'
                      '请按上方提示处理后重新运行 ./workbench install linux。', file=sys.stderr)
                return 1
        elif a.component == 'feitato':
            from feitato import install_feitato
            previous_handler = signal.signal(signal.SIGTERM, interrupt_feitato_install)
            try:
                install_feitato(ROOT, a.path)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                print(f'Feitato 安装未完成：{exc}', file=sys.stderr)
                return 1
            finally:
                signal.signal(signal.SIGTERM, previous_handler)
        else:
            install(a.component, getattr(a, 'agent', None), getattr(a, 'skill', None), getattr(a, 'group', None))
    elif a.action == 'project':
        if a.operation == 'init':
            initialize_project(ROOT, a.path)
        else:
            project, _ = current_project(ROOT, a.path)
            print(f'项目绑定一致，入口可定位：{project}')
    elif a.action == 'session':
        if (a.base is not None or a.head is not None) and (a.mode != 'review' or a.base is None or a.head is None):
            session_parser.error('--base 和 --head 须在 review 模式下同时提供')
        session_brief(ROOT, a.path, a.mode, base=a.base, head=a.head)
    elif a.action == 'verify':
        from local_gate import run_local_gate
        if len(a.command) < 2 or a.command[0] != '--':
            verify_parser.error('请在 -- 后提供项目 Gate 命令')
        return run_local_gate(a.project, a.head, a.command[1:])
    elif a.action == 'service':
        arguments = [a.operation]
        if getattr(a, 'log_scope', None):
            arguments.append(a.log_scope)
        service(a.component, arguments)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print('未完成：'+str(exc)+'\n已完成阶段可保留；修复后重试同一组件。', file=sys.stderr)
        sys.exit(1)
