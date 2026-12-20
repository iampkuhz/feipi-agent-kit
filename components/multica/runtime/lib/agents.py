"""Agent 身份解析及已声明的能力绑定。"""
import json
import os
import re
from uuid import UUID

from lib.cli import CommandError, select
from lib.config import AGENT_FIELDS, MAINTAINER, concurrency_problem, maintainer_limit
from lib.terminal import action_line

SKILL_ROOTS = {'provider', 'universal', 'plugin'}


AGENT_MARKER = re.compile(r'\[workbench agent key: ([a-z0-9-]+)(?: version: ([1-9][0-9]*))?\]')


def agent_identity(row):
    lines = (row.get('description') or '').rstrip().splitlines()
    marker = AGENT_MARKER.fullmatch(lines[-1]) if lines else None
    return (marker[1], int(marker[2]) if marker[2] else None) if marker else (None, None)


def description_with_release(desired, current, key, version=None):
    existing = (current or {}).get('description') or ''
    if current and agent_identity(current)[0]:
        existing = existing.rstrip().rpartition('\n')[0].rstrip()
    description = desired.get('description', existing).rstrip()
    suffix = f' version: {version}' if version is not None else ''
    return f'{description}\n\n[workbench agent key: {key}{suffix}]'.lstrip('\n')


def resolve_agent(client, rows, key, desired):
    name = desired['name']
    named = [row for row in rows if row['name'].casefold() == name.casefold()]
    managed = [row for row in rows if agent_identity(row)[0] == key]
    if len(named) > 1 or len(managed) > 1:
        raise CommandError(f'工作区存在多个同名或同角色键 Agent：{name}')
    matches = managed or named
    if not matches:
        return None
    current = matches[0]
    if (current.get('workspace_id') != client.workspace or agent_identity(current)[0] not in (None, key)
            or any(row['id'] != current['id'] for row in named)):
        raise CommandError(f'Agent 的名称、角色键或工作区冲突：{name}')
    return current


def recheck_agents(client, roles, changes):
    rows = client('agent', 'list', '--include-archived')
    for change in changes:
        current = resolve_agent(client, rows, change.key, roles[change.key])
        fields = ('id', 'name', 'runtime_id', 'archived_at', 'updated_at', 'description', 'max_concurrent_tasks')
        if any((current or {}).get(field) != (change.current or {}).get(field) for field in fields):
            raise CommandError(f'Agent 在确认后发生变化，请重新运行 apply：{change.name}')


def named_ids(rows, names, label):
    if any(not isinstance(name, str) or not name for name in names):
        raise CommandError(f'{label}须使用非空名称')
    ids = [select(rows, name, ('name', 'id'), label)['id'] for name in names]
    if len(ids) != len(set(ids)):
        raise CommandError(f'{label}列表存在重复项')
    return ids


def encoded(value):
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def agent_flags(desired, current, runtime=None):
    fields = {key: value for key, value in desired.items() if key in AGENT_FIELDS or key == 'instructions'}
    fields.pop('description', None)
    if runtime is not None:
        fields['runtime_id'] = runtime
    flags = []
    for key, value in fields.items():
        if value != (current or {}).get(key):
            flags.extend(('--' + key.replace('_', '-'), encoded(value)))
    target_fields = {'public_to_members', 'public_to_workspace'}
    mode = desired.get('permission_mode')
    if mode not in (None, 'private', 'public_to') or (target_fields & desired.keys() and mode != 'public_to'):
        raise CommandError('调用范围要求 permission_mode 为 public_to')
    if mode:
        members = [str(UUID(member)) for member in desired.get('public_to_members', [])]
        workspace = desired.get('public_to_workspace', False)
        if mode == 'public_to' and not (members or workspace):
            raise CommandError('public_to 需要至少一个调用范围')
        flags.extend(('--permission-mode', mode))
        if workspace:
            flags.append('--public-to-workspace')
        for member in members:
            flags.extend(('--public-to-member', member))
    return flags


