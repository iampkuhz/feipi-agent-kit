"""Workbench 复制到项目私有目录。仅对通过核对的当前工单子进程设置环境。"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


BINDING = None  # 本机安装时写入无凭据的项目标识和来源摘要


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def output(*argv):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=30)
    require(result.returncode == 0, f'{argv[0]} 查询失败，核对本轮任务身份和工作目录')
    return result.stdout.strip()


def origin_hash(repo):
    origin = output('git', '-C', str(repo), 'remote', 'get-url', 'origin')
    require(origin.rstrip('/').removesuffix('.git').endswith('/' + repo.parent.name),
            'origin 与项目目录标识不符')
    return hashlib.sha256(origin.encode()).hexdigest()


def environment(repo, origin):
    root = repo.parent
    require(not any(os.environ.get(k) for k in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR', 'GIT_INDEX_FILE')),
            '请清除其他 Git 副本的环境覆盖')
    require(repo.name == 'repo' and repo.is_absolute() and repo.resolve(strict=True) == repo
            and root.parent == Path.home() / '.local/share/multica/projects'
            and re.fullmatch('[a-zA-Z0-9_-]+', root.name), '项目副本位置不符')
    require(root.stat().st_uid == os.getuid() and not root.stat().st_mode & 0o022,
            '项目目录属主或权限异常')
    for name in ('.git', 'AGENTS.md'):
        p = repo / name
        require(not p.is_symlink() and (p.is_dir() if name == '.git' else p.is_file()), f'无效的 {name}')
    require(output('git', '-C', str(repo), 'rev-parse', '--show-toplevel') == str(repo)
            and output('git', '-C', str(repo), 'branch', '--show-current') == 'main'
            and origin_hash(repo) == origin, 'Git 副本、main 分支或来源有变化')
    for path in ('cache', 'tmp', 'data'):
        folder = root / path
        require(folder.is_dir() and not folder.is_symlink() and folder.stat().st_uid == os.getuid()
                and not folder.stat().st_mode & 0o077, f'{path} 目录缺失或权限异常')
    cache = root / 'cache'
    paths = dict(FEIPI_PROJECT_REPO=repo, FEIPI_DATA_DIR=root / 'data', FEIPI_TMP_ROOT=root / 'tmp',
                 FEIPI_CACHE_DIR=cache, XDG_CACHE_HOME=cache, MPLCONFIGDIR=cache / 'matplotlib',
                 PIP_CACHE_DIR=cache / 'pip', PYTHONPYCACHEPREFIX=cache / 'pycache',
                 UV_CACHE_DIR=cache / 'uv', npm_config_cache=cache / 'npm')
    require(all(not p.is_symlink() and (not p.exists() or p.is_dir()) for p in paths.values()),
            '环境目录含链接或普通文件')
    return dict(FEIPI_PROJECT_KEY=root.name, **{k: str(v) for k, v in paths.items()})


def current_task():
    env = os.environ
    # 池化 Codex 的每轮任务标识随原生 CLI 的私有覆盖文件更新。
    if env.get('MULTICA_TASK_ENV_FILE'):
        path = Path(env['MULTICA_TASK_ENV_FILE'])
        require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
                and not path.stat().st_mode & 0o077, '任务上下文权限异常')
        data = json.loads(path.read_text())
        require(data.get('active') is True, '任务上下文已失效')
        env = data['env']
    require(env.get('MULTICA_TASK_ID') and env.get('MULTICA_TOKEN', '').startswith('mat_'),
            '缺少本轮任务身份，禁止回退到个人登录')
    return env['MULTICA_TASK_ID']


def query(*args):
    cli = os.environ.get('MULTICA_CLI_PATH', '')
    require(os.path.isabs(cli) and os.path.isfile(cli) and os.access(cli, os.X_OK),
            '缺少任务注入的 Multica CLI，禁止回退到 PATH')
    try:
        return json.loads(output(cli, *args, '--output', 'json'))
    except (ValueError, OSError, subprocess.SubprocessError):
        raise ValueError(f'Multica {args[0]} {args[1]} 查询失败，请核对任务身份和客户端') from None


def context(binding, issue, repo):
    task = current_task()
    agent = os.environ.get('MULTICA_AGENT_ID')
    ws, pid = binding['workspace'], binding['project']
    require(agent and ws == os.environ.get('MULTICA_WORKSPACE_ID')
            and binding['server'] == os.environ.get('MULTICA_SERVER_URL', '').rstrip('/'),
            '执行身份、服务或工作区不符')
    require(re.fullmatch(r'[a-zA-Z0-9_-]+', issue) and not issue.startswith('-'), '工单号无效')
    card = query('issue', 'get', issue)
    require(card['workspace_id'] == ws and card['project_id'] == pid
            and card['assignee_type'] == 'agent' and card['assignee_id'] == agent,
            '工单归属或指派不符')
    runs = query('issue', 'runs', card['id'], '--active')
    require(any(r['id'] == task and r['issue_id'] == card['id'] and r['workspace_id'] == ws
                and r['agent_id'] == agent and r['status'] == 'running' for r in runs),
            '当前执行不属于这张工单')
    project = query('project', 'get', pid)
    require(project['workspace_id'] == ws and project['id'] == pid and not project.get('archived_at')
            and project['visibility'] == 'private' and project['lead_type'] == 'agent'
            and project['lead_id'] == agent and (project.get('description') or '').strip(),
            '请核对项目负责人、可见性和项目说明')
    resources = query('project', 'resource', 'list', pid)
    require(len(resources) == 1 and resource_repo(resources[0], ws, pid, binding['daemon']) == repo,
            '执行目录与项目资源不符')
    return project, environment(repo, binding['origin']), task


def resource_repo(resource, workspace, pid, daemon):
    ref = resource['resource_ref']
    require(resource['workspace_id'] == workspace and resource['project_id'] == pid
            and resource['resource_type'] == 'local_directory' and ref['execution_mode'] == 'in_place'
            and daemon and ref['daemon_id'] == daemon, '请核对本机项目资源和执行方式')
    return Path(ref['local_path'])


def main():
    os.umask(0o077)
    require(BINDING and len(sys.argv) >= 2, '用法：python3 -I ../project-run 工单号 [命令 参数…]')
    repo = Path.cwd()
    script = Path(__file__).absolute()
    require(script.resolve() == repo.parent / 'project-run' and not script.is_symlink()
            and script.stat().st_uid == os.getuid() and not script.stat().st_mode & 0o077,
            '请在已配置的项目根目录执行')
    project, values, task = context(BINDING, sys.argv[1], repo)
    if len(sys.argv) == 2:
        print(project['title'], values['FEIPI_PROJECT_KEY'], 'main · 当前工单和目录已核对')
        print(project['description'])
        return
    clean = {k: v for k, v in os.environ.items() if not k.startswith('FEIPI_')}
    require(current_task() == task, '任务已切换')
    if clean.get('MULTICA_TASK_ENV_FILE'):
        for name in ('MULTICA_TOKEN', 'MULTICA_TASK_CONFIG_ROOT', 'MULTICA_TASK_SLOT',
                     'MULTICA_AUTOPILOT_RUN_ID', 'MULTICA_AUTOPILOT_ID'):
            clean.pop(name, None)
    clean['MULTICA_TASK_ID'] = task
    os.execvpe(sys.argv[2], sys.argv[2:], {**clean, **values})


if __name__ == '__main__':
    try:
        main()
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        message = str(error) if type(error) is ValueError else '请核查本机目录、CLI 和本轮任务'
        sys.exit('项目环境校验失败，未执行命令。' + message)
