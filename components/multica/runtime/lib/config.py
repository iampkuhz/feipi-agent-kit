"""读取当前版本的声明，拒绝未知字段和错误类型。"""
import json
from pathlib import Path
import re
from uuid import UUID

from lib.cli import CommandError

CONFIG = Path(__file__).resolve().parents[1] / 'config'
AGENT_FIELDS = {
    'name': str,
    'description': str,
    'model': str,
    'thinking_level': str,
    'service_tier': str,
    'max_concurrent_tasks': int,
    'runtime_config': dict,
    'custom_args': list,
    'conversation_starters': list,
}
POLICY_FIELDS = {
    'provider': str, 'mcp_servers': list,
    'permission_mode': str, 'public_to_workspace': bool, 'public_to_members': list,
    'environment': dict,
}


def load_json(path):
    with path.open(encoding='utf-8') as source:
        return json.load(source)


def load_skill_policy(path):
    try:
        import tomllib
    except ImportError as error:
        raise CommandError('Multica Skill 配置需要 Python 3.11 或更新版本') from error

    role = path.parent.name
    with path.open('rb') as source:
        policy = tomllib.load(source)
    fields = {'inherit_runtime_skills': bool, 'disabled_runtime_skills': list,
              'allowed': dict, 'specialty': dict, 'forbidden': dict}
    if set(policy) != set(fields) or any(type(policy[key]) is not kind for key, kind in fields.items()):
        raise CommandError(f'{role} 的 skills.toml 字段或类型有误')

    groups = policy['forbidden'].values()
    if any(type(group) is not list for group in groups):
        raise CommandError(f'{role} 的 Skill 禁止组须使用数组')
    forbidden = [name for group in groups for name in group]
    allowed, specialty = policy['allowed'], policy['specialty']
    names = [*allowed, *specialty, *forbidden]
    if (any(not isinstance(name, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', name) for name in names)
            or len(set(names)) != len(names)
            or any(not isinstance(route, str) or not route.strip()
                   for route in (*allowed.values(), *specialty.values()))):
        raise CommandError(f'{role} 的 Skill 名称、调用场景或范围不一致')
    return {'workspace_skills': list(allowed), 'skill_routes': allowed, 'specialty_skills': specialty,
            'forbidden_skills': forbidden, 'inherit_runtime_skills': policy['inherit_runtime_skills'],
            'disabled_runtime_skills': policy['disabled_runtime_skills']}


def skill_instructions(data):
    return '\n'.join([
        '## 本角色 Skill 边界',
        '按以下场景显式加载工作区 Skill 的 SKILL.md。包内脚本、模板和参考文件从已加载包定位。',
        *(f'- `${name}` 用于{route}' for name, route in data['skill_routes'].items()),
        *([f'明确禁止使用：{", ".join(data["forbidden_skills"])}。'] if data['forbidden_skills'] else []),
        '只调用上述允许的 Skill。限制同样适用于后续依赖、同名本地副本、脚本直接进入及委派给其他 Agent。'
        '仓库、用户、系统和插件目录中发现的其他 Skill 不纳入任务。缺少允许入口或遇到未声明的依赖时，继续有依据的部分，再按职责交接。',
    ])


def agent_configs(provider):
    common = (CONFIG / 'collaboration.md').read_text(encoding='utf-8').strip()
    roles = {}
    for path in sorted((CONFIG / 'agents').glob('*/agent.json')):
        data = load_json(path)
        types = AGENT_FIELDS | POLICY_FIELDS
        invalid = [key for key, value in data.items()
                   if key not in types or (value is not None and type(value) is not types[key])]
        if invalid or not data.get('provider') or not data.get('name'):
            raise CommandError(f'Agent 声明无效：{path.parent.name}（{", ".join(invalid)}）')
        # Null leaves the platform default or the existing Agent value in effect.
        data = {key: value for key, value in data.items() if value is not None}
        if data['provider'] != provider:
            continue
        role = path.parent.name
        source = path.with_name('instructions.md').read_text(encoding='utf-8')
        instructions = re.sub(r'^<!-- kit-local: [^\n]* -->$', '', source, flags=re.MULTILINE).strip()
        if not instructions:
            raise CommandError(f'{role} 缺少角色指令')
        skills = load_skill_policy(path.with_name('skills.toml'))
        roles[role] = {**data, **skills,
                       'instructions': '\n\n'.join((skill_instructions(skills), instructions, common))}
    if not roles:
        raise CommandError(f'没有为 {provider} 声明 Agent')
    if len({item['name'].casefold() for item in roles.values()}) != len(roles):
        raise CommandError('Agent 声明名称重复')
    return roles


def squad_config(roles):
    path = CONFIG / 'squads' / 'engineering' / 'squad.json'
    definition = load_json(path)
    fields = {'key', 'id', 'name', 'description', 'version', 'leader', 'handoff_mode', 'members'}
    if (not isinstance(definition, dict) or set(definition) != fields
            or type(definition['version']) is not int or definition['version'] < 1):
        raise CommandError('squad.json 字段或 version 有误')
    for field in ('key', 'name', 'description', 'leader', 'handoff_mode'):
        value = definition[field]
        if not isinstance(value, str) or not value.strip():
            raise CommandError(f'squad.json 缺少有效的 {field}')
        definition[field] = value.strip()
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', definition['key']):
        raise CommandError('squad.json 的 key 须使用小写字母、数字和连字符')
    if definition['id'] is not None:
        if not isinstance(definition['id'], str):
            raise CommandError('squad.json 的 id 须为 Squad UUID 或 null')
        definition['id'] = str(UUID(definition['id']))
    members = definition['members']
    if (not isinstance(members, dict) or definition['leader'] not in members
            or set(members) - roles.keys()
            or any(not isinstance(role, str) or not role.strip() for role in members.values())):
        raise CommandError('squad.json 的成员须引用已声明的 Agent 角色，并包含小队负责人及各自职责')
    if definition['handoff_mode'] not in ('leader', 'direct'):
        raise CommandError('squad.json 的 handoff_mode 须为 leader 或 direct')
    definition['members'] = {key: role.strip() for key, role in members.items()}
    definition['instructions'] = path.with_name('instructions.md').read_text(encoding='utf-8').strip()
    if not definition['instructions']:
        raise CommandError('工程 Squad 缺少协作指令')
    return definition


def workflow_config(roles):
    definition = load_json(CONFIG / 'workflows' / 'engineering.json')
    fields = {'key', 'name', 'description', 'schema_version', 'steps'}
    if (not isinstance(definition, dict) or set(definition) != fields
            or type(definition['schema_version']) is not int or definition['schema_version'] != 1):
        raise CommandError('engineering.json 字段或 schema_version 有误')
    for field in ('key', 'name', 'description'):
        value = definition[field]
        if not isinstance(value, str) or not value.strip():
            raise CommandError(f'engineering.json 缺少有效的 {field}')
        definition[field] = value.strip()
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', definition['key']):
        raise CommandError('engineering.json 的 key 须使用小写字母、数字和连字符')

    steps = definition['steps']
    if not isinstance(steps, list) or not steps:
        raise CommandError('engineering.json 的 steps 须为非空数组')
    step_fields = {'status_key', 'new_status', 'handler', 'instructions', 'next_status_key', 'back_status_key'}
    keys = set()
    for step in steps:
        if not isinstance(step, dict) or set(step) - step_fields:
            raise CommandError('Workflow 步骤有未知字段或类型有误')
        if ('status_key' in step) == ('new_status' in step):
            raise CommandError('Workflow 步骤须指定 status_key 或 new_status')
        if 'new_status' in step:
            custom = step['new_status']
            if (not isinstance(custom, dict) or set(custom) != {'key', 'name', 'category', 'color'}
                    or any(not isinstance(value, str) or not value.strip() for value in custom.values())):
                raise CommandError('Workflow 的 new_status 字段有误')
            key = custom['key']
        else:
            key = step['status_key']
        if not isinstance(key, str) or not key.strip() or key in keys:
            raise CommandError(f'Workflow 状态键无效或重复：{key}')
        keys.add(key)
        handler = step.get('handler')
        if handler is not None and (
            not isinstance(handler, dict) or set(handler) != {'type', 'id'} or handler['type'] != 'agent'
            or not isinstance(handler.get('id'), str) or handler['id'] not in roles
        ):
            raise CommandError(f'Workflow 状态 {key} 引用了未声明的 Agent 角色')
        if 'instructions' in step and not isinstance(step['instructions'], str):
            raise CommandError(f'Workflow 状态 {key} 的 instructions 须为文本')
    for step in steps:
        for field in ('next_status_key', 'back_status_key'):
            if field in step and (not isinstance(step[field], str) or step[field] not in keys):
                raise CommandError(f'Workflow 的 {field} 须引用本流程的状态键')
    return definition
