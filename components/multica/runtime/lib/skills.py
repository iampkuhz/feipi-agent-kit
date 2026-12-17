"""按 Kit 发布版本同步 Multica 工作区 Skills。"""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from lib.cli import CommandError, select
from lib.config import CONFIG, load_json
from lib.terminal import action_line

KIT = CONFIG.parents[3]
PLATFORM = 'feipi-multica-operations'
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
    return sources


def manifest(contents):
    return sha256(json.dumps(contents, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def platform_contents(saved):
    contents = {item['path']: item['content'] for item in saved['files']}
    contents['SKILL.md'] = saved['content']
    if (saved['name'] != PLATFORM or len(contents) != len(saved['files']) + 1
            or not all(isinstance(v, str) for v in contents.values())):
        raise CommandError('平台操作包身份或文件清单不完整')
    return contents


def read_skill_version(client, row):
    saved = client('skill', 'get', row['id'], '--with-content')
    if saved['id'] != row['id'] or saved['workspace_id'] != client.workspace:
        raise CommandError(f'无法核对工作区 Skill 身份：{row["name"]}')
    metadata = next((item['content'] for item in saved['files'] if item['path'] == VERSION_PATH), '')
    receipt = dict(id=saved['id'], updated_at=saved['updated_at'], version=skill_version(metadata))
    if row['name'] == PLATFORM:
        receipt['manifest'] = manifest(platform_contents(saved))
    return receipt


def observed_skill_version(client, row, previous):
    if (previous.get('id') == row['id'] and row.get('updated_at')
            and previous.get('updated_at') == row['updated_at'] and type(previous.get('version')) is int):
        return previous
    return read_skill_version(client, row)


def skill_receipts(client):
    path = client.config_path.with_name(f'kit-skill-releases-{client.workspace}.json')
    try:
        initial = load_json(path)
    except (FileNotFoundError, json.JSONDecodeError):
        initial = {}
    previous = initial.get('skills', {}) if isinstance(initial, dict) and initial.get('server') == client.server else {}
    return path, previous


def resolve_skill(client, rows, name, previous):
    matches = [row for row in rows if row['name'].casefold() == name.casefold()]
    if not matches:
        return None, None
    current = select(matches, name, ('name',), 'Skill')
    return current, observed_skill_version(client, current, previous.get(name, {}))


def apply_skills(client, changes, sources, path, receipts, ids):
    results = dict(ids)
    with TemporaryDirectory(prefix='kit-multica-skills-') as directory:
        scratch = Path(directory)
        for change in changes:
            name = change.key
            contents = stage_skill(sources[name], scratch / name)
            archive = scratch / f'{name}.skill'
            with ZipFile(archive, 'w', ZIP_DEFLATED) as zipped:
                for file, content in contents.items():
                    zipped.writestr(file, content)
            if name == PLATFORM and change.current:
                pair = platform_pair(client, change, contents)
                if pair != change.package_plan:
                    raise CommandError('平台操作包在确认后发生变化，须重新预览')
            result = client('skill', 'import', '--file', str(archive), '--on-conflict',
                            'overwrite' if change.current else 'fail')
            published = result.get('skill') or result
            if published.get('name') != name or (change.current and change.current['id'] != published['id']):
                raise CommandError(f'工作区 Skill 发布结果未确认：{name}')
            receipt = read_skill_version(client, published)
            if receipt['version'] != change.version:
                raise CommandError(f'工作区 Skill 发布版本读回不一致：{name}')
            if name == PLATFORM and receipt.get('manifest') != manifest(contents):
                raise CommandError('平台操作包回读清单与实际发布内容不符，停止后续写入')
            receipts[name] = receipt
            results[name] = published['id']
            detail = f'{name} · {change.version_label()}'
            print(f'工作区 Skill  {action_line(change.action, detail)}')
    if receipts:
        save_skill_receipts(client, path, receipts)
    return results


def save_skill_receipts(client, path, receipts):
    state = {'server': client.server, 'skills': receipts}
    with TemporaryDirectory(prefix='kit-multica-skill-receipts-', dir=path.parent) as directory:
        updated = Path(directory) / path.name
        updated.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        updated.replace(path)


def platform_pair(client, change, local):
    row = change.current
    saved = client('skill', 'get', row['id'], '--with-content')
    if (saved['workspace_id'] != client.workspace or saved['id'] != row['id']
            or saved.get('updated_at') != row['updated_at']):
        raise CommandError('平台操作包在预览中改变')
    remote = platform_contents(saved)
    if (skill_version(remote.get(VERSION_PATH, '')) != change.installed
            or skill_version(local[VERSION_PATH]) != change.version):
        raise CommandError('平台操作包版本在预览中改变')
    missing = remote.keys() - local.keys()
    if missing:
        raise CommandError(f'线上有 {len(missing)} 个独有文件，禁止整包覆盖，先核对合入后的主干')
    count = sum(remote.get(key) != value for key, value in local.items())
    pair = manifest(remote), manifest(local)
    change.reason = (f'文件 {len(remote)} → {len(local)}，差异 {count} 项，'
                     f'摘要 {pair[0][:12]} → {pair[1][:12]}')
    return pair


def refresh_platform_skill(client, changes, sources, *, explicit=True, receipt=None):
    """普通预览揭示同版差异。仅显式刷新可选同版替换，线上独有文件始终保留。"""
    change = changes[PLATFORM]
    if not change.current or change.action == '受阻' or (change.installed or 0) > change.version:
        return
    with TemporaryDirectory() as root:
        local = stage_skill(sources[PLATFORM], Path(root) / PLATFORM)
    # 只在列表身份与更新时间已匹配、且本地清单也未变时复用已验回执。
    if (not explicit and change.installed == change.version and receipt
            and receipt.get('id') == change.current['id'] and change.current.get('updated_at')
            and receipt.get('updated_at') == change.current['updated_at']
            and receipt.get('manifest') == manifest(local)):
        return
    change.package_plan = platform_pair(client, change, local)
    if change.installed == change.version and change.package_plan[0] != change.package_plan[1]:
        reason = '同版平台操作包内容变化，' + change.reason
        if explicit:
            change.action, change.reason = '升级', reason
        else:
            change.block(reason + '，请从已验主干使用 --refresh-platform-skill')


def check_wait_package(client, row, source):
    """接管须确认原席能读取新凭证。同版同名不代表程序相同。"""
    remote = client('skill', 'get', row['id'], '--with-content')
    with TemporaryDirectory() as tmp:
        local = stage_skill(source, Path(tmp) / source.name)
    actual = platform_contents(remote)
    if (remote['workspace_id'] != client.workspace or remote['id'] != row['id']
            or remote['name'] != source.name or actual != local):
        raise CommandError('原席未安装同版接管入口，保留原流程')
