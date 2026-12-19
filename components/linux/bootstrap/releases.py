"""安装上游稳定版。只替换能证明归属的工具代码，用户的 SDK、插件和默认选择留在原目录。"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HOME = Path.home()
BIN = HOME/'.local/bin'
ROOT = HOME/'.local/share/feipi-workbench/linux'
REPOS = {'nvim': 'neovim/neovim-releases', 'pyenv': 'pyenv/pyenv',
         'nvm': 'nvm-sh/nvm', 'sdkman': 'sdkman/sdkman-cli'}
# 只管理上游程序目录，尤其不能把整个 plugins、versions、alias 或 candidates 当成程序覆盖。
CODE = {'nvm': ('nvm.sh', 'nvm-exec', 'bash_completion', 'package.json', 'LICENSE.md'),
        'pyenv': ('bin', 'libexec', 'completions', 'pyenv.d', 'man', 'src', 'LICENSE',
                  'plugins/pyenv-binary', 'plugins/pyenv-link', 'plugins/python-build'),
        'sdkman': ('bin', 'src', 'contrib', 'var/version')}
ENTRY = {'nvm': 'nvm.sh', 'pyenv': 'bin/pyenv', 'sdkman': 'bin/sdkman-init.sh'}
RECEIPT = '.feipi-release'


def version(tag):
    if not re.fullmatch(r'v?[0-9]+(?:\.[0-9]+){1,3}', tag):
        raise ValueError('上游未返回稳定版号：'+tag)
    return tuple(map(int, tag.lstrip('v').split('.')))


def curl(url, *args):
    return subprocess.check_output(['curl', '-fL', '--proto', '=https', '--connect-timeout', '8',
                                    '--max-time', '90', '--retry', '1', *args, url])


def latest(name):
    base = 'https://github.com/'+REPOS[name]+'/releases/'
    # 普通云终端常共用 GitHub API 限额。用官方 latest 重定向取稳定标签。
    try:
        url = curl(base+'latest', '-sSI', '-o', os.devnull, '-w', '%{url_effective}').decode()
    except subprocess.CalledProcessError:
        return None
    if not url.startswith(base+'tag/'):
        raise ValueError('发布地址不符：'+url)
    tag = url.split('/')[-1]
    version(tag)
    return tag


def asset(name, tag, filename, tmp):
    repo = REPOS[name]
    page = curl('https://github.com/'+repo+'/releases/expanded_assets/'+tag, '-sS').decode()
    path = '/'+repo+'/releases/download/'+tag+'/'+filename
    # SHA 必须和文件名来自同一行发布资产，避免误取相邻架构或源码包的摘要。
    part = page.partition('href="'+path+'"')[2].split('</li>')[0].split('<a ')[0]
    match = re.search(r'sha256:([a-f0-9]{64})\b', part)
    if not match:
        raise ValueError('缺少官方发布包或 SHA-256：'+filename)
    target = tmp/filename
    curl('https://github.com'+path, '--progress-bar', '-o', str(target))
    if hashlib.sha256(target.read_bytes()).hexdigest() != match.group(1):
        raise ValueError('下载文件摘要不符：'+filename)
    return target


def editor(tag, arch):
    link = BIN/'nvim'
    if link.is_symlink():
        executable = Path(os.readlink(str(link)))
        old = executable.parent.parent
        if (old.parent != ROOT or not old.name.startswith('nvim-') or old.is_symlink()
                or executable != old/'bin/nvim'):
            print('沿用外部 Neovim：'+str(link))
            return
        if link.is_file() and (not tag or version(old.name[5:]) >= version(tag)):
            return
    elif shutil.which('nvim'):
        print('沿用外部 Neovim：'+shutil.which('nvim'))
        return
    elif link.exists():
        raise ValueError('保留已有入口：'+str(link))
    if not tag:
        raise ValueError('无法查询 Neovim 稳定版')
    dest = ROOT/('nvim-'+tag.lstrip('v'))
    if os.path.lexists(dest):
        raise ValueError('保留现有目录，请检查 '+str(dest))
    if not arch:
        raise ValueError('当前架构需要预装 Neovim')
    with tempfile.TemporaryDirectory(dir=str(ROOT)) as d:
        tmp = Path(d)
        folder = 'nvim-linux-'+arch
        bundle = asset('nvim', tag, folder+'.tar.gz', tmp)
        subprocess.run(['tar', '-xzf', str(bundle)], cwd=d, check=True)
        subprocess.run([str(tmp/folder/'bin/nvim'), '--version'], stdout=subprocess.DEVNULL, check=True)
        (tmp/folder).rename(dest)
    with tempfile.TemporaryDirectory(dir=str(BIN)) as d:
        path = Path(d)/'nvim'
        path.symlink_to(dest/'bin/nvim')
        os.replace(str(path), str(link))


def fingerprint(root, parts):
    h = hashlib.sha256()
    for part in parts:
        path = root/part
        if not os.path.lexists(path) or (path.parent != root and path.parent.is_symlink()):
            raise ValueError('缺少工具文件或父目录为链接：'+str(path))
        files = [path]
        if not path.is_symlink() and path.is_dir():
            files.extend(sorted(path.rglob('*')))
        for f in files:
            if f.is_symlink():
                data = b'L'+os.readlink(str(f)).encode()
            elif f.is_file():
                data = b'F'+f.read_bytes()
            elif f.is_dir():
                continue
            else:
                raise ValueError('不支持的工具文件：'+str(f))
            h.update(str(f.relative_to(root)).encode()+b'\0'+hashlib.sha256(data).digest())
    return h.hexdigest()


# 仅用于识别二期未写回执的官方副本。未知来源、Git 工作区和手改过的安装都不接管。
LEGACY = {
    'f05b5332d2abc4ce4ef4c127f45b3e4e6bc6957e2e98f1c18a1b71b2787c6065': 'v2.9.1',
    '5619661fa13e02a877d7f54cb95274ed1ff74857b61ad1b7b459c809fd560f7f': 'v0.42.0',
    '7b2d26322c65966d755b7afe2e0254394bf4f23c4631be6f1369373ea0b69e4d': '5.24.1',
}


def managed(name, root):
    if root.is_symlink() or (root/'.git').exists():
        return None
    mark = root/RECEIPT
    if os.path.lexists(mark):
        if mark.is_symlink() or not mark.is_file():
            raise ValueError('安装记录冲突：'+str(mark))
        tag, expected = mark.read_text().strip().split()
        version(tag)
        return tag, expected
    try:
        checksum = fingerprint(root, CODE[name])
    except ValueError:
        return None
    return (LEGACY[checksum], checksum) if checksum in LEGACY else None


def publish(source, root, name, tag):
    parts = CODE[name]
    digest = fingerprint(source, parts)
    (source/RECEIPT).write_text(tag+' '+digest+'\n')
    if not root.exists():
        source.rename(root)
        return
    # 备份与目标在同一文件系统，失败时按相反顺序还原，包括旧回执。
    backup = Path(tempfile.mkdtemp(prefix='.previous-', dir=str(root)))
    moved = []
    try:
        for part in (*parts, RECEIPT):
            old = root/part
            if os.path.lexists(old):
                (backup/part).parent.mkdir(exist_ok=True, parents=True)
                old.rename(backup/part)
            moved.append(part)
            (source/part).rename(old)
        if digest != fingerprint(root, parts):
            raise ValueError('更新后校验失败：'+str(root))
    except BaseException:
        for part in reversed(moved):
            if os.path.lexists(root/part):
                (root/part).rename(source/part)
            if os.path.lexists(backup/part):
                (backup/part).rename(root/part)
        shutil.rmtree(backup)
        raise
    shutil.rmtree(backup)


def sdkman(tmp, tag, arch):
    number = tag.lstrip('v')
    bundle = asset('sdkman', tag, 'sdkman-cli-'+number+'.zip', tmp)
    subprocess.run(['unzip', '-q', str(bundle)], cwd=str(tmp), check=True)
    root = tmp/('sdkman-'+number)
    for sub in ('tmp', 'ext', 'etc', 'var', 'candidates'):
        (root/sub).mkdir(exist_ok=True)
    if not arch or not (root/'src/sdkman-version.sh').is_file():
        raise ValueError('该版本未提供兼容的 SDKMAN! Shell 实现')
    (root/'var/version').write_text(number+'\n')
    (root/'var/platform').write_text(('linuxarm64' if arch == 'arm64' else 'linuxx64')+'\n')
    candidates = curl('https://api.sdkman.io/2/candidates/all', '--progress-bar').strip()
    if not re.fullmatch(rb'[\w.-]+(?:,[\w.-]+)+', candidates):
        raise ValueError('SDKMAN! 工具列表无效')
    (root/'var/candidates').write_bytes(candidates+b'\n')
    # 旧 glibc 不能加载当前原生组件。升级由显式安装负责，避免登录时重复更新。
    (root/'etc/config').write_text('sdkman_native_enable=false\nsdkman_selfupdate_feature=false\n'
        'sdkman_healthcheck_enable=false\nsdkman_checksum_enable=true\nsdkman_auto_env=false\n'
        'sdkman_auto_complete=true\nsdkman_insecure_ssl=false\n')
    return root


def manager(name, tag, root, arch):
    if not root.is_absolute():
        raise ValueError('管理器目录必须使用绝对路径：'+str(root))
    if os.path.lexists(root):
        if not (root/ENTRY[name]).is_file():
            raise ValueError('保留不完整的安装，请检查 '+str(root))
        current = managed(name, root)
        if not current:
            print('沿用外部安装：'+str(root))
            return
        old, expected = current
        if not tag or version(old) >= version(tag):
            return
        if fingerprint(root, CODE[name]) != expected:
            raise ValueError('保留本机修改，未更新：'+str(root))
    elif name == 'pyenv' and shutil.which('pyenv'):
        print('沿用外部 pyenv：'+shutil.which('pyenv'))
        return
    if not tag:
        raise ValueError('无法查询 '+name+' 稳定版')
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(root.parent)) as d:
        tmp = Path(d)
        if name == 'sdkman':
            source = sdkman(tmp, tag, arch)
        else:
            # 上游未发布源码包摘要，Git 按明确的稳定标签取回并校验对象，不执行网络安装脚本。
            source = tmp/name
            subprocess.run(['git', '-c', 'fetch.fsckObjects=true', '-c', 'advice.detachedHead=false',
                            'clone', '--depth=1', '--single-branch', '--progress', '--branch', tag,
                            'https://github.com/'+REPOS[name]+'.git', str(source)], check=True)
            shutil.rmtree(source/'.git')
        entry = str(source/ENTRY[name])
        args = [entry, '--version'] if name == 'pyenv' else ['bash', '-n', entry]
        subprocess.run(args, env=dict(os.environ, PYENV_ROOT=str(source)), check=True)
        publish(source, root, name, tag)


def main():
    os.umask(0o077)
    if BIN.is_symlink():
        raise ValueError('保留外部链接：'+str(BIN))
    BIN.mkdir(parents=True, exist_ok=True)
    ROOT.mkdir(parents=True, exist_ok=True)
    arch = {'aarch64': 'arm64', 'x86_64': 'x86_64'}.get(os.uname().machine)
    print('检查 Neovim、pyenv、nvm 和 SDKMAN! 上游稳定版', flush=True)
    with ThreadPoolExecutor(max_workers=len(REPOS)) as pool:
        tags = dict(zip(REPOS, pool.map(latest, REPOS)))
    for name, tag in tags.items():
        if not tag:
            print('无法查询 '+name+'，仅复用已有安装。', file=sys.stderr)
        else:
            print(name+' 上游稳定版 '+tag, flush=True)
    editor(tags['nvim'], arch)
    for name, variable in (('pyenv', 'PYENV_ROOT'), ('nvm', 'NVM_DIR'), ('sdkman', 'SDKMAN_DIR')):
        manager(name, tags[name], Path(os.environ[variable]), arch)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit('工具安装失败：'+str(error))
