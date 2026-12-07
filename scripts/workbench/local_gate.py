"""在本机从指定提交运行项目 Gate，并输出回执。"""

import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

from agent_config import commit_sha, git, project_identity


def checked_git(project, env, *args):
    result = git(project, *args, env=env)
    if result.returncode:
        raise ValueError(f'准备 Gate 副本失败（git {args[0]}）：{result.stderr.strip()}')
    return result.stdout.strip()


def run_local_gate(path: Path, head: str, command: list[str]) -> int:
    codex = shutil.which('codex')
    if codex is None:
        raise ValueError('本机 Gate 需要支持命名权限档位的 Codex CLI。请先安装 Codex CLI。')
    codex = str(Path(codex).resolve())

    with tempfile.TemporaryDirectory(prefix='feipi-gate-') as temporary:
        scratch = Path(temporary).resolve()
        home = scratch/'home'
        codex_home = home/'.codex'
        tmp = scratch/'tmp'
        checkout = scratch/'checkout'
        codex_home.mkdir(parents=True)
        tmp.mkdir()
        checkout.mkdir()
        env = {key: os.environ[key] for key in ('PATH', 'LANG', 'LC_ALL', 'LC_CTYPE') if key in os.environ}
        env.update(HOME=str(home), CODEX_HOME=str(codex_home), TMPDIR=str(tmp),
                   GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_NO_REPLACE_OBJECTS='1', GIT_NO_LAZY_FETCH='1',
                   GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='file')

        project, repository = project_identity(path, env=env, allow_no_origin=True)
        sha = commit_sha(project, head, env=env)
        object_format = checked_git(project, env, 'rev-parse', '--show-object-format')
        checked_git(checkout, env, 'init', '--quiet', '--template=', f'--object-format={object_format}')
        checked_git(checkout, env, 'fetch', '--quiet', '--no-tags', '--no-recurse-submodules', '--', str(project), sha)
        checked_git(checkout, env, 'checkout', '--quiet', '--detach', sha)

        (codex_home/'config.toml').write_text(
            '[permissions.feipi-gate.filesystem]\n'
            '":root" = "read"\n'
            f'{json.dumps(str(scratch), ensure_ascii=False)} = "write"\n'
            '[permissions.feipi-gate.network]\n'
            'enabled = false\n',
            encoding='utf-8',
        )
        environment = {
            'os': platform.system(), 'arch': platform.machine(),
            'python': platform.python_version(),
            'git': checked_git(checkout, env, '--version'),
            'codex': subprocess.check_output([codex, '--version'], env=env, text=True).strip(),
        }
        result = subprocess.run(
            [codex, 'sandbox', '-P', 'feipi-gate', '-C', str(scratch), '--',
             '/bin/sh', '-c', 'cd "$1" && shift && exec "$@"', 'sh', str(checkout), *command],
            cwd=scratch, env=env, stdin=subprocess.DEVNULL, stdout=sys.stderr,
        )
        exit_code = result.returncode if result.returncode >= 0 else 128 - result.returncode

    receipt = {'schema': 1, 'repository': repository, 'head': sha, 'command': command,
               'environment': environment, 'exit_code': exit_code}
    print(json.dumps(receipt, ensure_ascii=False))
    return exit_code
