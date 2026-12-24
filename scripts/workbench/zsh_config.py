"""发布前识别已有 Zsh 入口，私有脚本只在原用户目录中保存。"""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile


def shared_files(root, source_files):
    base = root/'components/zsh'
    modules = base/'.shared_zsh_config'
    files = [base/'.zshenv', base/'.zprofile', *(p for p in source_files(modules) if p.parent == modules)]
    for source in files:
        relative = source.relative_to(base)
        if not source.is_file() or source.resolve() != base.resolve()/relative:
            raise ValueError('共享 Zsh 配置来源无效：' + str(source))
        if source.parent == modules and not (source.match('[0-9][0-9]-*.zsh') or source.name == 'read-settings.zsh'):
            continue
        yield relative, source


def check_entries(home):
    for name in ('.zshenv', '.zprofile', '.zshrc'):
        cache = home/(name+'.zwc')
        if os.path.lexists(cache):
            raise ValueError('请先移走旧的 Zsh 编译缓存：' + str(cache))


# 两代旧包曾用不同的 Homebrew 文件名。个人编号脚本不在迁移范围内。
OLD_MAC_MODULES = (
    '00-core.zsh', '04-homebrew.zsh', '05-completion-fpath.zsh', '09-nvm-path.zsh',
    '10-ohmyzsh.zsh', '20-aliases.zsh', '30-completion.zsh', '40-homebrew.zsh',
    '50-dev-paths.zsh', '60-pyenv.zsh', '61-rbenv.zsh', '62-nvm.zsh', '70-ai.zsh', '99-sdkman.zsh',
)


def standalone_mac_root(home, source):
    """从 Stow 入口确认旧仓库，不凭目录名接管个人链接。"""
    entry = home/'.zshrc'
    if not entry.is_symlink():
        return None
    path = entry.resolve()
    if path.parts[-2:] != ('zsh', '.zshrc') or not path.is_file():
        return None
    root = path.parent.parent
    if root == source.resolve():
        return root
    readme = root/'README.md'
    if (root/'bootstrap/macosinit.sh').is_file() and readme.is_file():
        with readme.open('rb') as stream:
            if stream.readline(128).strip() == b'# iampkuhz dotfiles':
                return root
    return None


def retired_mac_links(home, root):
    # 新 .zshrc 仍加载个人扩展，旧包的模块不能再执行一次。
    for directory, names in (('.zsh_config', OLD_MAC_MODULES), ('bin', ('doctor-zsh-config',))):
        folder = home/directory
        if folder.is_symlink():
            if folder.resolve() == root/'zsh'/directory:
                if directory == '.zsh_config' and any(p.name not in names for p in folder.glob('*.zsh')):
                    raise ValueError(f'旧目录有个人扩展，请先保留并移出这些脚本：{folder} -> {folder.readlink()}')
                yield folder
            continue
        for name in names:
            link = folder/name
            if link.is_symlink() and link.resolve() == root/'zsh'/directory/name:
                yield link
    nvim = home/'.config/nvim'
    if not nvim.parent.is_symlink() and nvim.is_symlink() and nvim.resolve() == root/'neovim/.config/nvim':
        yield nvim


def local_entries(home, pairs):
    """保留用户已有的启动逻辑。新入口会在相同阶段读取 .local 文件。"""
    originals = {}
    for name in ('.zshenv', '.zprofile'):
        path = home/name
        if 'zsh/'+name not in pairs or path.is_symlink() or not path.is_file():
            continue
        source = pairs['zsh/'+name][0]
        if path.read_bytes() == source.read_bytes():
            continue
        local = home/(name+'.local')
        if os.path.lexists(local):
            raise ValueError('已有两份本机启动配置，均已保留：' + str(local))
        originals[path] = local
    return originals


def mac_changes(home, package, recorded):
    """不覆盖手改的受管模块。只迁移能用上次安装摘要完整识别的旧 PATH 追加行。"""
    added = b'export PATH="$HOME/.local/share/feipi-storage-env/bin:$PATH"'
    backup = []
    for name, expected in recorded.items():
        if not name.startswith('zsh/') or '..' in Path(name).parts:
            continue
        entry = package/Path(name).relative_to('zsh')
        if not entry.is_file():
            continue
        data = entry.read_bytes()
        if hashlib.sha256(data).hexdigest() == expected:
            continue
        original = data.rstrip(b'\r\n')
        if name == 'zsh/.zshrc' and original.endswith(added):
            prefix = original[:-len(added)]
            if any(hashlib.sha256(value).hexdigest() == expected
                   for value in (prefix, prefix.rstrip(b'\r\n')+b'\n')):
                backup.append(entry)
                continue
        raise ValueError('保留运行目录中的本机改动：' + str(entry))
    return backup


def storage_link(home):
    # 独立工具的解释器由它自己的 shebang 指定，避免把整套 python/pip 加入 PATH。
    tool = home/'.local/share/feipi-storage-env/bin/feipi-storage'
    link = home/'.local/bin/feipi-storage'
    if tool.is_file() and os.access(str(tool), os.X_OK) and not os.path.lexists(link):
        if link.parent.is_symlink():
            raise ValueError('用户命令目录是外部链接，未修改：' + str(link.parent))
        return link, tool
    return None


def preserve_entries(state, originals, changed):
    if not originals and not changed:
        return
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    backup = Path(tempfile.mkdtemp(prefix='zsh-backup-', dir=str(state)))
    for entry in [*originals, *changed]:
        shutil.copy2(entry, backup/entry.name)
    print('已备份原有 Zsh 入口：' + str(backup), flush=True)
    for entry, local in originals.items():
        # 同目录硬链接保证目标已存在时不会覆盖，随后由发布程序替换原入口。
        os.link(str(entry), str(local))


def check_mac_environment(home, package, label):
    """在受管副本中检查非交互命令，不执行个人启动脚本或输出任何配置值。"""
    import plistlib
    import subprocess

    check_entries(home)
    plist = home/'Library/LaunchAgents'/(label+'.plist')
    watched = set(plistlib.loads(plist.read_bytes()).get('WatchPaths', ()))
    for name in ('.env', '.env.shared', '.env.interactive'):
        source = home/name
        if not source.is_file() or not {str(source), str(source.resolve())} <= watched:
            raise ValueError('环境历史缺少有效入口或监听路径：' + name)
    # 不继承当前终端、IDE 或 Agent 注入的开发工具路径。
    # 使用运行目录的相对入口，兼容 macOS 系统 Zsh 对中文 ZDOTDIR 的处理。
    env = dict(HOME=str(home), ZDOTDIR='.', PATH='/usr/bin:/bin:/usr/sbin:/sbin', TERM='dumb')
    probe = """set -e
node --version >/dev/null
python3 -IB -c 'import subprocess; subprocess.run(["node", "--version"], check=True, stdout=subprocess.DEVNULL)'
if [[ -n ${JAVA_HOME:-} ]]; then
  [[ $(whence -p java) == "$JAVA_HOME/bin/java" ]] || exit 2
  java -version >/dev/null 2>&1
  javac -version >/dev/null 2>&1
fi
print -r -- ready
"""
    for mode in ('-c', '-lc'):
        result = subprocess.run(['/bin/zsh', mode, probe], env=env, cwd=package,
                                capture_output=True, timeout=15)
        if result.returncode or result.stdout != b'ready\n' or result.stderr:
            raise ValueError('Zsh '+mode+' 检查失败，请检查启动输出、Node、Python 和所选 JDK。')
