#!/usr/bin/env python3
"""按 Multica 项目绑定在 Git 检出中准备完整的 Feitato Mode。"""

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
UUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')
KIT_PINS = {'kit_commit', 'mode_tree'}

sys.path[:0] = [str(KIT / 'scripts/workbench'), str(KIT / 'scripts/harness')]
from agent_config import commit_sha, git, installation_lock, project_identity, read_regular
from feitato import project_destination, unignored_install_paths


def checked_git(project, *args):
    result = git(project, '--no-replace-objects', *args)
    if result.returncode:
        raise ValueError(f"Git 核对失败（{args[0]}）：{result.stderr.strip()}")
    return result.stdout


def parse_binding(description):
    lines = [line for line in (description or '').splitlines() if line.startswith(BINDING)]
    if not lines:
        return None
    if len(lines) != 1:
        raise ValueError('Multica 项目有多个 Feitato Mode 启动绑定')
    binding = json.loads(lines[0].removeprefix(BINDING))
    if (not isinstance(binding, dict) or binding.keys() - {'in_place'} != KIT_PINS
            or any(not isinstance(binding[key], str) or not PIN.fullmatch(binding[key])
                   for key in KIT_PINS)):
        raise ValueError('Feitato Mode 项目绑定须固定 Kit commit 和 Mode tree，来源仅接受 Kit 官方远端')
    if 'in_place' in binding:
        local = binding['in_place']
        if (not isinstance(local, dict) or local.keys() != {'resource_id', 'origin', 'head'}
                or not all(isinstance(value, str) for value in local.values())
                or not UUID.fullmatch(local['resource_id']) or not PIN.fullmatch(local['head'])
                or not re.fullmatch(r'\S+', local['origin'])):
            raise ValueError('in_place 绑定须固定资源 UUID、Git origin 和完整 Git HEAD')
    return binding


def read_binding(launch, same_root):
    path = launch / '.multica/project/resources.json'
    if same_root and (path.parent.is_symlink() or path.parent.parent.is_symlink()):
        raise ValueError('in_place 的 Multica 项目注入目录须为实际目录')
    raw = read_regular(path)
    if raw is None:
        raise ValueError(f'缺少 Multica 项目注入：{path}')
    context = json.loads(raw)
    return context, parse_binding(context.get('project_description'))


def multica(cli, *args):
    try:
        result = subprocess.run([cli, *args, '--output', 'json'], check=True,
                                capture_output=True, text=True, timeout=15)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise ValueError(f'无法通过本轮 Multica CLI 核对 in_place 绑定（{" ".join(args[:2])}）') from error


def check_run_project(checkout, project_id, daemon_id):
    cli = os.environ.get('MULTICA_CLI_PATH', '')
    workspace = os.environ.get('MULTICA_WORKSPACE_ID', '')
    agent = os.environ.get('MULTICA_AGENT_ID', '')
    task = os.environ.get('MULTICA_TASK_ID', '')
    if (not Path(cli).is_absolute() or not UUID.fullmatch(workspace) or not UUID.fullmatch(agent)
            or not os.environ.get('MULTICA_DAEMON_PORT')
            or not (task or os.environ.get('MULTICA_TASK_ENV_FILE'))):
        raise ValueError('in_place 需要本轮 Multica 注入的 CLI、任务身份和 daemon 端口')
    daemon = multica(cli, 'daemon', 'status')
    if daemon.get('status') != 'running' or daemon.get('daemon_id') != daemon_id:
        raise ValueError('in_place 资源与本轮 Multica daemon 失配')
    workspaces = [row for row in daemon['workspaces'] if row.get('id') == workspace]
    if len(workspaces) != 1:
        raise ValueError('in_place 的任务工作区与本轮 Multica daemon 失配')
    runtimes = workspaces[0].get('runtimes')
    if not isinstance(runtimes, list) or not runtimes or not all(
            isinstance(value, str) and UUID.fullmatch(value) for value in runtimes):
        raise ValueError('缺少本轮 Multica daemon 的工作区 runtime 登记')
    # 池化运行时的任务令牌由 CLI 加载，用当前 daemon 的运行记录核对本轮身份。
    runs = [row for row in multica(cli, 'agent', 'tasks', agent)
            if row.get('status') == 'running' and row.get('agent_id') == agent
            and row.get('workspace_id') == workspace and row.get('runtime_id') in runtimes
            and row.get('work_dir') == str(checkout) and (not task or row.get('id') == task)]
    if (len(runs) != 1 or not UUID.fullmatch(runs[0].get('id') or '')
            or not UUID.fullmatch(runs[0].get('issue_id') or '')):
        raise ValueError('找不到与本轮 agent、daemon 和 Git 根匹配的唯一 Multica 工单 Run')
    issue_id = runs[0]['issue_id']
    issue = multica(cli, 'issue', 'get', issue_id)
    if (issue.get('id'), issue.get('workspace_id'), issue.get('project_id')) != (
            issue_id, workspace, project_id):
        raise ValueError('本轮 Multica 工单与 in_place 项目身份失配')
    return cli, workspace


