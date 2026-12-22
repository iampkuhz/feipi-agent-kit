"""隔离运行百度官方动态安装器，只发布 bdpan 可执行文件。"""

import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile

# 与 https://github.com/baidu-netdisk/bdpan-storage/blob/main/skills/baidu-drive/scripts/install.sh
# 的 get_checksum 同步。这里固定的是引导程序，默认 CLI 版本由百度发布源选择。
INSTALLER = 'https://issuecdn.baidupcs.com/issue/netdisk/ai-bdpan/installer/3.8.4'
CHECKSUMS = {
    'darwin-amd64': 'cc6b10d4afea9baad77c68dadea6b9e4ecd7f8815cf364ebe6be0e51648e4623',
    'darwin-arm64': 'a0c395a83f9abc8f1423c30b21dfae73819376f7b1822d3bd4d3de62392c4c0c',
    'linux-amd64': '02050e9a5ed5c5ddc314bf920c103238a669366a130e3bd43a125d83fdd00548',
    'linux-arm64': 'abb39a1f7dc0bf44883bbb30b057e6e65c5db64ffdce7c2ae92dea60a136362a',
}


def platform_key():
    machine = platform.machine().lower()
    arch = {'x86_64': 'amd64', 'aarch64': 'arm64'}.get(machine, machine)
    key = f'{platform.system().lower()}-{arch}'
    if key not in CHECKSUMS:
        raise ValueError(f'bdpan 暂不支持 {key}，支持 macOS、Linux 的 arm64 和 amd64')
    return key


def check_version(version):
    if not isinstance(version, str) or not re.fullmatch(r'(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}', version):
        raise ValueError('bdpan 需要 latest 或完整稳定版本号，如 3.9.0')
    if tuple(map(int, version.split('.'))) < (3, 9, 0):
        raise ValueError('百度网盘新版授权需要 bdpan 3.9.0 或更新版本')
    return version


def isolated_env(home):
    return dict(HOME=str(home), TMPDIR=str(home), PATH=os.defpath, XDG_CONFIG_HOME=str(home / '.config'),
                XDG_CACHE_HOME=str(home / '.cache'), XDG_DATA_HOME=str(home / '.local/share'))


def version_of(command):
    # version 也会创建凭据锁，doctor 和试装自检都用临时目录。--version 还会夹带升级提示。
    with tempfile.TemporaryDirectory() as work:
        output = subprocess.check_output([command, 'version', '--json', '--no-check-update'],
                                         env=isolated_env(Path(work)), cwd=work,
                                         stdin=subprocess.DEVNULL, text=True, timeout=30)
    data = json.loads(output)
    return check_version(data.get('version') if isinstance(data, dict) else None)


def stage(target, spec):
    key = platform_key()
    curl = shutil.which('curl')
    if not curl:
        raise ValueError('bdpan 下载需要 curl，请通过系统包管理器安装 curl')
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        home = Path(work)
        installer = home / 'bdpan-installer'
        url = f'{INSTALLER}/bdpan-installer-{key}'
        print(f'下载并校验百度官方安装器 {key}', flush=True)
        subprocess.run([curl, '--disable', '--fail', '--location', '--proto', '=https',
                        '--proto-redir', '=https', '--progress-bar', '--output', installer, url],
                       check=True, timeout=120)
        with installer.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != CHECKSUMS[key]:
                raise ValueError('bdpan 安装器 SHA-256 校验失败，已停止安装')
        installer.chmod(0o700)

        # 官方安装器还会写 shell 配置、版本目录和缓存，均留在临时 HOME。
        folder = home / '.local/bin'
        folder.mkdir(parents=True)
        env = isolated_env(home)
        env.update({k: v for k, v in os.environ.items() if k.lower() in (
            'http_proxy', 'https_proxy', 'no_proxy', 'ssl_cert_file', 'ssl_cert_dir')})
        args = [installer, '-dir', folder, '-yes']
        if spec != 'latest':
            args.extend(['-version', spec])
        print(f'通过百度官方安装器下载 bdpan {spec}', flush=True)
        subprocess.run(args, cwd=home, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       timeout=600, check=True)
        binary = folder / 'bdpan'
        if not binary.is_file() or binary.is_symlink() or not binary.resolve().is_relative_to(home):
            raise ValueError('百度安装器未在临时目录生成独立的 bdpan 程序')
        shutil.copyfile(binary, target)
        target.chmod(0o700)