def runtime_skill_changes(desired, current, runtime_id, runtime_skills):
    disable_inheritance = not desired['inherit_runtime_skills']
    forbidden = set(desired['forbidden'])
    provider = desired['provider']

    def identity(item):
        root, key, plugin = item.get('root'), item.get('key'), item.get('plugin', '')
        if (root not in SKILL_ROOTS or not isinstance(key, str) or not key or key.startswith('/')
                or '\\' in key or any(part in ('', '.', '..') for part in key.split('/'))
                or not isinstance(plugin, str)
                or (root == 'plugin' and (provider != 'claude' or not plugin))
                or (root != 'plugin' and plugin)):
            raise CommandError('本机 Skill 标识须使用有效的 root、相对 key 和适用的 plugin')
        return root, key, plugin

    wanted = {}
    for item in runtime_skills:
        name = item.get('name', '')
        if not disable_inheritance and name not in forbidden:
            continue
        root, key, plugin = identity(item)
        wanted[root, key, plugin] = name
        if provider == 'codex':
            # Multica inventory deduplicates equal keys across both Codex roots.
            other_root = 'universal' if root == 'provider' else 'provider'
            wanted[other_root, key, plugin] = name

    stored = {identity(item) for item in (current or {}).get('disabled_runtime_skills') or []
              if item.get('runtime_id') == runtime_id and item.get('provider') == provider}
    changed = wanted.keys() - stored if disable_inheritance else wanted.keys() ^ stored
    return [{'runtime_id': runtime_id, 'root': root, 'key': key, 'plugin': plugin,
             'name': wanted.get((root, key, plugin), ''), 'enabled': (root, key, plugin) in stored}
            for root, key, plugin in sorted(changed)]


