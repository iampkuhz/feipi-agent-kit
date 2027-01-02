from hashlib import sha256
from typing import Callable, NamedTuple
from uuid import UUID

from lib.agents import agent_flags, published_skills_match, skill_bindings
from lib.bindings import digest, require
from lib.cli import CommandError, select
from lib.config import AGENT_FIELDS, agent_configs, check_config
from lib.device import device_tag
from lib.plan import Change
from lib.release_reads import parallel
from lib.skills import (KIT, apply_skills, binding_ids, catalog_skill, local_package, plan_skill, read_package,
                        skill_receipts, skill_versions)


# 62760d89 的直派入口尚无版本标记。仅在原文和其余配置均可确认时原位升级。
OLD_INSTRUCTIONS = 'd963ab8dbe62045cd3dc4d1077f6ea2dd21d16dee473127e852082be31af984f'
OLD_DESCRIPTION = '独立工程交付，按需调用 Codex 原生子代理，直接对受派工单负责。'
OLD_WRITING = ('feitato-remove-ai-patterns', 'feipi-writing-refine-text')
PEER = 'feipi-multica-consult-peer'


def peer_entry(client, row):
    skills = row.get('skills')
    if skills is None and row.get('id'):
        skills = client('agent', 'skills', 'list', row['id'])
    return any(s.get('name') == PEER and s.get('enabled') is True for s in skills or [])


def check_target(client, runtime_id, provider):
    runtime = select(client('runtime', 'list'), runtime_id, ['id'], '本机 Runtime')
    require(runtime['workspace_id'] == client.workspace and runtime['provider'] == provider
            and runtime['status'] == 'online' and runtime['runtime_mode'] == 'local'
            and 'local-worktree-v1' in runtime['metadata']['capabilities'],
            f'需要当前工作区支持隔离工作树的在线本机 {provider} Runtime')
    workflow = client('workflow', 'get', 'default')
    steps = workflow['steps']
    require(workflow['is_default'] and workflow['workspace_id'] == client.workspace
            and {'todo', 'in_progress', 'done', 'blocked'} <= {s['status_key'] for s in steps}
            and all(s['handler']['type'] == 'none' for s in steps),
            '请核对 Default 的状态和处理人，不能在有自动接力的流程上直派')


def choose_name(client, name, runtime, *, paired=False):
    rows = client('agent', 'list', '--include-archived')
    if paired:
        # v4 尚未挂载第二意见包。保留同机同所有者改过名称的原入口，随后照常核验全字段与历史指纹。
        rt = select(client('runtime', 'list'), runtime, ['id'], '本机 Runtime')
        role = agent_configs(rt['provider'], directory='optional')['feitato']
        matches = [a for a in rows if a.get('runtime_id') == runtime and not a.get('archived_at')
                   and a.get('owner_id') == rt['owner_id']
                   and (a.get('description') in (role['description'], OLD_DESCRIPTION) or peer_entry(client, a))]
        require(len(matches) <= 1, '同一执行机有多个配对入口，请核对原对象')
        if matches:
            return matches[0]['name']
    if any(row['name'].casefold() == name.casefold() and
           (row.get('archived_at') or row.get('runtime_id') != runtime) for row in rows):
        name = f'{name} · {device_tag(runtime)}'
    if paired:
        return name
    try:
        answer = input(f'直派 Agent 名称（回车选 {name}，q 取消）：').strip()
    except (EOFError, KeyboardInterrupt):
        raise CommandError('已取消安装，未写入') from None
    require(answer.casefold() != 'q', '已取消安装，未写入')
    require(not answer.startswith('-'), '名称不能以短横线开头')
    return answer or name


def read_agent(client, fields, *, legacy=False, previous=()):
    name = fields['name']
    matches = [row for row in client('agent', 'list', '--include-archived')
               if row['name'].casefold() == name.casefold()]
    if not matches:
        return None
    existing = select(matches, name, ['name'], '同名 Agent')
    return inspect_agent(client, fields, existing, legacy=legacy, previous=previous)


