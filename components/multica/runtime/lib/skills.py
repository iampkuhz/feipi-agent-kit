"""按 Kit 实际打包内容发布工作区 Skill，逐包查回和确认。"""
from dataclasses import dataclass
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Callable
from threading import Lock
from zipfile import ZipFile, ZIP_DEFLATED

from lib.bindings import SKILL as PLATFORM, digest as manifest, require
from lib.cli import CommandError, select
from lib.config import CONFIG, load_json
from lib.skill_history import SCOPE, first_version, source_at
from lib.terminal import action_line

KIT = CONFIG.parents[3]
REQUIREMENTS = 'feipi-multica-manage-requirements'
# 仅允许已部署的完整 v2 包（Kit 18b2fc19）升级到核定组合包。两端均由 stage_skill 生成。
REQUIREMENTS_PAIR = ('aa5ba82f2ad3f2909ba25e1856a186878f5227d28cef8895adbadbe9e3d83814',
                     'c1a19e3879afcb501436f03461a2b20209eff9347eda14741c86d9754f3a4487')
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


_STAGING = Lock()


def stage_skill(source, destination):
    # 多包并行取件时，打包器临时调整进程的模块搜索路径，只串行化本地打包。
    with _STAGING:
        return _stage_skill(source, destination)


def _stage_skill(source, destination):
    destination.mkdir()
    # 直接调用 Kit 的打包实现，避免每一项预览和复核各启动一次解释器。
    # 每次加载独立模块，让 needs_filter 的目录缓存止于本次取件。
    spec = spec_from_file_location('package_skill', KIT / 'scripts/package_skill.py')
    packer = module_from_spec(spec)
    spec.loader.exec_module(packer)
    search = sys.path[:]
    try:
        icons = packer.shared_icons(source)
    finally:
        sys.path[:] = search
    for name, path in packer.package_entries(source, icons, 'copy').items():
        packer.stage_entry(path, destination / name, 'copy', icons)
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
            body = path.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            # Multica imports UTF-8 supporting files. Host-only icon assets stay in Kit.
            continue
        require(relative.as_posix() not in contents, f'{source.name} 打包后出现重复路径')
        contents[relative.as_posix()] = body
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


@dataclass(frozen=True)
class SkillPlan:
    server: str
    workspace: str
    before: dict | None
    target: str
    count: int


def package_contents(saved):
    files = saved.get('files')
    require(isinstance(saved.get('content'), str) and isinstance(files, list), '缺少 Skill 入口或文件清单')
    contents = {'SKILL.md': saved['content']}
    for item in files:
        path = item.get('path') if isinstance(item, dict) else None
        require(isinstance(path, str) and path and path not in contents
                and isinstance(item.get('content'), str)
                and item.get('skill_id', saved['id']) == saved['id'], 'Skill 文件重复、内容缺失或归属不符')
        contents[path] = item['content']
    return contents


def catalog_skill(client, rows, name):
    matches = [row for row in rows if row['name'].casefold() == name.casefold()]
    if not matches:
        return None
    row = select(matches, name, ('name',), 'Skill')
    require(row['name'] == name and row.get('id') and row.get('updated_at')
            and row.get('workspace_id', client.workspace) == client.workspace, f'工作区 Skill 身份不符：{name}')
    return row


def read_package(client, row, *, preview=None):
    saved = preview.get(row['id']) if preview and row.get('revision') is not None else None
    if not isinstance(saved, dict) or any(saved.get(k) != row[k] for k in ('updated_at', 'revision') if k in row):
        saved = client('skill', 'get', row['id'], '--with-content')
    elif getattr(client, 'progress', None):
        client.progress.count('reused')
    require(isinstance(saved, dict) and saved.get('id') == row['id'] and saved.get('name') == row['name']
            and saved.get('workspace_id') == client.workspace and saved.get('updated_at')
            and all(saved.get(k) == row[k] for k in ('updated_at', 'revision') if k in row),
            f'工作区 Skill 身份或修订变化：{row["name"]}')
    contents = package_contents(saved)
    receipt = dict(id=row['id'], updated_at=saved['updated_at'], version=skill_version(contents.get(VERSION_PATH, '')),
                   manifest=manifest(contents))
    if 'revision' in saved:
        receipt['revision'] = saved['revision']
    return receipt, contents


