"""通过原生 CLI 装配工作区工程 Squad。"""
import re
from uuid import UUID

from lib.cli import CommandError, select
from lib.config import CONFIG, load_json

KEY_MARKER = re.compile(r'\[workbench squad key: ([a-z0-9-]+)\]')
VERSION_MARKER = re.compile(r'\[workbench squad version: ([1-9][0-9]*)\]')


def squad_identity(row):
    lines = (row.get('description') or '').strip().splitlines()
    version = VERSION_MARKER.fullmatch(lines[-1]) if lines else None
    if version:
        lines.pop()
    key = KEY_MARKER.fullmatch(lines[-1]) if lines else None
    return (key[1] if key else None, int(version[1]) if key and version else None)


def resolve_squad(client, definition):
    rows = client('squad', 'list')
    key, name, pinned_id = (definition[field] for field in ('key', 'name', 'id'))
    keyed = [row for row in rows if squad_identity(row)[0] == key]
    named = [row for row in rows if row['name'].casefold() == name.casefold()]
    pinned = [row for row in rows if row['id'] == pinned_id]
    if len(keyed) > 1 or len(named) > 1:
        raise CommandError(f'工作区中有重复的 Squad key 或名称：{key} · {name}')
    if pinned_id and not pinned:
        raise CommandError(f'当前工作区找不到声明的 Squad：{name}')
    candidates = pinned or keyed or named
    if not candidates:
        return None
    current = candidates[0]
    current_key, _ = squad_identity(current)
    if (any(row['id'] != current['id'] for row in (*keyed, *named))
            or current_key not in (None, key) or current['workspace_id'] != client.workspace
            or current.get('archived_at')):
        raise CommandError(f'Squad 的 key、UUID、名称或工作区冲突：{key} · {name}')
    return current


def squad_members(client, squad_id):
    rows = client('squad', 'member', 'list', squad_id)
    if any(row['squad_id'] != squad_id for row in rows):
        raise CommandError('Squad 成员读回的归属不一致')
    members = {(row['member_type'], row['member_id']): row['role'] for row in rows}
    if len(members) != len(rows):
        raise CommandError('Squad 成员读回存在重复身份')
    return members


def plan_fields(client):
    changes = []
    kit = CONFIG.parents[3]
    skill = kit / load_json(CONFIG / 'workspace-skills.json')['feipi-multica-operations']
    definition = load_json(skill / 'assets/engineering-fields.json')
    properties = client('property', 'list', '--include-archived')
    for field in definition['fields'].values():
        name = field['name']
        matches = [item for item in properties if item['name'].casefold() == name.casefold()]
        if matches:
            item = select(matches, name, ('name',), '工单字段')
            if item.get('archived') or item.get('archived_at') or item['type'] != field['type']:
                raise CommandError(f'工单字段冲突：{name}')
            if item.get('description') == field['description']:
                continue
            changes.append((field, item))
        else:
            changes.append((field, None))
    return changes


def apply_fields(client, expected=None):
    changes = plan_fields(client)
    if expected is not None and changes != expected:
        raise CommandError('工程字段在确认后发生变化，请重新盘点')
    for field, item in changes:
        name = field['name']
        if item:
            saved = client('property', 'update', item['id'], '--description', field['description'])
            action = '更新'
        else:
            saved = client('property', 'create', '--name', name, '--type', field['type'],
                           '--description', field['description'])
            action = '创建'
        if any(saved.get(key) != field[key] for key in ('name', 'type', 'description')):
            raise CommandError(f'工单字段{action}结果与声明不符：{name}')
        print(f'工单字段已{action}：{name}')


def apply_squad(client, agents, definition, current):
    name, key, version = (definition[field] for field in ('name', 'key', 'version'))
    leader = agents[definition['leader']]
    desired_members = {('agent', agents[role]): value for role, value in definition['members'].items()}
    if len(desired_members) != len(definition['members']):
        raise CommandError(f'Squad {key} 的角色解析到了相同的 Agent')
    description = f'{definition["description"]}\n\n[workbench squad key: {key}]'
    desired = {'name': name, 'description': f'{description}\n[workbench squad version: {version}]',
               'instructions': definition['instructions'], 'handoff_mode': definition['handoff_mode']}
    created = current is None
    if created:
        current = client('squad', 'create', '--name', name, '--description', description, '--leader', leader)
    squad_id = str(UUID(current['id']))
    if current['workspace_id'] != client.workspace:
        raise CommandError('Squad 创建回执的工作区不一致')

    changed = created
    if current['leader_id'] != leader:
        # 平台先把新负责人加入小队，随后才允许移除原负责人。
        client('squad', 'update', squad_id, '--leader', leader)
        changed = True
    members = squad_members(client, squad_id)
    for (member_type, member_id), role in desired_members.items():
        identity = (member_type, member_id)
        if identity not in members:
            client('squad', 'member', 'add', squad_id, '--member-id', member_id, '--type', member_type,
                   '--role', role)
            changed = True
        elif members[identity] != role:
            client('squad', 'member', 'set-role', squad_id, '--member-id', member_id,
                   '--member-type', member_type, '--role', role)
            changed = True
    for member_type, member_id in sorted(members.keys() - desired_members.keys()):
        client('squad', 'member', 'remove', squad_id, '--member-id', member_id, '--type', member_type, output=False)
        changed = True

    flags = [arg for field, value in desired.items() if current.get(field) != value
             for arg in ('--' + field.replace('_', '-'), value)]
    if flags:
        client('squad', 'update', squad_id, *flags)
        changed = True
    if changed:
        saved = client('squad', 'get', squad_id)
        if (saved['id'] != squad_id or saved['workspace_id'] != client.workspace or saved['leader_id'] != leader
                or any(saved.get(field) != value for field, value in desired.items())
                or squad_members(client, squad_id) != desired_members):
            raise CommandError(f'Squad {key} 的发布结果与声明不符')