def environment(desired):
    if 'environment' not in desired:
        return None
    values = {}
    for key, reference in desired['environment'].items():
        if (not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', key) or not isinstance(reference, str)
                or not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', reference)):
            raise CommandError('环境变量须声明为目标变量名到本机环境变量名的映射')
        if reference not in os.environ or os.environ[reference] == '****':
            raise CommandError(f'未提供环境变量引用：{reference}')
        values[key] = os.environ[reference]
    return values


def skill_bindings(row):
    """角色只持有挂载关系。平台随包同步的描述由包的实际文件校验。"""
    attached = row.get('skills')
    if attached is None:
        return None
    return sorted(({k: v for k, v in item.items() if k != 'description'} for item in attached),
                  key=lambda item: item['id'])


def skill_bindings_match(attached, desired_ids):
    return ({skill['id'] for skill in attached} == set(desired_ids)
            and all(skill.get('enabled') is not False for skill in attached))


def published_skills_match(row, expected):
    # 发布回执必须明确显示每个绑定已启用。缺证据时停止，不借此重写绑定。
    attached = row.get('skills', [])
    return (isinstance(attached, list) and len(attached) == len(expected) == len(set(expected))
            and all(isinstance(s, dict) and isinstance(s.get('id'), str) and s.get('enabled') is True
                    for s in attached)
            and {s.get('id') for s in attached} == set(expected))


def agent_targets(client, changes, rebind):
    overrides = {}
    for key in rebind:
        change = changes[key]
        overrides[key] = client.choose_runtime(agent=change.name, current=change.current.get('runtime_id'))
    new_target = client.choose_runtime() if any(change.current is None for change in changes.values()) else None
    return {key: overrides.get(key, change.current.get('runtime_id') if change.current else new_target)
            for key, change in changes.items()}


def prepare_agents(client, roles, changes, rebind, targets):
    servers = client('workspace', 'mcp', 'list') if any(
        'mcp_servers' in roles[key] for key, change in changes.items() if change.selected) else []
    inventories = {}
    prepared = {}
    for key, change in changes.items():
        desired = roles[key]
        target = targets[key]
        current = change.current
        if key == MAINTAINER and current is not None:
            problem = concurrency_problem(current, maintainer_limit(desired))
            if problem:
                raise CommandError(problem + '，保留现场设置')
        if not target:
            raise CommandError(f'Agent {change.name} 缺少 Runtime 绑定，请先选择切换 Runtime')
        runtime = target if key in rebind or current is None else None
        agent_client = client.for_runtime(target)
        if target not in inventories:
            inventories[target] = agent_client.runtime_skills(target)
        inventory = inventories[target]
        if any(item.get('provider') != desired['provider'] or item.get('can_disable') is not True
               for item in inventory):
            raise CommandError(f'Runtime「{client.runtime_name(target)}」返回了无法按角色禁用的本机 Skill')
        policy = runtime_skill_changes(desired, current, target, inventory)
        if change.selected:
            # 声明并发是新建默认值。升级既有工程席和需求席时保留运行方覆盖。
            if current and (key.startswith('feitato-') or key == 'multica-requirements-manager'):
                desired = dict(desired)
                desired.pop('max_concurrent_tasks', None)
            flags = agent_flags(desired, current, runtime)
            mcp = named_ids(servers, desired['mcp_servers'], 'MCP server') if 'mcp_servers' in desired else None
            env = environment(desired)
        else:
            flags = ['--runtime-id', runtime] if runtime and runtime != current.get('runtime_id') else []
            mcp = env = None
        prepared[key] = (agent_client, flags, mcp, env, policy)
    return prepared


def apply_agents(client, roles, changes, rebind, prepared, skills, targets):
    applied = {}
    messages = []
    expected_skills = {}
    for key, change in changes.items():
        desired, existing = roles[key], change.current
        agent_client, flags, mcp_ids, env, policy = prepared[key]
        if existing:
            agent_id = existing['id']
            if flags:
                agent_client('agent', 'update', agent_id, *flags, output=False)
        else:
            agent_id = str(UUID(agent_client('agent', 'create', *flags, '--description',
                                             description_with_release(desired, None, key))['id']))

        if change.selected:
            skill_ids = [skills[name] for name in desired['workspace_skills']]
            expected_skills[key] = skill_ids
            attached = (existing or {}).get('skills')
            if attached is None:
                attached = agent_client('agent', 'skills', 'list', agent_id)
            if not skill_bindings_match(attached, skill_ids):
                agent_client('agent', 'skills', 'set', agent_id, f'--skill-ids={",".join(skill_ids)}', output=False)
                if not skill_bindings_match(agent_client('agent', 'skills', 'list', agent_id), skill_ids):
                    raise CommandError(f'{change.name} 的工作区 Skill 绑定读回不一致')
        if mcp_ids is not None:
            attached = {row['id']: row for row in agent_client('agent', 'mcp', 'list', agent_id)}
            for mcp_id in mcp_ids:
                if mcp_id not in attached:
                    agent_client('agent', 'mcp', 'add', agent_id, mcp_id, output=False)
                elif attached[mcp_id].get('enabled') is False:
                    agent_client('agent', 'mcp', 'enable', agent_id, mcp_id, output=False)
            for mcp_id in sorted(attached.keys() - set(mcp_ids)):
                agent_client('agent', 'mcp', 'remove', agent_id, mcp_id, output=False)
        for item in policy:
            agent_client.set_runtime_skill(agent_id, item)
        if env is not None:
            agent_client('agent', 'env', 'set', agent_id, '--custom-env-stdin', data=json.dumps(env), output=False)
        if existing and existing.get('archived_at'):
            agent_client('agent', 'restore', agent_id, output=False)
        if change.selected:
            description = description_with_release(desired, existing, key, change.version)
            agent_client('agent', 'update', agent_id, '--description', description, output=False)
            detail = f'{change.name} · {change.version_label()}'
            messages.append(f'Agent  {action_line(change.action, detail)}')
        if key in rebind and existing.get('runtime_id') != targets[key]:
            before = client.runtime_name(existing.get('runtime_id'))
            after = client.runtime_name(targets[key])
            detail = f'{change.name} · Runtime {before} → {after}'
            messages.append(f'Agent  {action_line("覆盖", detail)}')
        elif key in rebind:
            messages.append(f'本机技能策略已同步  {change.name} · 保留原 Runtime')
        applied[key] = agent_id
    if applied:
        saved = {row['id']: row for row in client('agent', 'list', '--include-archived')}
        for key, agent_id in applied.items():
            row = saved.get(agent_id, {})
            change = changes[key]
            if (row.get('workspace_id') != client.workspace or row.get('runtime_id') != targets[key]
                    or row.get('archived_at') or row.get('enabled', True) is not True
                    or row.get('status') == 'disabled' or row.get('runtime_bound') is False
                    or (change.current and (key.startswith('feitato-') or key == 'multica-requirements-manager')
                        and row.get('max_concurrent_tasks') != change.current.get('max_concurrent_tasks'))
                    or (key == MAINTAINER and concurrency_problem(row, maintainer_limit(roles[key])))
                    or (change.selected and agent_identity(row) != (key, change.version))):
                raise CommandError(f'Agent 发布读回与计划不符：{change.name}')
            if change.selected and not published_skills_match(row, expected_skills[key]):
                raise CommandError(f'Agent 发布读回的 Skill 绑定或启用状态不符：{change.name}')
    for message in messages:
        print(message)
    return applied