def resolve_skill(client, rows, name, previous, *, local=None, preview=None):
    current = catalog_skill(client, rows, name)
    if not current:
        return None, None
    cached = previous.get(name)
    if (name != SCOPE and local is not None and isinstance(cached, dict) and cached.get('id') == current['id']
            and cached.get('updated_at') == current['updated_at'] and cached.get('manifest') == manifest(local)
            and cached.get('version') == skill_version(local[VERSION_PATH])
            and ('revision' not in current or current['revision'] == cached.get('revision'))):
        return current, cached.copy()
    receipt, remote = read_package(client, current, preview=preview)
    if local is not None and remote != local:
        extra = len(remote.keys() - local.keys())
        if extra and (name == PLATFORM or (name not in (SCOPE, REQUIREMENTS)
                                           and receipt['version'] == skill_version(local[VERSION_PATH]))):
            raise CommandError(f'线上有 {extra} 个独有文件，禁止整包覆盖，请核对主干')
        total = extra + sum(remote.get(k) != v for k, v in local.items())
        receipt['difference'] = f'文件 {len(remote)} → {len(local)}，差异 {total} 项'
    return current, receipt


def scope_baseline(source, commit):
    with source_at(KIT, source.relative_to(KIT), commit) as snapshot:
        return stage_skill(snapshot, snapshot.parent / 'out')


def check_scope_release(source, commit):
    """对比候选与合入目标的实包，维护用例和不分发的文件不触发升版。"""
    before = scope_baseline(source, commit)
    with TemporaryDirectory(prefix='kit-scope-check-') as temp:
        after = stage_skill(source, Path(temp) / SCOPE)
    previous = skill_version(before.get(VERSION_PATH, ''))
    version = skill_version(after.get(VERSION_PATH, ''))
    require(previous and version and (before == after or version > previous),
            f'{SCOPE} 发布内容变化，须递增版本（v{previous} → v{version}）')


def check_scope_source(source, prior, receipt, version, target):
    if isinstance(prior, dict) and prior.get('id'):
        require(receipt and receipt['id'] == prior['id'], f'{SCOPE} 原对象已变化，须核实归属')
    if not receipt or (receipt['version'] and receipt['version'] >= version):
        return  # 新建、同版及线上较新仍沿用原计划
    installed = receipt['version']
    commit = first_version(KIT, source.relative_to(KIT), installed)
    baseline = scope_baseline(source, commit)
    # 主干 #90 在 v1 首发后补过决定规则。仅接受该次完整实包向 v2 迁移。
    if (installed == 1 and version == 2 and commit == 'ad787604a8d151f93ed3c3ac0557e059b491e9ca'
            and receipt['manifest'] != manifest(baseline)):
        baseline = scope_baseline(source, '3133c78893649b5b1884bd884ee492f6a0d8d7ff')
    require(skill_version(baseline.get(VERSION_PATH, '')) == installed
            and manifest(baseline) == receipt['manifest'],
            f"{SCOPE} 线上内容与 v{installed} 已核实来源不符（摘要 {receipt['manifest'][:12]}），禁止覆盖")
    # 即使 Cloud 落后多个版本，也不能把主线上后来改写的同版包作为升级目标。
    release = first_version(KIT, source.relative_to(KIT), version)
    require(manifest(scope_baseline(source, release)) == target,
            f'{SCOPE} v{version} 在首次交付后发生变化，请递增版本')