def inspect_agent(client, fields, existing, *, legacy=False, previous=()):
    require(not existing.get('archived_at') and existing['workspace_id'] == client.workspace,
            '同名 Agent 已归档或归属不符，请另取名称')
    current = client('agent', 'get', existing['id'])
    require(current['workspace_id'] == client.workspace and current['id'] == existing['id']
            and not current.get('archived_at') and current.get('runtime_bound') is True
            and current.get('status') != 'disabled' and current.get('enabled', True)
            and not current['has_custom_env'] and not current['mcp_config_redacted']
            and not current['mcp_config'] and not current['runtime_config']
            and not current['disabled_runtime_skills'], '同名 Agent 状态或额外配置不同，请另取名称')
    diff = [key for key, value in fields.items() if current.get(key) != value]
    diff.extend(k for k in ('custom_args', 'thinking_level', 'service_tier') if k not in fields and current.get(k))
    if diff and isinstance(current.get('instructions'), str):
        fingerprint = sha256(current['instructions'].strip().encode()).hexdigest()
        if ((legacy and set(diff) == {'instructions', 'description'}
             and current.get('description') == OLD_DESCRIPTION and fingerprint == OLD_INSTRUCTIONS)
                or (diff == ['instructions'] and fingerprint in previous)):
            diff = []
    require(not diff, '同名 Agent 配置不同，请另取名称。差异字段：' + '、'.join(diff))
    if current.get('skills') is None:
        current['skills'] = client('agent', 'skills', 'list', current['id']) or []
    return {**current, 'skills': skill_bindings(current)}


def missing_bindings(agent, names, known):
    attached = (agent or {}).get('skills') or []
    enabled = {s['name'] for s in attached}
    require(len(enabled) == len(attached) and all(
        s['enabled'] is True and s['name'] in known and s['id'] == known[s['name']] for s in attached),
        '同名 Agent 有额外、停用、重复或来源不同的 Skill，请另取名称')
    return [name for name in names if name not in enabled]


def receipt_matches(prior, current):
    if not isinstance(prior, dict):
        return False
    if prior.keys() == {'id', 'updated_at', 'version'}:
        return type(prior['version']) is int and all(current.get(k) == v for k, v in prior.items())
    # 仅含执行文件的旧包没有版本，须有完整清单，与实件逐项一致。
    return bool(prior.get('manifest')) and prior == current


def writing_receipt(client, name, prior):
    row = catalog_skill(client, client('skill', 'list'), name)
    require(row and isinstance(prior, dict) and row['id'] == prior.get('id'), '旧写作包缺少匹配的发布回执，保留原挂载')
    receipt, _ = read_package(client, row)
    require(receipt_matches(prior, receipt), '旧写作包已变化，保留原挂载')
    return receipt


def matches_legacy_feitato_package(change, source):
    metadata = {'agents/openai.yaml', 'LICENSE-KIT.txt', 'THIRD-PARTY-NOTICES'}
    local = local_package(change, source)
    return (metadata <= local.keys() and
            digest({k: v for k, v in local.items() if k not in metadata}) == change.package_plan.before['manifest'])


def only_notice_changed(client, change, source):
    # 必须先通过同版本来源核验。旧版权说明保留到常规全量升级，不在直派安装时覆盖。
    if change.action != '同版更新':
        return False
    receipt, remote = read_package(client, change.current)
    local = local_package(change, source)
    key = 'THIRD-PARTY-NOTICES'
    if receipt != change.package_plan.before or key not in remote or key not in local:
        return False
    return remote == {**local, key: remote[key]}


def plan_packages(client, names, state, standard):
    sources = {}
    for name in names:
        source = standard.get(name) or (KIT / 'skills' / 'feitato' / name).resolve()
        require((KIT / 'skills') in source.parents and source.name == name
                and (source / 'SKILL.md').is_file(), f'无法定位直派 Skill：{name}')
        sources[name] = source
    versions = skill_versions(sources)
    rows = client('skill', 'list')

    def inspect(name):
        change = Change(name, name, versions[name])
        plan_skill(client, rows, change, sources[name], state, read_contents=True)
        plan = change.package_plan
        if change.action in ('新建', '查回'):
            change.selected = True
        elif plan.before['manifest'] != plan.target:
            prior = state['skills'].get(name)
            if (name in standard and change.action == '升级' and change.installed
                    and receipt_matches(prior, plan.before)):
                change.selected = True
            else:
                require((name not in standard and matches_legacy_feitato_package(change, sources[name]))
                        or only_notice_changed(client, change, sources[name]),
                        f'{name} 的同名工作区包与本地不同，已保留原包，请核对来源')
        return change

    print(f'核对 {len(names)} 个工作区 Skill 的来源和内容…', flush=True)
    return sources, parallel(inspect, names)


