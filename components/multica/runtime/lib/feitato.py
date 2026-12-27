from typing import Callable, NamedTuple
from uuid import UUID

from lib.agents import agent_flags, published_skills_match
from lib.bindings import digest, require
from lib.cli import CommandError, select
from lib.config import AGENT_FIELDS, agent_configs, check_config
from lib.device import device_tag
from lib.plan import Change
from lib.release_reads import parallel
from lib.skills import KIT, apply_skills, binding_ids, local_package, plan_skill, skill_receipts, skill_versions


def check_target(client, runtime_id):
    runtime = select(client('runtime', 'list'), runtime_id, ['id'], '本机 Runtime')
    require(runtime['workspace_id'] == client.workspace and runtime['provider'] == 'codex'
            and runtime['status'] == 'online' and runtime['runtime_mode'] == 'local'
            and 'local-worktree-v1' in runtime['metadata']['capabilities'],
            '需要当前工作区支持隔离工作树的在线本机 Codex Runtime')
    workflow = client('workflow', 'get', 'default')
    steps = workflow['steps']
    require(workflow['is_default'] and workflow['workspace_id'] == client.workspace
            and {'todo', 'in_progress', 'done', 'blocked'} <= {s['status_key'] for s in steps}
            and all(s['handler']['type'] == 'none' for s in steps),
            '请核对 Default 的状态和处理人，不能在有自动接力的流程上直派')


def choose_name(client, name, runtime):
    rows = client('agent', 'list', '--include-archived')
    if any(row['name'].casefold() == name.casefold() and
           (row.get('archived_at') or row.get('runtime_id') != runtime) for row in rows):
        name = f'{name} · {device_tag(runtime)}'
    try:
        answer = input(f'直派 Agent 名称（回车选 {name}，q 取消）：').strip()
    except (EOFError, KeyboardInterrupt):
        raise CommandError('已取消安装，未写入') from None
    require(answer.casefold() != 'q', '已取消安装，未写入')
    require(not answer.startswith('-'), '名称不能以短横线开头')
    return answer or name


def read_agent(client, fields):
    name = fields['name']
    matches = [row for row in client('agent', 'list', '--include-archived')
               if row['name'].casefold() == name.casefold()]
    if not matches:
        return None
    existing = select(matches, name, ['name'], '同名 Agent')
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
    require(not diff, '同名 Agent 配置不同，请另取名称。差异字段：' + '、'.join(diff))
    if current.get('skills') is None:
        current['skills'] = client('agent', 'skills', 'list', current['id']) or []
    return current


def missing_bindings(agent, names, known):
    attached = (agent or {}).get('skills') or []
    enabled = {s['name'] for s in attached}
    require(len(enabled) == len(attached) and all(
        s['enabled'] is True and s['name'] in known and s['id'] == known[s['name']] for s in attached),
        '同名 Agent 有额外、停用、重复或来源不同的 Skill，请另取名称')
    return [name for name in names if name not in enabled]


def matches_legacy_feitato_package(change, source):
    metadata = {'agents/openai.yaml', 'LICENSE-KIT.txt', 'THIRD-PARTY-NOTICES'}
    local = local_package(change, source)
    return (metadata <= local.keys() and
            digest({k: v for k, v in local.items() if k not in metadata}) == change.package_plan.before['manifest'])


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
        plan_skill(client, rows, change, sources[name], {'skills': {}, 'pending': state['pending']}, False)
        plan = change.package_plan
        if change.action in ('新建', '查回'):
            change.selected = True
        elif plan.before['manifest'] != plan.target:
            require(name not in standard and matches_legacy_feitato_package(change, sources[name]),
                    f'{name} 的同名工作区包与本地不同，已保留原包，请核对来源')
        return change

    print(f'核对 {len(names)} 个工作区 Skill 的来源和内容…', flush=True)
    return sources, parallel(inspect, names)


class DirectInstall(NamedTuple):
    dependencies: set[str]
    recoveries: set[str]
    before_import: Callable[[], None]
    install: Callable[[dict], None]


def prepare_feitato(client, runtime, snapshot, standard, managed_roles, path, state, skill_refs):
    role = agent_configs('codex', directory='optional')['feitato']
    require(role['permission_mode'] == 'private' and role['inherit_runtime_skills']
            and not role['forbidden'], '直派只支持私有 Agent 和继承本机 Skill')
    check_target(client, runtime)
    role['name'] = choose_name(client, role['name'], runtime)
    require(role['name'].casefold() not in {r['name'].casefold() for r in managed_roles.values()},
            '该名称已为常规角色保留，请另取直派名称')
    fields = {key: value for key, value in role.items()
              if key in AGENT_FIELDS or key in ('instructions', 'permission_mode')}
    fields['runtime_id'] = runtime
    names = role['workspace_skills']
    original = read_agent(client, fields)
    direct_path, direct_state = skill_receipts(client)
    separate = direct_path != path
    if separate:
        path, state = direct_path, direct_state
    else:
        require(direct_state == state, '直派执行机的 Skill 回执已变化')
    sources, plans = plan_packages(client, names, state, standard)
    changes = {p.key: p for p in plans if p.selected}
    confirmed = {p.key: p.package_plan.before for p in plans if not p.selected}
    known = {p.key: p.current['id'] for p in plans if p.current}
    missing = missing_bindings(original, names, known)
    print(f"直派 Feitato · {'复用' if original else '新建'} {role['name']} · 私有 · {role['model']} "
          f"· {role['thinking_level']} · {role['service_tier']} · 并发 {role['max_concurrent_tasks']}")
    imports = {}
    for key, change in changes.items():
        if key in skill_refs:
            require(skill_refs[key].package_plan == change.package_plan, f'{key} 的发布计划已变化')
            # 共用远端导入，同一个包在不同连接的待查回执仍须逐份核销。
            if not separate or change.action != '查回':
                continue
        print(f'工作区 Skill  {change.action}  {key} · v{change.version}')
        imports[key] = change
    legacy = [n for n, receipt in confirmed.items() if receipt['version'] is None]
    if legacy:
        print('保留仅含执行文件的同内容旧包：' + '、'.join(legacy))
    if not changes and not missing and original:
        print(f'已就绪，{len(names)} 个 Skill 均已挂载，无需写入。')
        return
    print(f"待挂载 {len(missing)} 个 Skill：" + '、'.join(missing))

    def recheck():
        check_config(snapshot)
        check_target(client, runtime)
        require(read_agent(client, fields) == original, 'Agent 在确认后已变化，请重新预览')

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
        if original:
            agent_id = original['id']
        else:
            created = client('agent', 'create', *agent_flags(role, None, runtime),
                             '--description', role['description'])
            agent_id = str(UUID(created['id']))
            saved = read_agent(client, fields)
            require(saved and saved['id'] == agent_id and not saved.get('skills'),
                    '新建 Agent 回读不符，请查回原对象')
        if missing:
            client('agent', 'skills', 'add', agent_id,
                   '--skill-ids', ','.join(ids[name] for name in missing), output=False)
        saved = read_agent(client, fields)
        require(saved and saved['id'] == agent_id and published_skills_match(saved, ids.values())
                and not missing_bindings(saved, names, ids), 'Feitato 挂载回读不符，请查回原对象')
        print(f"已核对 {role['name']} 和 {len(names)} 个 Skill。可在 Default 项目直接指派。")

    recoveries = {key for key, change in imports.items() if change.action == '查回'}
    return DirectInstall(set(names), recoveries, before_import, install)