def local_package(change, source):
    with TemporaryDirectory(prefix='kit-multica-stage-') as root:
        contents = stage_skill(source, Path(root) / change.key)
    # import 按入口中的名称处理冲突，不能只在写后核对返回的名称。
    header = contents['SKILL.md'].splitlines()
    require(header[:1] == ['---'] and '---' in header[1:]
            and [s for s in header[1:header.index('---', 1)] if s.startswith('name:')] == [f'name: {change.key}'],
            f'{change.key} 的入口名称与工作区声明不符')
    require(skill_version(contents.get(VERSION_PATH, '')) == change.version,
            f'{change.key} 的打包版本变化，请重新预览')
    return contents


def check_requirements_refresh(installed, version, source, target):
    old, new = REQUIREMENTS_PAIR
    require(installed == version == 2 and target == new and source in (old, new),
            '需求包版本或清单不在已核定的正向范围')


def check_same_version(change, prior):
    plan = change.package_plan
    before = plan.before
    require(change.key != SCOPE, '需求定义包须递增版本')
    if prior is not None:
        require(isinstance(prior, dict) and prior.get('id') == before['id'], '原发布回执的对象不符')
    if change.key == REQUIREMENTS:
        check_requirements_refresh(change.installed, change.version, before['manifest'], plan.target)
        return '需求管理包来源和目标摘要已核定'
    require(prior is not None, '缺少原发布回执，请核对发布时使用的设备和 CLI profile')
    # 旧工具只记这三项。缺损的新版记录不能退回旧规则，操作包仍须核对完整清单。
    if prior.keys() == {'id', 'updated_at', 'version'}:
        require(change.key != PLATFORM, '操作包缺少原发布清单，不能凭旧版安装记录覆盖')
        require(type(prior['version']) is int and prior['version'] == before['version']
                and prior['updated_at'] == before['updated_at'], '旧版安装记录与线上版本或更新时间不符')
        return '旧版安装记录匹配，按仓库内容覆盖'
    require(prior == before, '原发布回执与线上修订或内容不符，请核对线上变更')
    return '原发布回执匹配'


def plan_skill(client, rows, change, source, state, full=False, *, preview=None, read_contents=False):
    name = change.key
    local = local_package(change, source)
    target = manifest(local)
    pending = state['pending'].get(name)
    previous = {} if full or pending or read_contents else state['skills']
    row, receipt = resolve_skill(client, rows, name, previous, local=local, preview=preview)
    if pending:
        require(row and pending.get('id') in (None, row['id']) and pending['target'] == receipt['manifest'] == target,
                f'{name} 上次未确认，须核对原对象与目标摘要，禁止重发')
    if name == SCOPE and not pending:
        check_scope_source(source, state['skills'].get(name), receipt, change.version, target)
    difference = receipt.pop('difference', '') if receipt else ''
    change.package_plan = SkillPlan(client.server, client.workspace, receipt, target, len(local))
    change.assess(row, receipt['version'] if receipt else None)
    if pending:
        change.action, change.reason = '查回', '目标内容一致，仅补本地回执'
    elif receipt and receipt['manifest'] != target and change.installed == change.version:
        try:
            reason = check_same_version(change, state['skills'].get(name))
        except CommandError as error:
            change.block(f'同版内容不符，{difference}，{error}')
        else:
            change.action = '升级' if full else '同版更新'
            change.reason = f'{reason}，仅随全量升级（需在用项目） · {difference}'
    elif difference and change.selectable:
        change.reason = difference


def skill_receipts(client):
    path = client.config_path.with_name(f'kit-skill-releases-{client.workspace}.json')
    try:
        state = load_json(path)
    except FileNotFoundError:
        state = {}
    require(isinstance(state, dict) and state.get('server', client.server) == client.server
            and state.get('workspace', client.workspace) == client.workspace, 'Skill 回执来源不符，请核对服务与工作区')
    for key in ('skills', 'pending'):
        require(isinstance(state.setdefault(key, {}), dict), 'Skill 回执结构有误')
    require(all(isinstance(v, dict) and 'id' in v and v.get('target') for v in state['pending'].values()),
            '存在无法核对的 Skill 导入记录，请保留现场')
    return path, state


