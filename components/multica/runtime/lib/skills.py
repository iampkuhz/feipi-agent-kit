"""发布并回读 Kit 声明的 Multica Skill 文本包。"""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from lib.cli import CommandError, select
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


def workspace_skill_sources(roles):
    config = load_json(CONFIG / 'workspace-skills.json')
    sources = {name: (KIT / path).resolve() for name, path in config.items()}
    for name, source in sources.items():
        if (KIT / 'skills') not in source.parents or source.name != name or not (source / 'SKILL.md').is_file():
            raise CommandError(f'工作区 Skill 声明路径无效：{name}')
    for role, policy in roles.items():
        missing = set(policy['workspace_skills']) - sources.keys()
        if missing:
            raise CommandError(f'{role} 的挂载未登记到工作区：{", ".join(sorted(missing))}')
        for name in policy['specialty_skills']:
            if not (KIT / 'skills' / 'feitato' / name / 'SKILL.md').is_file():
                raise CommandError(f'{role} 的专项 Skill 找不到正式入口：{name}')
    return sources


def apply_skills(client, sources):
    rows = client('skill', 'list')
    with TemporaryDirectory(prefix='kit-multica-skills-') as directory:
        scratch = Path(directory)
        for name, source in sorted(sources.items()):
            contents = stage_skill(source, scratch / name)
            matches = [row for row in rows if row['name'].casefold() == name.casefold()]
            existing = select(matches, name, ('name',), 'Skill') if matches else None
            if existing and remote_files(client('skill', 'get', existing['id'], '--with-content')) == contents:
                print(f'工作区 Skill 已同步：{name}')
                continue
            print(f'{"更新" if existing else "创建"}工作区 Skill：{name}')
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
