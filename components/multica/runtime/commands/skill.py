"""发布并回读 Kit 声明的完整 Multica Skill 文本包。"""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from lib.cli import CommandError, Multica, add_connection_options, select
from lib.config import CONFIG, load_json

KIT = CONFIG.parents[3]


def stage_skill(source, destination):
    destination.mkdir()
    subprocess.run([sys.executable, str(KIT / 'scripts/package_skill.py'), 'stage',
                    str(source), str(destination), 'copy'], check=True)
    contents = {}
    for path in sorted(destination.rglob('*')):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(destination)
        if any(part.startswith('.') for part in relative.parts):
            continue
        if path.name.casefold() in ('license', 'license.md', 'license.txt'):
            # Multica strips the common LICENSE names from an imported archive.
            relative = relative.with_name('LICENSE-KIT.txt')
        try:
            contents[relative.as_posix()] = path.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            # Multica imports UTF-8 supporting files. Host-only icon assets stay in Kit.
            continue
    if 'SKILL.md' not in contents:
        raise CommandError(f'本地 Skill 包缺少 SKILL.md：{source.name}')
    return contents


def remote_files(row):
    return {'SKILL.md': row['content'], **{item['path']: item['content'] for item in row.get('files', [])}}


def apply(args):
    if os.environ.get('MULTICA_TASK_ID') or os.environ.get('MULTICA_TOKEN', '').startswith('mat_'):
        raise CommandError('工作区 Skill 应在管理员终端发布')
    config = load_json(CONFIG / 'workspace-skills.json')
    names = args.skill or sorted(config)
    if missing := set(names) - config.keys():
        raise CommandError(f'未声明的工作区 Skill：{", ".join(sorted(missing))}')
    client = Multica(args)
    rows = client('skill', 'list')
    with TemporaryDirectory(prefix='kit-multica-skills-') as directory:
        scratch = Path(directory)
        for name in dict.fromkeys(names):
            source = (KIT / config[name]).resolve()
            if (KIT / 'skills') not in source.parents or source.name != name:
                raise CommandError(f'工作区 Skill 声明路径无效：{name}')
            contents = stage_skill(source, scratch / name)
            matches = [row for row in rows if row['name'].casefold() == name.casefold()]
            existing = select(matches, name, ('name',), 'Skill') if matches else None
            if existing and remote_files(client('skill', 'get', existing['id'], '--with-content')) == contents:
                print(f'工作区 Skill 已同步：{name}')
                continue
            print(f'{"更新" if existing else "创建"}工作区 Skill：{name}')
            if args.preview:
                continue
            archive = scratch / f'{name}.skill'
            with ZipFile(archive, 'w', ZIP_DEFLATED) as zipped:
                for path, content in contents.items():
                    zipped.writestr(path, content)
            result = client('skill', 'import', '--file', str(archive), '--on-conflict',
                            'overwrite' if existing else 'fail')
            published = result.get('skill') or result
            if published.get('name') != name or (existing and existing['id'] != published.get('id')):
                raise CommandError(f'工作区 Skill 发布结果未确认：{name}')
            if remote_files(client('skill', 'get', published['id'], '--with-content')) != contents:
                raise CommandError(f'工作区 Skill 发布内容读回不一致：{name}')


def register(commands):
    entry = commands.add_parser('skill', help='发布工程所需的工作区 Skill')
    parser = entry.add_subparsers(dest='operation', required=True).add_parser('apply', help='发布并核对 Kit 声明的 Skill')
    add_connection_options(parser)
    parser.add_argument('--skill', action='append', help='只发布指定 Skill，可重复')
    parser.set_defaults(run=apply)
