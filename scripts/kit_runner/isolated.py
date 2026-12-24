"""只把候选归档交给测试进程。宿主的登录目录、Runner 凭据和引擎套接字不传入测试。"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import uuid

HERE = Path(__file__).resolve().parent
PATH = '/opt/homebrew/opt/python@3.11/libexec/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin'
# 归档解包、初始化和执行都在隔离边界内完成。测试使用全新的 Git 配置。
SETUP = """
set -eu
umask 022
mkdir kit
cd kit
tar -xf -
git init -q
git remote add origin https://github.com/iampkuhz/feipi-agent-kit.git
git add -f .
git -c user.name=Kit -c user.email=kit@example.invalid commit -qm kit
"""
CHECK = SETUP + 'exec python3 -B scripts/harness/kit_ci.py "$1"'
# 验证目标发行版的系统 Zsh、用户入口及 Python 子进程。联网安装由 verify.py --containers 独立覆盖。
ALI = SETUP + """
test "$(id -u)" != 0
grep -qx 'ID="alinux"' /etc/os-release
cp -R components/zsh/. "$HOME/"
cp -R components/linux/zsh/. "$HOME/"
echo 'KIT_TEST=shared' > "$HOME/.env.shared"
echo 'KIT_TERMINAL=interactive' > "$HOME/.env.interactive"
mkdir -p "$HOME/.local/bin"
ln -s /bin/true "$HOME/.local/bin/kit-child"
for mode in -c -lc -ic -lic; do
  zsh "$mode" '
    [[ $KIT_TEST == shared ]] || exit 2
    if [[ -o interactive ]]; then
      [[ $KIT_TERMINAL == interactive ]] || exit 3
    else
      [[ -z $KIT_TERMINAL ]] || exit 4
    fi
    /usr/libexec/platform-python -IB -c "import subprocess; subprocess.check_call([\\"kit-child\\"])"
  '
done
echo "Alibaba Cloud Linux 3 验证通过"
"""


def mac(root, program, args, **kwargs):
    home = root/'home'
    tmp = root/'tmp'
    home.mkdir()
    tmp.mkdir()
    env = dict(HOME=str(home), PATH=PATH, TMPDIR=str(tmp), XDG_RUNTIME_DIR=str(root),
               LANG='en_US.UTF-8', TERM='dumb', GIT_CONFIG_NOSYSTEM='1',
               GIT_CONFIG_GLOBAL='/dev/null', PYTHONDONTWRITEBYTECODE='1')
    subprocess.run(['/usr/bin/sandbox-exec', '-D', 'SCRATCH='+str(root), '-f', str(HERE/'mac.sb'),
                    '/bin/bash', '-ec', program, 'kit', *args], cwd=root, env=env, **kwargs)


def linux(image, program, args, **kwargs):
    # 单次连接指定的 Podman 机器。只传标准输入，不挂载工作区或 Docker API。
    config = json.loads((HERE/'images.json').read_text())
    name = 'kit-'+uuid.uuid4().hex
    docker = ['docker', '--host', 'unix://'+config['socket']]
    env = dict(PATH=PATH, HOME=os.environ['HOME'])
    try:
        subprocess.run([*docker, 'run', '--name', name, '--rm', '--init', '--pull=never',
                        '--network=none', '--cap-drop=ALL', '--security-opt=no-new-privileges',
                        '--pids-limit=512', '--memory=768m', '--user=admin', '-i', config[image],
                        '/bin/bash', '-ec', program, 'kit', *args], env=env, **kwargs)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        subprocess.run([*docker, 'stop', '--time', '3', name], env=env, capture_output=True, timeout=30)
        raise


def check(archive, name):
    with tempfile.TemporaryDirectory(prefix='kit-check-', dir='/private/tmp') as tmp:
        # 不允许测试输出向 GitHub 工作流注入指令，也不把本机目录和日志全文发布到公开仓库。
        with archive.open('rb') as data, tempfile.TemporaryFile(dir=tmp) as log:
            options = dict(stdin=data, stdout=log, stderr=subprocess.STDOUT, timeout=720, check=True)
            try:
                if name == 'mac':
                    mac(Path(tmp), CHECK, [name], **options)
                else:
                    linux('ubuntu', CHECK, [name], **options)
                    if name == 'linux':
                        data.seek(0)
                        linux('alinux3', ALI, [], **options)
            except subprocess.CalledProcessError as error:
                log.seek(max(0, log.tell()-4096))
                for line in log.read().decode(errors='replace').splitlines()[-18:]:
                    print('  |', line[:240].replace('##[', '# [').replace('::', ': :'))
                raise SystemExit(f'{name} 验证失败，退出码 {error.returncode}') from None
            print(name, '验证通过', '（含 Alibaba Cloud Linux 3）' if name == 'linux' else '')
