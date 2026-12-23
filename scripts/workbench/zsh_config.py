"""发布前识别已有 Zsh 入口，私有脚本只在原用户目录中保存。"""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile


def shared_files(root, source_files):
    base = root/'components/zsh'
    modules = base/'.shared_zsh_config'
    files = [base/'.zshenv', base/'.zprofile', *source_files(modules)]
    for source in files:
        relative = source.relative_to(base)
        if not source.is_file() or source.resolve() != base.resolve()/relative:
            raise ValueError('共享 Zsh 配置来源无效：' + str(source))
        if source.parent == modules and not source.match('*.zsh'):
            continue
        yield relative, source


def check_entries(home):
    for name in ('.zshenv', '.zprofile', '.zshrc'):
        cache = home/(name+'.zwc')
        if os.path.lexists(cache):
            raise ValueError('请先移走旧的 Zsh 编译缓存：' + str(cache))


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