def save_skill_receipts(client, path, state):
    state.update(server=client.server, workspace=client.workspace)
    with TemporaryDirectory(prefix='kit-multica-skill-receipts-', dir=path.parent) as directory:
        updated = Path(directory) / path.name
        updated.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        updated.replace(path)


def recheck_skill(client, change, rows, path, state):
    plan = change.package_plan
    name = change.key
    require((client.server, client.workspace) == (plan.server, plan.workspace),
            f'{name} 工作区已变化，请重新预览')
    try:
        # 从预览时的 ID 取件，同时核对同名对象仍唯一。相同时间戳不能替代实际内容。
        actual = read_package(client, change.current)[0] if change.current else None
        require(actual == plan.before and catalog_skill(client, rows, name) == change.current,
                '工作区对象或内容已变化')
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
        # 仅撤下已失效的证明。此处未发送新请求，不新增待查，也不清除已有待查。
        if name == SCOPE and change.current and name not in state['pending']:
            # 即使首次升级还没有成功回执，也要让下次预览识别同名替换对象。
            state['skills'][name] = {'id': change.current['id']}
            save_skill_receipts(client, path, state)
        elif name in state['skills']:
            del state['skills'][name]
            save_skill_receipts(client, path, state)
        if change.action == '查回':
            raise CommandError(f'{name} 查回未确认，保留待查记录，请核对原对象，勿重发') from None
        raise CommandError(f'{name} 在确认后发生变化或无法核实，请重新预览') from None
    return actual


@dataclass(frozen=True)
class TransferCheck:
    digest: str
    verify: Callable[[dict], None]


def check_platform_package(client, change, source, receipt):
    """在原帖接管和流程写入前复核同一对象和完整内容。"""
    plan = change.package_plan
    require((client.server, client.workspace) == (plan.server, plan.workspace)
            and change.current and change.current['id'] == receipt['id']
            and receipt['manifest'] == plan.target, '操作包来源或回执已变化，保留原流程')
    row = catalog_skill(client, client('skill', 'list'), PLATFORM)
    require(row and row['id'] == receipt['id'], '操作包已变化，保留原流程')
    current, remote = read_package(client, row)
    require(current == receipt and remote == local_package(change, source),
            '操作包与确认版本不符，保留原流程')


def import_skill(client, change, contents, path, state, transfer):
    name = change.key
    expected = change.package_plan.target
    old_id = change.current['id'] if change.current else None
    with TemporaryDirectory(prefix='kit-multica-skills-') as directory:
        archive = Path(directory) / f'{name}.skill'
        with ZipFile(archive, 'w', ZIP_DEFLATED) as zipped:
            for file, content in contents.items():
                zipped.writestr(file, content)
        # 先废止旧回执。即使进程在 import 返回前退出，下次也只能查回。
        state['skills'].pop(name, None)
        attempt = state['pending'][name] = dict(id=old_id, target=expected)
        if transfer:
            # 仅保存摘要。即使响应丢失后项目解绑，也不能把原接管降为普通查回。
            attempt['transfer'] = transfer.digest
        save_skill_receipts(client, path, state)
        phase = '导入结果未知'
        try:
            result = client('skill', 'import', '--file', str(archive), '--on-conflict',
                            'overwrite' if old_id else 'fail')
            phase = '导入结果未知，返回对象未确认'
            published = result.get('skill') or result
            require(published.get('name') == name and published.get('id')
                    and (not old_id or published['id'] == old_id)
                    and published.get('workspace_id', client.workspace) == client.workspace, '导入身份有误')
            phase = '导入已返回，回读清单未确认'
            if not old_id:
                attempt['id'] = published['id']
                save_skill_receipts(client, path, state)
            receipt, remote = read_package(client, published)
            require(remote == contents and receipt['manifest'] == expected and receipt['version'] == change.version,
                    '回读清单不符')
            if transfer:
                phase = '接管复核未确认'
                transfer.verify(receipt)
            phase = '内容已确认，保存回执失败'
            del state['pending'][name]
            state['skills'][name] = receipt
            save_skill_receipts(client, path, state)
        except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError):
            raise CommandError(f'{name} {phase}（目标 {expected[:12]}），停止后续写入。'
                               '请在原工作区重开 apply 查回，勿重发或自动回退') from None
    print(f'工作区 Skill  {action_line(change.action, name + " · " + change.version_label())}')
    return receipt