class DirectInstall(NamedTuple):
    dependencies: set[str]
    recoveries: set[str]
    before_import: Callable[[], None]
    install: Callable[[dict], None]
    existing_lead: str | None


class DirectTarget(NamedTuple):
    fields: dict
    original: dict | None
    missing: list
    obsolete: tuple[str, dict] | None
    upgrade: bool

    def installed_fields(self):
        if not self.upgrade:
            return self.fields
        return {**self.fields, **{k: self.original[k] for k in ('description', 'instructions')}}

    def check(self, client):
        if self.obsolete:
            writing_receipt(client, *self.obsolete)
        current = read_agent(client, self.installed_fields())
        require(current == self.original, 'Agent 在确认后已变化，请重新预览')

    def apply(self, client, ids):
        fields = self.fields
        self.check(client)
        if self.original:
            agent_id = self.original['id']
        else:
            created = client('agent', 'create', *agent_flags(fields, None, fields['runtime_id']),
                             '--description', fields['description'])
            agent_id = str(UUID(created['id']))
            saved = read_agent(client, fields)
            require(saved and saved['id'] == agent_id and not saved.get('skills'),
                    '新建 Agent 回读不符，请查回原对象')
        if self.obsolete:
            # 桌面版 CLI 0.15 只有 add 和 set。仅对已核对的旧挂载整组替换，避免中间出现两份写作包。
            retained = [uid for name, uid in ids.items() if name not in self.missing]
            require(published_skills_match(self.original, [*retained, self.obsolete[1]['id']]),
                    '旧版挂载与确认范围不符，保留原挂载')
            client('agent', 'skills', 'set', agent_id, '--skill-ids=' + ','.join(ids.values()), output=False)
        elif self.missing:
            client('agent', 'skills', 'add', agent_id,
                   '--skill-ids', ','.join(ids[name] for name in self.missing), output=False)
        if self.upgrade:
            saved = read_agent(client, self.installed_fields())
            require(saved and saved['id'] == agent_id and published_skills_match(saved, ids.values()),
                    '旧版挂载未核实，保留原指令')
            description = (['--description', fields['description']]
                           if saved['description'] != fields['description'] else [])
            client('agent', 'update', agent_id, *description, '--instructions', fields['instructions'])
        saved = read_agent(client, fields)
        require(saved and saved['id'] == agent_id and published_skills_match(saved, ids.values())
                and not missing_bindings(saved, list(ids), ids), 'Feitato 挂载回读不符，请查回原对象')
        print(f"已核对 {fields['name']} 和 {len(ids)} 个 Skill。")


def role_fields(role, runtime):
    return {**{key: value for key, value in role.items()
               if key in AGENT_FIELDS or key in ('instructions', 'permission_mode')}, 'runtime_id': runtime}


def direct_target(client, role, runtime, reserved, known, receipts, *, paired=False):
    check_target(client, runtime, role['provider'])
    role['name'] = choose_name(client, role['name'], runtime, paired=paired)
    require(role['name'].casefold() not in reserved, '该名称已为常规角色保留或已选用，请另取直派名称')
    reserved.add(role['name'].casefold())
    fields = role_fields(role, runtime)
    original = read_agent(client, fields, legacy=role['provider'] == 'codex',
                          previous=role.get('previous_instructions', {}).values())
    if paired and original:
        rt = select(client('runtime', 'list'), runtime, ['id'], '本机 Runtime')
        require(original['owner_id'] == rt['owner_id'] and original['visibility'] == 'private'
                and not original.get('invocation_targets'), '旧入口的所有者或权限范围不符')
    upgrade = bool(original and original['instructions'] != role['instructions'])
    names = role['workspace_skills']
    obsolete = None
    if upgrade and original['description'] == OLD_DESCRIPTION:
        old = [s['name'] for s in original['skills'] if s['name'] in OLD_WRITING]
        require(len(old) <= 1, '检测到多个旧写作包，保留原挂载')
        if old:
            receipt = writing_receipt(client, old[0], receipts.get(old[0]))
            obsolete = old[0], receipt
            known = {**known, old[0]: receipt['id']}
    missing = missing_bindings(original, names, known)
    action = '升级原指令' if upgrade else '复用' if original else '新建'
    print(f"直派 Feitato · {action} {role['name']} · 私有 · {role['provider']} / {role['model']} "
          f"· 并发 {role['max_concurrent_tasks']}")
    if obsolete:
        require('feipi-writing-compose-text' in names, '缺少旧写作包的替代挂载')
        print(f"核对原挂载后整组设置此 Agent 的 Skill，用新写作包替换 {obsolete[0]}。请勿同时编辑。")
    if missing:
        print(f"待挂载 {len(missing)} 个 Skill：" + '、'.join(missing))
    return DirectTarget(fields, original, missing, obsolete, upgrade)


