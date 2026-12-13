"""Agent 身份解析及已声明的能力绑定。"""
import json
import os
import re
from uuid import UUID

from lib.cli import CommandError, select
from lib.config import AGENT_FIELDS

SKILL_ROOTS = {'provider', 'universal', 'plugin'}


def resolve_agents(client, roles):
    agents = client('agent', 'list', '--include-archived')
    found = {}
    for key, desired in roles.items():
        name = desired['name']
        matches = [row for row in agents if row['name'].casefold() == name.casefold()]
        row = select(matches, name, ('name',), 'Agent') if matches else None
        if row and (row.get('workspace_id') != client.workspace or row.get('runtime_id') != client.runtime['id']
                    or row.get('archived_at')):
            raise CommandError(f'{name} 未绑定到当前 runtime，或已归档')
        found[key] = row
    return found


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


def agent_flags(desired, current, runtime):
    fields = {key: value for key, value in desired.items() if key in AGENT_FIELDS or key == 'instructions'}
    if not current:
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


def runtime_skill_changes(client, desired, current, runtime_skills):
    disable_inheritance = desired.get('inherit_runtime_skills') is False
    if not disable_inheritance and 'disabled_runtime_skills' not in desired:
        return []
    runtime = client.runtime
    if runtime.get('runtime_mode') != 'local' or runtime.get('provider') not in ('codex', 'claude'):
        raise CommandError('本机 Skill 控制要求本地 Codex 或 Claude runtime')
    client.admin_token()

    def identity(item):
        root, key, plugin = item.get('root'), item.get('key'), item.get('plugin', '')
        if (root not in SKILL_ROOTS or not isinstance(key, str) or not key or key.startswith('/')
                or '\\' in key or any(part in ('', '.', '..') for part in key.split('/'))
                or not isinstance(plugin, str)
                or (root == 'plugin' and (runtime['provider'] != 'claude' or not plugin))
                or (root != 'plugin' and plugin)):
            raise CommandError('本机 Skill 标识须使用有效的 root、相对 key 和适用的 plugin')
        return root, key, plugin

    wanted = {identity(item): item.get('name', '') for item in desired.get('disabled_runtime_skills', [])}
    stored = {identity(item) for item in (current or {}).get('disabled_runtime_skills') or []
              if item.get('runtime_id') == runtime['id'] and item.get('provider') == runtime['provider']}
    if disable_inheritance:
        for item in runtime_skills:
            if item.get('provider') != runtime['provider'] or item.get('can_disable') is not True:
                raise CommandError('目标 runtime 返回了无法按角色禁用的本机 Skill')
            root, key, plugin = identity(item)
            name = item.get('name', '')
            wanted[root, key, plugin] = name
            if runtime['provider'] == 'codex':
                # Multica inventory deduplicates equal keys across both Codex roots.
                other_root = 'universal' if root == 'provider' else 'provider'
                wanted[other_root, key, plugin] = name
        changed = wanted.keys() - stored
    else:
        changed = wanted.keys() ^ stored
    return [{'runtime_id': runtime['id'], 'root': root, 'key': key, 'plugin': plugin,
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


def skill_bindings_match(attached, desired_ids):
    return ({skill['id'] for skill in attached} == set(desired_ids)
            and all(skill.get('enabled') is not False for skill in attached))


def apply_agents(client, roles, current, runtime_skills, skills):
    servers = client('workspace', 'mcp', 'list') if any('mcp_servers' in row for row in roles.values()) else []
    plan = []
    for key, desired in roles.items():
        existing = current[key]
        flags = agent_flags(desired, existing, client.runtime['id'])
        skill_ids = named_ids(skills, desired['workspace_skills'], 'Skill') if 'workspace_skills' in desired else None
        mcp_ids = named_ids(servers, desired['mcp_servers'], 'MCP server') if 'mcp_servers' in desired else None
        policy = runtime_skill_changes(client, desired, existing, runtime_skills)
        plan.append((key, desired['name'], existing, flags, skill_ids, mcp_ids, policy, environment(desired)))

    applied = {}
    for key, name, existing, flags, skill_ids, mcp_ids, policy, env in plan:
        changed = bool(flags or policy or env is not None)
        if existing:
            agent_id = existing['id']
            if flags:
                client('agent', 'update', agent_id, *flags, output=False)
        else:
            agent_id = str(UUID(client('agent', 'create', *flags)['id']))
        applied[key] = agent_id
        if skill_ids is not None:
            attached = (existing or {}).get('skills')
            if attached is None:
                attached = client('agent', 'skills', 'list', agent_id)
            if not skill_bindings_match(attached, skill_ids):
                client('agent', 'skills', 'set', agent_id, f'--skill-ids={",".join(skill_ids)}', output=False)
                attached = client('agent', 'skills', 'list', agent_id)
                if not skill_bindings_match(attached, skill_ids):
                    raise CommandError(f'{name} 的工作区 Skill 绑定读回不一致')
                changed = True
        if mcp_ids is not None:
            attached = {row['id']: row for row in client('agent', 'mcp', 'list', agent_id)}
            for mcp_id in mcp_ids:
                if mcp_id not in attached:
                    client('agent', 'mcp', 'add', agent_id, mcp_id, output=False)
                    changed = True
                elif attached[mcp_id].get('enabled') is False:
                    client('agent', 'mcp', 'enable', agent_id, mcp_id, output=False)
                    changed = True
            for mcp_id in sorted(attached.keys() - set(mcp_ids)):
                client('agent', 'mcp', 'remove', agent_id, mcp_id, output=False)
                changed = True
        for change in policy:
            client.set_runtime_skill(agent_id, change)
        if env is not None:
            client('agent', 'env', 'set', agent_id, '--custom-env-stdin', data=json.dumps(env), output=False)
        action = ('更新' if changed else '已同步') if existing else '创建'
        print(f'{key}：{action} {name}')
    return applied
