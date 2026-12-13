"""按 Kit 发布版本同步 Multica 工作区 Skills。"""
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from lib.cli import CommandError, select
from lib.config import CONFIG, load_json

KIT = CONFIG.parents[3]
VERSION_PATH = 'agents/openai.yaml'
VERSION_PATTERN = re.compile(r'^version:[ \t]*([0-9]+)[ \t]*$', re.M)


def skill_version(text):
    matches = VERSION_PATTERN.findall(text)
    return int(matches[0]) if len(matches) == 1 and int(matches[0]) > 0 else None


def skill_versions(sources):
    versions = {}
    for name, source in sources.items():
        version = skill_version((source / VERSION_PATH).read_text(encoding='utf-8'))
        if version is None:
            raise CommandError(f'{name} 的 {VERSION_PATH} 须有一个正整数 version')
        versions[name] = version
    return versions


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


def read_skill_version(client, row):
    saved = client('skill', 'get', row['id'], '--with-content')
    if saved['id'] != row['id'] or saved['workspace_id'] != client.workspace:
        raise CommandError(f'无法核对工作区 Skill 身份：{row["name"]}')
    metadata = next((item['content'] for item in saved['files'] if item['path'] == VERSION_PATH), '')
    return {
        'id': saved['id'],
        'updated_at': saved['updated_at'],
        'version': skill_version(metadata),
    }


def observed_skill_version(client, row, previous):
    if (previous.get('id') == row['id'] and row.get('updated_at')
            and previous.get('updated_at') == row['updated_at'] and type(previous.get('version')) is int):
        return previous
    return read_skill_version(client, row)


def apply_skills(client, sources, versions):
    receipt_path = client.config_path.with_name(f'kit-skill-releases-{client.workspace}.json')
    try:
        initial = load_json(receipt_path)
    except (FileNotFoundError, json.JSONDecodeError):
        initial = {}
    previous = initial.get('skills', {}) if isinstance(initial, dict) and initial.get('server') == client.server else {}
    rows = client('skill', 'list')
    results = []
    receipts = {}
    with TemporaryDirectory(prefix='kit-multica-skills-') as directory:
        scratch = Path(directory)
        for name, source in sorted(sources.items()):
            matches = [row for row in rows if row['name'].casefold() == name.casefold()]
            existing = select(matches, name, ('name',), 'Skill') if matches else None
            version = versions[name]
            label = f'{name} v{version}'
            if existing:
                receipt = observed_skill_version(client, existing, previous.get(name, {}))
                remote_version = receipt['version']
                if remote_version == version:
                    print(f'工作区 Skill 已同步：{label}')
                    receipts[name] = receipt
                    results.append(existing)
                    continue
                if remote_version is not None and remote_version > version:
                    raise CommandError(f'{label} 低于线上版本 v{remote_version}')
            print(f'{"更新" if existing else "创建"}工作区 Skill：{label}')
            contents = stage_skill(source, scratch / name)
            archive = scratch / f'{name}.skill'
            with ZipFile(archive, 'w', ZIP_DEFLATED) as zipped:
                for path, content in contents.items():
                    zipped.writestr(path, content)
            result = client('skill', 'import', '--file', str(archive), '--on-conflict',
                            'overwrite' if existing else 'fail')
            published = result.get('skill') or result
            if published.get('name') != name or (existing and existing['id'] != published['id']):
                raise CommandError(f'工作区 Skill 发布结果未确认：{name}')
            receipt = read_skill_version(client, published)
            if receipt['version'] != version:
                raise CommandError(f'工作区 Skill 发布版本读回不一致：{label}')
            receipts[name] = receipt
            results.append(published)
    state = {'server': client.server, 'skills': receipts}
    if initial != state:
        with TemporaryDirectory(prefix='kit-skill-releases-', dir=receipt_path.parent) as directory:
            updated = Path(directory) / receipt_path.name
            updated.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            updated.replace(receipt_path)
    return results
