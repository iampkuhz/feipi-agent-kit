"""从已发布的受信副本核对任务。候选代码只在隔离进程中执行。"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import isolated

REPO = 'iampkuhz/feipi-agent-kit'
OWNER = 'iampkuhz'
USER_ID = 4539861
REPO_ID = 1155548285
WORKFLOW = '.github/workflows/kit.yml'


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def identity(env, event):
    repo = event['repository']
    require(repo['id'] == REPO_ID and repo['full_name'] == REPO and
            repo['owner']['id'] == USER_ID and env['GITHUB_REPOSITORY'] == REPO, '非受管仓库')
    require(event['sender']['id'] == USER_ID and env['GITHUB_ACTOR'] == OWNER and
            env['GITHUB_ACTOR_ID'] == str(USER_ID) and env['GITHUB_TRIGGERING_ACTOR'] == OWNER,
            '初次发起和重跑都只允许仓库所有者')
    sha = env['GITHUB_SHA']
    require(re.fullmatch('[0-9a-f]{40}', sha), '无效提交')
    if env['GITHUB_EVENT_NAME'] == 'pull_request':
        pr = event['pull_request']
        require(pr['user']['id'] == USER_ID and pr['head']['repo']['id'] == REPO_ID and
                pr['base']['repo']['id'] == REPO_ID and pr['base']['ref'] == 'main' and
                event['action'] in ('opened', 'reopened', 'synchronize'), '拒绝外部 PR 或其他事件')
        ref = f"refs/pull/{int(event['number'])}/merge"
        parents = [pr['base']['sha'], pr['head']['sha']]
    else:
        require(env['GITHUB_EVENT_NAME'] == 'workflow_dispatch', '仅接受个人 PR 或手动回归')
        ref, parents = 'refs/heads/main', []
    require(env['GITHUB_REF'] == ref and env['GITHUB_WORKFLOW_REF'] == f'{REPO}/{WORKFLOW}@{ref}'
            and env['GITHUB_WORKFLOW_SHA'] == sha, '工作流来源与候选不一致')
    return ref, sha, parents


def github_proxy():
    # 只信任 macOS 已启用的回环代理，不从任务环境读取代理地址或凭据。
    if sys.platform != 'darwin':
        return None
    settings = subprocess.check_output(['/usr/sbin/scutil', '--proxy'], text=True, timeout=5)
    fields = dict(re.findall(r'^[ \t]*(HTTPS(?:Enable|Proxy|Port)) : (\S+)[ \t]*$', settings, re.M))
    port = fields.get('HTTPSPort', '')
    if (fields.get('HTTPSEnable') == '1' and fields.get('HTTPSProxy') in ('127.0.0.1', 'localhost')
            and port.isdecimal() and 0 < int(port) <= 65535):
        return 'http://127.0.0.1:'+port
    return None


def git(*args, output=subprocess.PIPE, proxy=None):
    env = dict(PATH=isolated.PATH, HOME=os.environ['HOME'], GIT_CONFIG_NOSYSTEM='1',
               GIT_CONFIG_GLOBAL='/dev/null', GIT_TERMINAL_PROMPT='0',
               GIT_ALLOW_PROTOCOL='https', GIT_NO_REPLACE_OBJECTS='1')
    if proxy:
        env['HTTPS_PROXY'] = proxy
    return subprocess.run(['git', '--git-dir='+str(HERE.parent/'mirror.git'), *args],
                          env=env, stdout=output, check=True, timeout=100).stdout


def candidate():
    return git('for-each-ref', '--format=%(objectname)', 'refs/kit/candidate').decode().strip()


def authorize(env, event, fetch):
    ref, sha, parents = identity(env, event)
    # 传输失败可能留下空的 FETCH_HEAD。只在成功取回对象后原子更新受管引用。
    if fetch and candidate() != sha:
        proxy = github_proxy()
        for attempt in range(2):
            try:
                git('-c', 'http.version=HTTP/1.1', 'fetch', '--quiet', '--no-tags',
                    '--no-write-fetch-head', '--no-recurse-submodules',
                    f'https://github.com/{REPO}.git', f'+{ref}:refs/kit/candidate', proxy=proxy)
                break
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                if attempt:
                    raise
    require(candidate() == sha, '远端候选已变化')
    if parents:
        require(git('show', '-s', '--format=%P', sha).decode().split() == parents, '试合并父提交不一致')
    # 在任何工作流步骤之前校验实际工作流，PR 不能自行添加宿主命令或换掉执行入口。
    require(git('show', f'{sha}:{WORKFLOW}') == (HERE/'kit.yml').read_bytes(), '工作流未在本机核准')
    return sha, parents


def main():
    os.umask(0o077)
    command = sys.argv[1]
    sha, parents = authorize(os.environ, json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes()),
                             command == 'guard')
    if command == 'guard':
        print('已核对仓库、发起人、工作流和候选', sha)
        return
    # 范围表变化时先跑全量，避免本机旧映射缩窄检查范围。
    import kit_ci
    current = all(git('show', f'{sha}:scripts/harness/{name}') == (HERE/name).read_bytes()
                  for name in ('kit_ci.py', 'multica_tests.py'))
    if command == 'plan':
        paths = []
        if parents and current:
            diff = git('diff', '--name-only', '--no-renames', '-z', parents[0], sha)
            paths = os.fsdecode(diff).split('\0')[:-1]
        print('checks='+json.dumps(kit_ci.select(paths)))
        return
    require(command == 'check' and sys.argv[2] in kit_ci.CHECKS, '未知验证任务')
    with tempfile.TemporaryDirectory(prefix='kit-archive-') as directory:
        archive = Path(directory)/'kit.tar'
        with archive.open('wb') as out:
            git('archive', sha, output=out)
        isolated.check(archive, sys.argv[2])


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f'本机验收停止：{error}')
