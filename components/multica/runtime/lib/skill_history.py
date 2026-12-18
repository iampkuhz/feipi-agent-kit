"""从本地 Kit 历史还原需求定义包。只取文件，不执行旧提交的脚本。"""
import os
from contextlib import contextmanager
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from lib.bindings import require
from lib.cli import CommandError

SCOPE = 'feipi-requirements-define-scope'


def git(root, *args):
    try:
        return subprocess.run(
            ['git', '--no-replace-objects', '-C', str(root), *args], check=True,
            env=dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='file'),
            capture_output=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise CommandError(f'{SCOPE} 无法读取本地发布来源，请核对 Kit 主干历史') from error


def first_version(root, relative, version):
    # 只认主线第一次交付该整数版本的包。同日后续提交不能改写已发布的基准。
    require(version and git(root, 'rev-parse', '--is-shallow-repository').strip() == b'false',
            f'{SCOPE} 缺少有效旧版本或完整 Kit 历史')
    commits = git(root, 'log', '--first-parent', '--reverse', '--format=%H',
                  '-G', f'^version:[[:blank:]]*{version}[[:blank:]]*$', '--',
                  str(relative / 'agents/openai.yaml')).splitlines()
    require(commits, f'{SCOPE} 未找到 v{version} 的主线来源')
    return commits[0].decode('ascii')


@contextmanager
def source_at(root, relative, commit):
    require(re.fullmatch('[0-9a-f]{40}', commit) and relative.name == SCOPE,
            '需求定义包来源须为已核对的 Kit 提交')
    entries = git(root, 'ls-tree', '-rz', commit, '--', str(relative))
    with TemporaryDirectory(prefix='kit-scope-') as directory:
        source = Path(directory).resolve() / SCOPE
        for entry in entries.rstrip(b'\0').split(b'\0'):
            if not entry:
                continue
            info, path = entry.split(b'\t', 1)
            mode, kind, oid = info.split()
            item = Path(path.decode()).relative_to(relative)
            require(kind == b'blob' and '..' not in item.parts, '需求定义包历史路径无效')
            body = git(root, 'cat-file', 'blob', oid.decode())
            if mode == b'120000':
                # 独立副本只物化该提交中指向 Kit 图库的同名 PNG。
                icon = Path('assets/skill-icons') / item.name
                require(item.suffix == '.png' and body == os.fsencode(os.path.relpath(icon, (relative / item).parent)),
                        '需求定义包存在无法核实的历史链接')
                body = git(root, 'show', f'{commit}:{icon}')
            target = source / item
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body)
        require((source / 'SKILL.md').is_file(), '基线缺少需求定义包')
        yield source