def local_daemon(resources, resource_id, checkout):
    if (not isinstance(resources, list) or len(resources) != 1
            or resources[0].get('id') != resource_id
            or resources[0].get('resource_type') != 'local_directory'):
        raise ValueError('in_place 项目须有且仅有绑定的 local_directory 资源')
    ref = resources[0]['resource_ref']
    if ref.get('execution_mode') != 'in_place' or ref.get('local_path') != str(checkout):
        raise ValueError('local_directory 资源须明确为 in_place 且使用实际 Git 根路径')
    daemon_id = ref.get('daemon_id', '')
    if not UUID.fullmatch(daemon_id):
        raise ValueError('in_place 资源缺少有效的 daemon UUID')
    return daemon_id


def check_in_place(launch, checkout, context, binding):
    if (launch != checkout or checkout != checkout.resolve(strict=True)
            or checkout != Path.cwd() or (checkout / '.git').is_symlink()):
        raise ValueError('in_place 须从实际 Git 根同根启动，路径须为 canonical 且无符号链接')
    project_id = context.get('project_id') or ''
    if not UUID.fullmatch(project_id):
        raise ValueError('in_place 缺少注入的 Multica 项目 UUID')
    local = binding['in_place']
    resource_id = local['resource_id']
    daemon_id = local_daemon(context['resources'], resource_id, checkout)
    cli, workspace = check_run_project(checkout, project_id, daemon_id)
    project = multica(cli, 'project', 'get', project_id)
    if (project.get('id') != project_id or project.get('workspace_id') != workspace
            or parse_binding(project.get('description')) != binding):
        raise ValueError('in_place 注入的项目身份或启动绑定与 Multica 当前项目配置失配')
    resources = multica(cli, 'project', 'resource', 'list', project_id)
    if (local_daemon(resources, resource_id, checkout) != daemon_id
            or resources[0].get('project_id') != project_id):
        raise ValueError('in_place 注入的 daemon 或项目资源归属与 Multica 当前登记失配')
    git_env = set(checked_git(checkout, 'rev-parse', '--local-env-vars').splitlines())
    # 保留 Workbench Gate 禁止对象替换的保护设置。
    if os.environ.get('GIT_NO_REPLACE_OBJECTS') == '1':
        git_env.discard('GIT_NO_REPLACE_OBJECTS')
    if git_env.intersection(os.environ):
        raise ValueError('in_place 启动环境含 Git 仓库或索引重定向配置')
    root, _ = project_identity(checkout)
    if root != checkout:
        raise ValueError('in_place 目标须为实际 Git checkout 根')
    origin = checked_git(checkout, 'config', '--local', '--get-all', 'remote.origin.url')
    if origin.rstrip('\n') != local['origin']:
        raise ValueError('in_place 项目 Git origin 与固定来源失配')
    head = commit_sha(checkout, 'HEAD')
    if head != local['head']:
        raise ValueError(f'in_place 项目 Git HEAD 失配：期望 {local["head"]}，实际 {head}')
    return {'resource_id': resource_id, 'daemon_id': daemon_id}, head


def check_managed_checkout(launch, checkout, context):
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
    return {'resource_id': resource['id']}, head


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
    canonical_launch = launch.resolve(strict=True)
    same_root = canonical_launch == checkout.resolve()
    context, binding = read_binding(canonical_launch, same_root)
    if binding is None:
        return {'status': 'disabled'}
    if 'in_place' in binding:
        owner, head = check_in_place(launch, checkout, context, binding)
    elif same_root:
        raise ValueError('同根启动需要明确的 Multica in_place 项目绑定')
    if checked_git(KIT, 'config', '--local', '--get', 'remote.origin.url').strip() != KIT_URL:
        raise ValueError('未授权的 Feitato Mode 来源，须使用固定的 Kit 官方 Git 远端')
    if commit_sha(KIT, 'HEAD') != binding['kit_commit']:
        raise ValueError('Kit commit 与 Multica 项目绑定失配')
    tree = checked_git(KIT, 'rev-parse', '--verify', f'HEAD:{MODE}').strip()
    if tree != binding['mode_tree']:
        raise ValueError(f'Feitato Mode Git tree 失配：期望 {binding["mode_tree"]}，实际 {tree}')
    if 'in_place' not in binding:
        owner, head = check_managed_checkout(canonical_launch, checkout, context)
    manifest = mode_files(tree)
    identity = {'project_id': context['project_id'], **owner, **{key: binding[key] for key in KIT_PINS}}
    receipt = (json.dumps(identity, sort_keys=True) + '\n').encode()
    destination = project_destination(checkout)
    status = publish(checkout, destination, manifest, receipt)
    return {**identity, 'status': status, 'head': head, 'files': len(manifest),
            'skill': str(destination / 'feitato-mode/SKILL.md')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('launch', type=Path, help='Multica 注入项目上下文的启动目录')
    parser.add_argument('checkout', type=Path, help='本轮 Multica 原生检出或 in_place 的 Git 根')
    args = parser.parse_args()
    try:
        result = prepare(args.launch.absolute(), args.checkout.absolute())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError,
            subprocess.CalledProcessError) as error:
        parser.exit(1, f'Feitato Mode 启动阻断：{error}\n')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