def apply_skills(client, changes, sources, path, state, *, transfer=None):
    """批次写前核对所有输入，逐包留证。只把已核实的 ID 交给绑定步骤。"""
    scope = changes.get(SCOPE)
    if scope and scope.selected and scope.action == '升级' and SCOPE not in state['pending']:
        # 确认后的首次查询就可能中断。先固定所选对象，不签发成功证明或导入意图。
        plan = scope.package_plan
        require(plan and plan.before and (client.server, client.workspace) == (plan.server, plan.workspace)
                and scope.current and scope.current['id'] == plan.before['id'],
                f'{SCOPE} 原对象或工作区已变化，请重新预览')
        prior = state['skills'].get(SCOPE)
        if not isinstance(prior, dict) or not prior.get('id'):
            state['skills'][SCOPE] = {'id': plan.before['id']}
            save_skill_receipts(client, path, state)
        else:
            require(prior['id'] == plan.before['id'], f'{SCOPE} 原对象已变化，请重新预览')
    rows = client('skill', 'list')
    prepared = {}
    for name, change in changes.items():
        plan = change.package_plan
        pending = state['pending'].get(name, {})
        if 'transfer' in pending:
            require(transfer and transfer.digest == pending['transfer'],
                    '原接管条件已变化，保留待查记录，勿重发')
        require(plan and change.action != '受阻' and not change.full_only, f'工作区 Skill 未核实：{name}')
        contents = local_package(change, sources[name])
        require(manifest(contents) == plan.target, f'{name} 在确认后发生变化，请重新预览')
        recheck_skill(client, change, rows, path, state)
        if change.selected and change.action != '查回':
            prepared[name] = contents
        else:
            require(plan.before and plan.before['manifest'] == plan.target, f'{name} 与待绑定包不符，请先核对升级')
    confirmed = {name: change.package_plan.before for name, change in changes.items() if not change.selected}
    for name, contents in prepared.items():
        change = changes[name]
        if change.current:
            recheck_skill(client, change, rows, path, state)
        confirmed[name] = import_skill(client, change, contents, path, state, transfer)

    # 本批其他导入可能使预检快照失效。所有写入完成后再查回，且不依赖是否选了 Agent。
    recoveries = [c for c in changes.values() if c.action == '查回']
    if recoveries:
        rows = client('skill', 'list')
        for change in recoveries:
            name = change.key
            receipt = recheck_skill(client, change, rows, path, state)
            if transfer:
                transfer.verify(receipt)
            del state['pending'][name]
            state['skills'][name] = confirmed[name] = receipt
            save_skill_receipts(client, path, state)
            print(f'工作区 Skill  查回  {name} · 已补回执，未重发')
    return confirmed


def binding_ids(client, dependencies, confirmed, path, state):
    if not dependencies:
        return {}
    rows = client('skill', 'list')
    for name in sorted(dependencies):
        receipt = confirmed[name]
        try:
            row = catalog_skill(client, rows, name)
            require(row and read_package(client, row)[0] == receipt, '绑定前包已变化')
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
            # 前面确认过的包也可能在本批其他写入期间漂移，不能再凭旧时间戳放行。
            state['skills'].pop(name, None)
            state['pending'][name] = dict(id=receipt['id'], target=receipt['manifest'])
            save_skill_receipts(client, path, state)
            raise CommandError(f'{name} 在绑定前未能确认，停止后续写入，请查回原对象') from None
    # 旧回执只在实际需要绑定且再次核实后补全。预览、取消和无变化重跑不落盘。
    if any(state['skills'].get(name) != confirmed[name] for name in dependencies):
        state['skills'].update({name: confirmed[name] for name in dependencies})
        save_skill_receipts(client, path, state)
    return {name: confirmed[name]['id'] for name in dependencies}
