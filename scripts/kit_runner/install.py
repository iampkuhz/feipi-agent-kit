"""在仓库所有者的 Apple Silicon Mac 上，从已审阅的提交部署 Kit 专用 Runner。"""
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile

SOURCE = Path(__file__).resolve().parent
sys.path.insert(0, str(SOURCE))
from job import REPO, USER_ID, WORKFLOW, require
from isolated import PATH

ROOT = Path.home()/'.local/share/feipi-workbench/kit-runner'
APP = ROOT/'app'
CONTROL = ROOT/'control'
LABEL = 'com.feipi.kit-runner'
NAME = 'feipi-kit-arm64'


def read(*args):
    return subprocess.check_output(args, text=True, timeout=90).strip()


def api(path, method='GET'):
    # API 输出只在安装进程内使用，注册票据不进入命令行、配置副本或日志。
    return json.loads(read('gh', 'api', '--method', method, 'repos/'+REPO+path))


def preflight():
    require(sys.platform == 'darwin' and platform.machine() == 'arm64', '需要 Apple Silicon Mac')
    require(json.loads(read('gh', 'api', 'user'))['id'] == USER_ID, '需要所有者账号')
    require(api('')['pull_request_creation_policy'] == 'collaborators_only' and
            [u['id'] for u in api('/collaborators')] == [USER_ID] and
            api('/actions/permissions/fork-pr-contributor-approval')['approval_policy'] == 'all_external_contributors',
            '请先限制 PR 来源，确认只有所有者有协作权限')
    require(not any(item['busy'] for item in api('/actions/runners')['runners'] if item['name'] == NAME),
            'Runner 正在执行任务，暂不替换')
    require(ROOT.resolve() == ROOT, 'Runner 根目录经过外部链接')
    ROOT.mkdir(parents=True, mode=0o700, exist_ok=True)
    require(ROOT.stat().st_uid == os.getuid() and not ROOT.stat().st_mode & 0o077, '需要当前用户独占 Runner 目录')
    for name in ('git', 'docker', 'podman', 'zsh', 'stow', 'shfmt', 'shellcheck', 'jq', 'nvim'):
        require(shutil.which(name, path=PATH), '缺少 '+name)


def download():
    if (APP/'bin/Runner.Listener').is_file():
        return
    release = next(x for x in api('/actions/runners/downloads') if x['os'] == 'osx' and x['architecture'] == 'arm64')
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        archive = Path(tmp)/'runner.tgz'
        subprocess.run(['curl', '-fL', '--proto', '=https', '--max-time', '300', '-o', archive,
                        release['download_url']], check=True)
        require(hashlib.sha256(archive.read_bytes()).hexdigest() == release['sha256_checksum'], '安装包校验失败')
        staged = Path(tmp)/'app'
        staged.mkdir()
        subprocess.run(['/usr/bin/tar', '-xf', archive, '-C', staged], check=True)
        staged.rename(APP)


def deploy():
    repo = SOURCE.parents[1]
    require(not read('git', '-C', repo, 'status', '--porcelain', '--', WORKFLOW, 'scripts/kit_runner',
                     'scripts/harness/kit_ci.py', 'scripts/harness/multica_tests.py'), '请先提交并审阅控制脚本')
    socket = read('podman', 'machine', 'inspect', 'podman-machine-default',
                  '--format', '{{.ConnectionInfo.PodmanSocket.Path}}')
    require(Path(socket).is_socket(), '需先启动 podman-machine-default')
    images = {'socket': socket}
    for target in ('ubuntu', 'alinux3'):
        tag = 'localhost/feipi-kit-ci:'+target
        subprocess.run(['podman', 'build', '--pull=missing', '--layers', '--target', target, '-t', tag, SOURCE],
                       check=True)
        image = read('podman', 'image', 'inspect', tag, '--format', '{{.Id}}')
        require(read('docker', '-H', 'unix://'+socket, 'image', 'inspect', tag, '--format', '{{.Id}}')
                == 'sha256:'+image, 'Docker API 和 Podman 的镜像不一致')
        images[target] = image
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        staged = Path(tmp)/'control'
        staged.mkdir()
        for file in (SOURCE/'isolated.py', SOURCE/'job.py', SOURCE/'mac.sb', repo/WORKFLOW,
                     repo/'scripts/harness/kit_ci.py', repo/'scripts/harness/multica_tests.py'):
            shutil.copy2(file, staged/file.name)
        (staged/'images.json').write_text(json.dumps(images))
        (staged/'guard.sh').write_text('#!/bin/bash\nexec /opt/homebrew/bin/python3 -IB "$KIT_CONTROLLER/job.py" guard\n')
        (staged/'guard.sh').chmod(0o700)
        if CONTROL.exists():
            CONTROL.rename(Path(tmp)/'previous')
        staged.rename(CONTROL)
    if not (ROOT/'mirror.git').exists():
        subprocess.run(['git', 'init', '--bare', '--quiet', '--template=', ROOT/'mirror.git'], check=True)
    # 首次运行复用本机已有的公开 Git 对象。FETCH_HEAD 只由任务钩子从 GitHub 写入。
    subprocess.run(['git', '--git-dir='+str(ROOT/'mirror.git'), 'fetch', '--quiet', '--no-tags',
                    '--no-write-fetch-head', '--depth=2', repo.as_uri(), '+HEAD:refs/heads/installed',
                    '+refs/remotes/origin/main:refs/heads/base'], check=True)


def start():
    home = ROOT/'home'
    home.mkdir(mode=0o700, exist_ok=True)
    env = dict(PATH=PATH, HOME=str(home), LANG='en_US.UTF-8', KIT_CONTROLLER=str(CONTROL),
               ACTIONS_RUNNER_HOOK_JOB_STARTED=str(CONTROL/'guard.sh'))
    if not (APP/'.runner').is_file():
        token = api('/actions/runners/registration-token', 'POST')['token']
        subprocess.run(['./config.sh', '--unattended', '--url', 'https://github.com/'+REPO,
                        '--name', NAME, '--no-default-labels', '--labels', NAME],
                       cwd=APP, env=dict(env, ACTIONS_RUNNER_INPUT_TOKEN=token), check=True, timeout=150)
    # 只带启动必需的变量，不继承个人 shell 的 HOME、凭据、代理、SSH Agent 或 Docker 配置。
    plist = Path.home()/'Library/LaunchAgents'/(LABEL+'.plist')
    domain = 'gui/'+str(os.getuid())
    require(not plist.is_symlink(), '保留现有 LaunchAgent 链接')
    if plist.exists():
        require(plistlib.loads(plist.read_bytes()).get('WorkingDirectory') == str(APP), '同名服务非本工具管理')
        subprocess.run(['launchctl', 'bootout', domain+'/'+LABEL], capture_output=True, timeout=30)
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps(dict(Label=LABEL, WorkingDirectory=str(APP),
        ProgramArguments=['/usr/bin/env', '-i', *[key+'='+value for key, value in env.items()], '/bin/bash', 'run.sh'],
        RunAtLoad=True, KeepAlive=True, ThrottleInterval=30, Umask=0o077,
        StandardOutPath=str(ROOT/'service.log'), StandardErrorPath=str(ROOT/'error.log'))))
    subprocess.run(['launchctl', 'bootstrap', domain, plist], check=True)


if __name__ == '__main__':
    os.umask(0o077)
    preflight()
    download()
    deploy()
    start()
