"""默认跑离线回归。指定 --containers 时在一次性 Podman 容器内复验当前工作区。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
IMAGES = {
    'alinux3': ('alibaba-cloud-linux-3-registry.cn-hangzhou.cr.aliyuncs.com/alinux3/alinux3'
                '@sha256:36089366479c8e6ea40797bc527fa1bc1e3e9ebd10365e778c08ef407c9c35bd'),
    'ubuntu': 'docker.io/library/ubuntu:24.04',
    'debian': 'docker.io/library/debian:12-slim',
}


def run(args, *, timeout=180, stdin=None):
    process = subprocess.run(args, cwd=ROOT, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             timeout=timeout, text=True, errors='replace')
    if process.returncode:
        raise RuntimeError('\n'.join(line[:280] for line in process.stdout.splitlines()[-18:]))
    return process.stdout


def offline():
    for suite in ('test_linux.py', 'test_workbench.py'):
        run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests/workbench', '-p', suite])


def pack(archive):
    # 沿用正式发布的 Git 忽略规则，避免把私有模块带入测试容器。
    sys.path.insert(0, str(ROOT/'scripts/workbench'))
    from main import mappings
    sources = ['workbench', 'scripts/harness/validate_registry.py', 'tools/runtime/service_health.py',
               'components/linux/bootstrap/packages.sh', 'components/linux/bootstrap/ohmyzsh.sh',
               'components/linux/bootstrap/home-zsh.sh', 'components/linux/tests/smoke.sh',
               'scripts/workbench/main.py', 'scripts/workbench/agent_config.py', 'scripts/workbench/rollback.py']
    sources.extend(str(src.relative_to(ROOT)) for src, _ in mappings('linux').values())
    with tarfile.open(archive, 'w') as stream:
        for name in sources:
            path = ROOT/name
            if path.is_symlink() or not path.is_file():
                raise ValueError(f'测试源码必须是普通文件 {path}')
            stream.add(path, arcname=name, recursive=False)


def container(name, archive, context):
    # 缓存只含系统依赖。用镜像 ID 运行，防止并发构建改写同名标签。
    image = run(['podman', 'build', '--pull=missing', '--layers', '--build-arg', 'BASE='+IMAGES[name],
                 '-t', 'localhost/kit-linux-test:'+name, str(context)], timeout=900).splitlines()[-1]
    instance = 'kit-linux-' + uuid.uuid4().hex
    command = 'mkdir kit && cd kit && tar -xf - && exec bash components/linux/tests/smoke.sh'
    try:
        with archive.open('rb') as data:
            output = run(['podman', 'run', '--rm', '--name', instance, '--init', '-i', image,
                          'bash', '-ec', command], stdin=data, timeout=420)
        if 'KIT_LINUX_OK' not in output:
            raise RuntimeError('未收到容器验收结果')
    except subprocess.TimeoutExpired:
        subprocess.run(['podman', 'stop', '--time', '3', instance], timeout=30, check=False)
        raise


def check(name, operation):
    start = time.monotonic()
    try:
        operation()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'失败 {name}\n{error}', file=sys.stderr, flush=True)
        return False
    print(f'通过 {name}  {time.monotonic() - start:.1f}s', flush=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--containers', nargs='*', choices=list(IMAGES), help='默认覆盖全部发行版，也可指定名称')
    args = parser.parse_args()
    if not check('Linux 与工作台离线回归', offline):
        return 1
    if args.containers is None:
        return 0
    if not shutil.which('podman'):
        parser.error('容器验证需要已启动的 Podman')
    with tempfile.TemporaryDirectory(prefix='kit-linux-') as directory:
        work = Path(directory)
        archive = work/'source.tar'
        pack(archive)
        context = work/'build'
        context.mkdir()
        shutil.copyfile(HERE/'Containerfile', context/'Containerfile')
        names = list(dict.fromkeys(args.containers or IMAGES))
        with ThreadPoolExecutor(max_workers=len(names)) as pool:
            results = list(pool.map(lambda name: check(name, lambda: container(name, archive, context)), names))
        return int(not all(results))


if __name__ == '__main__':
    sys.exit(main())