def prepare_feitato(client, runtimes, snapshot, standard, managed_roles, path, state, skill_refs, *, paired=False):
    roles = {kind: agent_configs(kind, directory='optional')['feitato'] for kind in runtimes}
    names = next(iter(roles.values()))['workspace_skills']
    require(all(role['permission_mode'] == 'private' and role['inherit_runtime_skills']
                and role['workspace_skills'] == names and not role['forbidden'] for role in roles.values()),
            '直派只支持私有 Agent、同一组工作区 Skill 和继承本机 Skill')
    direct_path, direct_state = skill_receipts(client)
    separate = direct_path != path
    if separate:
        path, state = direct_path, direct_state
    else:
        require(direct_state == state, '直派执行机的 Skill 回执已变化')
    reserved = {r['name'].casefold() for r in managed_roles.values()}
    sources, plans = plan_packages(client, names, state, standard)
    changes = {p.key: p for p in plans if p.selected}
    confirmed = {p.key: p.package_plan.before for p in plans if not p.selected}
    known = {p.key: p.current['id'] for p in plans if p.current}
    targets = [direct_target(client, role, runtimes[kind], reserved, known, state['skills'], paired=paired)
               for kind, role in roles.items()]
    imports = {}
    for key, change in changes.items():
        if key in skill_refs:
            require(skill_refs[key].package_plan == change.package_plan, f'{key} 的发布计划已变化')
            # 共用远端导入，同一个包在不同连接的待查回执仍须逐份核销。
            if not separate or change.action != '查回':
                continue
        require(change.action != '升级', f'请在工作区 Skill 组显式选择升级依赖 {key}')
        print(f'工作区 Skill  {change.action}  {key} · v{change.version}')
        imports[key] = change
    legacy = [n for n, receipt in confirmed.items() if receipt['version'] is None]
    if legacy:
        print('保留仅含执行文件的同内容旧包：' + '、'.join(legacy))
    if not changes and not any(t.missing or t.upgrade or not t.original for t in targets):
        print(f'已就绪，{len(names)} 个 Skill 均已挂载，无需写入。')
        return

    def recheck():
        check_config(snapshot)
        for kind, runtime in runtimes.items():
            check_target(client, runtime, kind)
        for target in targets:
            target.check(client)

    def before_import():
        recheck()
        require(skill_receipts(client) == (path, state), 'Skill 回执已变化，请重新预览')
        for plan in plans:
            if not plan.selected:
                require(digest(local_package(plan, sources[plan.key])) == plan.package_plan.target,
                        f'{plan.key} 的本地包已变化，请重新预览')

    def install(imported):
        require(skill_receipts(client) == (path, state), 'Skill 回执已变化，请重新预览')
        if imports:
            confirmed.update(apply_skills(client, imports, sources, path, state))
        ids = binding_ids(client, names, {**confirmed, **imported}, path, state)
        recheck()
        for target in targets:
            target.apply(client, ids)

    recoveries = {key for key, change in imports.items() if change.action == '查回'}
    lead = next(((target.original or {}).get('id') for kind, target in zip(roles, targets) if kind == 'codex'), None)
    return DirectInstall(set(names), recoveries, before_import, install, lead)
