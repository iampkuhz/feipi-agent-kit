"""用户级 CLI。独立试装并核验后，原子切换公共入口。"""

import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

import bdpan
from agent_config import installation_lock

PACKAGES = {'opencli': '@jackwener/opencli'}
OPTIONAL_GROUPS = {'life': ('bdpan',)}
SKILL_CLI = {'feipi-baidupan-retrieve-files': ('bdpan',)}
NUMBER = r'(?:0|[1-9][0-9]*)'
STABLE = re.compile(rf'{NUMBER}\.{NUMBER}\.{NUMBER}')


def select_version(versions, spec):
    if spec in ('latest', '*', 'x'):
        prefix = []
    elif STABLE.fullmatch(spec):
        prefix = spec.split('.')
    elif re.fullmatch(rf'{NUMBER}(?:\.{NUMBER})?\.[xX*]', spec):
        prefix = spec.split('.')[:-1]
    else:
        raise ValueError('请指定 latest、完整版本或通配范围，如 2.1.0、2.x、2.1.*')
    matches = [v for v in versions if STABLE.fullmatch(v) and v.split('.')[:len(prefix)] == prefix]
    if not matches:
        raise ValueError(f'没有匹配 {spec} 的稳定版')
    return max(matches, key=lambda v: tuple(map(int, v.split('.'))))


def version_of(command):
    if command.name == 'bdpan':
        return bdpan.version_of(command)
    result = subprocess.run([command, '--version'], text=True, capture_output=True, timeout=30, check=True)
    return result.stdout.strip().removeprefix('v')


def managed_target(link, directory):
    if link.is_symlink():
        target = link.resolve()
        if target.parent.parent == directory.resolve() and target.name == link.name:
            return target
    if link.exists() or link.is_symlink():
        raise ValueError(f'保留非工作台入口 {link}，请先解决同名冲突')
    return None


def manage_group(runtime, action, group):
    if group not in OPTIONAL_GROUPS:
        raise ValueError('请指定可选 CLI 组：' + ', '.join(OPTIONAL_GROUPS))
    for name in OPTIONAL_GROUPS[group]:
        manage(runtime, action, name)


def npm_version(directory, package, spec):
    node = shutil.which('node')
    if not node or not shutil.which('npm'):
        raise ValueError('请通过 nvm install --lts 安装 Node.js 和 npm')
    print(f'查询 {package} 稳定版 {spec}', flush=True)
    versions = subprocess.check_output(['npm', 'view', package, 'versions', '--json'],
                                       cwd=directory, text=True, timeout=120)
    return node, select_version(json.loads(versions), spec)


def stage_npm(target, node, package, version):
    print(f'下载并安装 {package}@{version}', flush=True)
    subprocess.run(['npm', 'install', '--prefix', str(target.parent), '--ignore-scripts',
                    '--no-audit', '--no-fund', '--engine-strict', '--progress', f'{package}@{version}'],
                   cwd=target.parent, check=True, timeout=600)
    binary = target.parent / 'node_modules/.bin' / target.name
    # 图形客户端及后台服务不一定加载 nvm。
    target.write_text(f'#!/bin/sh\nexec {shlex.quote(node)} {shlex.quote(str(binary))} "$@"\n')
    target.chmod(0o700)


def manage(runtime, action, name, spec='latest'):
    if name not in PACKAGES and name != 'bdpan':
        raise ValueError('请指定受管 CLI：' + ', '.join([*PACKAGES, 'bdpan']))
    directory = (runtime / 'cli' / name).resolve()
    link = Path.home() / '.local/bin' / name
    if action == 'doctor':
        target = managed_target(link, directory)
        if not target or not target.is_file():
            raise ValueError(f'请先执行 ./workbench install cli {name}')
        print(f'{link} → {target} 版本 {version_of(link)}')
        visible = shutil.which(name)
        if not visible or not link.samefile(visible):
            raise ValueError(f'PATH 当前命中 {visible or "空"}，请将 {link.parent} 放在前面')
        return

    with installation_lock(directory):
        old = managed_target(link, directory)
        if name == 'bdpan':
            version = spec if spec == 'latest' else bdpan.check_version(spec)
        else:
            node, version = npm_version(directory, PACKAGES[name], spec)
        installed = None
        if old and old.is_file():
            try:
                installed = version_of(link)
            except (OSError, ValueError, subprocess.SubprocessError):
                pass  # 旧入口损坏时重新装配。
        if installed == version:
            print(f'已安装 {name} {version} → {link}')
            return
        candidate = Path(tempfile.mkdtemp(prefix=version+'-', dir=directory))
        try:
            wrapper = candidate / name
            if name == 'bdpan':
                bdpan.stage(wrapper, version)
            else:
                stage_npm(wrapper, node, PACKAGES[name], version)
            actual = version_of(wrapper)
            if version != 'latest' and actual != version:
                raise ValueError('候选版本与请求不一致，保留原入口')
            if installed == actual:
                print(f'已安装 {name} {actual} → {link}')
                return
            link.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=link.parent) as scratch:
                staged = Path(scratch) / name
                staged.symlink_to(wrapper)
                if managed_target(link, directory) != old:
                    raise ValueError('安装期间入口已变更')
                os.replace(staged, link)
        finally:
            if link.resolve() != candidate / name:
                shutil.rmtree(candidate)
        print(f'已启用 {name} {actual} → {link}')


def skill_dependencies(runtime, skill, *, install=False):
    if skill not in SKILL_CLI:
        raise ValueError('尚未登记选装 Skill 的 CLI 依赖：' + skill)
    for name in SKILL_CLI[skill]:
        link = Path.home() / '.local/bin' / name
        if install and not link.exists() and not link.is_symlink():
            manage(runtime, 'install', name)
        manage(runtime, 'doctor', name)


if __name__ == '__main__':
    # 两个安装入口都经过 install_skills.sh，在写入首个客户端前检查一次。
    try:
        skill_dependencies(Path.home() / '.local/share/feipi-workbench', sys.argv[1], install=True)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f'选装 Skill 依赖不可用：{error}')
