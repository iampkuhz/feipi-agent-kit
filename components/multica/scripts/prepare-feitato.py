#!/usr/bin/env python3
"""按 Multica 项目绑定在 Managed Git 检出中准备完整的 Feitato Mode。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

KIT = Path(__file__).resolve().parents[3]
KIT_URL = 'https://github.com/iampkuhz/feipi-agent-kit.git'
MODE = 'skills/feitato/feitato-mode'
LOCK = '.multica-feitato.lock'
RECEIPT = '.multica-feitato.json'
PIN = re.compile(r'[0-9a-f]{40}')
BINDING = 'feitato-mode-bootstrap:'

sys.path[:0] = [str(KIT / 'scripts/workbench'), str(KIT / 'scripts/harness')]
from agent_config import commit_sha, git, installation_lock, project_identity, read_regular
from feitato import project_destination, unignored_install_paths


def checked_git(project, *args):
    result = git(project, '--no-replace-objects', *args)
    if result.returncode:
        raise ValueError(f"Git 核对失败（{args[0]}）：{result.stderr.strip()}")
    return result.stdout


def read_binding(launch):
    path = launch / '.multica/project/resources.json'
    raw = read_regular(path)
    if raw is None:
        raise ValueError(f'缺少 Multica 项目注入：{path}')
    context = json.loads(raw)
    lines = [line for line in (context.get('project_description') or '').splitlines()
             if line.startswith(BINDING)]
    if not lines:
        return context, None
    if len(lines) != 1:
        raise ValueError('Multica 项目有多个 Feitato Mode 启动绑定')
    binding = json.loads(lines[0].removeprefix(BINDING))
    if (not isinstance(binding, dict) or binding.keys() != {'kit_commit', 'mode_tree'}
            or any(not isinstance(value, str) or not PIN.fullmatch(value)
                   for value in binding.values())):
        raise ValueError('Feitato Mode 项目绑定须固定 Kit commit 和 Mode tree，来源仅接受 Kit 官方远端')
    return context, binding


def check_checkout(launch, checkout, context):
    root, origin = project_identity(checkout)
    if root != checkout or checkout.parent != launch:
        raise ValueError('目标须为本轮 Multica 启动目录下的原生 Git checkout 根')
    resources = []
    for resource in context['resources']:
        if resource['resource_type'] == 'github_repo':
            ref = resource['resource_ref']
            url = re.fullmatch(r'https://github\.com/([\w.-]+/[\w.-]+)', ref['url'])
            if url and origin == ('github.com/' + url[1].removesuffix('.git')).lower():
                resources.append(resource)
    if len(resources) != 1 or not context.get('project_id') or not resources[0].get('id'):
        raise ValueError('目标 Git origin 须匹配唯一的 Multica 项目 GitHub 资源')
    resource = resources[0]
    head = commit_sha(checkout, 'HEAD')
    ref = resource['resource_ref'].get('ref', '')
    if ref and PIN.fullmatch(ref) and head != ref:
        raise ValueError(f'项目 Git HEAD 失配：期望 {ref}，实际 {head}')
    return resource['id'], head


def mode_files(tree):
    entries = checked_git(KIT, 'ls-tree', '-r', '-z', tree)
    files = {}
    for entry in entries.rstrip('\0').split('\0'):
        metadata, name = entry.split('\t', 1)
        mode, kind, blob = metadata.split()
        path = Path(name)
        if (kind != 'blob' or mode not in ('100644', '100755') or path.is_absolute()
                or '..' in path.parts or '.git' in path.parts or path == Path(RECEIPT)):
            raise ValueError(f'Feitato Mode Git tree 包含不支持的条目：{name}')
        files[path] = (blob, int(mode[-3:], 8))
    if Path('SKILL.md') not in files or not any(path.parts[0] == 'playbooks' for path in files):
        raise ValueError('Feitato Mode Git tree 缺少 SKILL.md 或 Playbook')
    return files


def matches(target, manifest):
    if not target.is_dir() or target.is_symlink():
        return False
    directories = {parent for path in manifest for parent in path.parents}
    seen = set()
    for path in target.rglob('*'):
        if path.is_symlink():
            return False
        relative = path.relative_to(target)
        if path.is_dir() and relative in directories:
            continue
        if relative == Path(RECEIPT):
            continue
        if relative not in manifest or not path.is_file():
            return False
        blob, mode = manifest[relative]
        content = path.read_bytes()
        header = f'blob {len(content)}\0'.encode()
        if hashlib.sha1(header + content).hexdigest() != blob or path.stat().st_mode & 0o777 != mode:
            return False
        seen.add(relative)
    return seen == manifest.keys()


def ignored_paths(checkout, target, manifest):
    files = [target, target.parent / LOCK, target / RECEIPT, *(target / path for path in manifest)]
    relative = [os.fsencode(path.relative_to(checkout)) for path in files]
    if (checked_git(checkout, 'ls-files', '--', *relative[:2])
            or checked_git(checkout, 'ls-tree', 'HEAD', '--', *relative[:2])):
        raise ValueError(f'Feitato Mode 安装位置与 Git 跟踪文件冲突：{target}')
    relative[0] += b'/'
    missing = unignored_install_paths(checkout, relative)
    if missing:
        raise ValueError(f'Feitato Mode 安装位置须已被 Git 忽略：{os.fsdecode(missing[0])}')


def publish(checkout, destination, manifest, receipt):
    target = destination / 'feitato-mode'
    ignored_paths(checkout, target, manifest)
    with installation_lock(destination, LOCK):
        if os.path.lexists(target):
            if target.is_symlink() or not target.is_dir() or read_regular(target / RECEIPT) != receipt:
                raise ValueError(f'Feitato Mode 同名入口归属或版本冲突：{target}')
            if not matches(target, manifest):
                raise ValueError(f'Feitato Mode 已安装内容与固定版本失配：{target}')
            return 'unchanged'
        with TemporaryDirectory(prefix='.multica-feitato-', dir=destination) as name:
            stage = Path(name)
            relative = os.fsencode(stage.relative_to(checkout)) + b'/'
            if unignored_install_paths(checkout, [relative]):
                raise ValueError(f'Feitato Mode 暂存目录须已被 Git 忽略：{destination}')
            for path, (blob, mode) in manifest.items():
                output = stage / path
                output.parent.mkdir(parents=True, exist_ok=True)
                content = subprocess.check_output(['git', '-C', KIT, '--no-replace-objects',
                                                   'cat-file', 'blob', blob])
                output.write_bytes(content)
                output.chmod(mode)
            (stage / RECEIPT).write_bytes(receipt)
            if not matches(stage, manifest):
                raise ValueError('Feitato Mode 暂存包与固定 Git tree 失配')
            if os.path.lexists(target):
                raise ValueError(f'Feitato Mode 安装期间出现同名入口冲突：{target}')
            stage.rename(target)
    return 'installed'


def prepare(launch, checkout):
    context, binding = read_binding(launch)
    if binding is None:
        return {'status': 'disabled'}
    if checked_git(KIT, 'config', '--local', '--get', 'remote.origin.url').strip() != KIT_URL:
        raise ValueError('未授权的 Feitato Mode 来源，须使用固定的 Kit 官方 Git 远端')
    if commit_sha(KIT, 'HEAD') != binding['kit_commit']:
        raise ValueError('Kit commit 与 Multica 项目绑定失配')
    tree = checked_git(KIT, 'rev-parse', '--verify', f'HEAD:{MODE}').strip()
    if tree != binding['mode_tree']:
        raise ValueError(f'Feitato Mode Git tree 失配：期望 {binding["mode_tree"]}，实际 {tree}')
    resource, head = check_checkout(launch, checkout, context)
    manifest = mode_files(tree)
    identity = {'project_id': context['project_id'], 'resource_id': resource, **binding}
    receipt = (json.dumps(identity, sort_keys=True) + '\n').encode()
    destination = project_destination(checkout)
    status = publish(checkout, destination, manifest, receipt)
    return {**identity, 'status': status, 'head': head, 'files': len(manifest),
            'skill': str(destination / 'feitato-mode/SKILL.md')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('launch', type=Path, help='Multica 注入项目上下文的启动目录')
    parser.add_argument('checkout', type=Path, help='由本轮 Multica 检出的 Git 根')
    args = parser.parse_args()
    try:
        result = prepare(args.launch.resolve(strict=True), args.checkout.absolute())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Feitato Mode 启动阻断：{error}\n')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
