"""读取当前版本的声明，拒绝未知字段和错误类型。"""
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import UUID

from lib.cli import CommandError

MAINTAINER = 'project-maintainer'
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


def config_snapshot():
    """只绑定受管声明。Skill 实件沿用各包的清单复核。"""
    return {path.relative_to(CONFIG).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in CONFIG.rglob('*') if path.is_file() and path.suffix in ('.json', '.md', '.toml')}


def check_config(snapshot):
    if config_snapshot() != snapshot:
        raise CommandError('本轮本地发布配置发生变化，请重新盘点。')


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
    fields = {'inherit_runtime_skills': bool, 'allowed': list, 'forbidden': list}
    if set(policy) != set(fields) or any(type(policy[key]) is not kind for key, kind in fields.items()):
        raise CommandError(f'{role} 的 skills.toml 字段或类型有误')

    names = policy['allowed'] + policy['forbidden']
    if (any(not isinstance(name, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', name) for name in names)
            or len(set(names)) != len(names)):
        raise CommandError(f'{role} 的 Skill ID 无效、重复或同时出现在 allowed 与 forbidden')
    return {'workspace_skills': policy['allowed'], 'forbidden': policy['forbidden'],
            'inherit_runtime_skills': policy['inherit_runtime_skills']}


def maintainer_limit(role=None):
    """旧声明未设置时仍限单席。不得仅编辑声明就扩大共享身份的写入范围。"""
    if role is None:
        role = load_json(CONFIG / 'agents' / MAINTAINER / 'agent.json')
    limit = role.get('max_concurrent_tasks')
    if limit is None:
        return 1
    if type(limit) is not int or limit != 1:
        raise CommandError('共享维护员尚未验证跨设备写入隔离，须保留单席')
    return limit


def concurrency_problem(agent, limit):
    actual = agent.get('max_concurrent_tasks')
    if type(actual) is not int:
        return '无法核实并发上限'
    if actual != limit:
        return f'并发上限现场覆盖（声明 {limit}，实际 {actual}）'
    return ''


def agent_configs(provider, *, directory='agents'):
    roles = {}
    for path in sorted((CONFIG / directory).glob('*/agent.json')):
        data = load_json(path)
        previous = {}
        if directory == 'optional' and 'runtimes' in data:
            runtimes = data.pop('runtimes')
            previous = data.pop('previous_instructions', {})
            if (not isinstance(previous, dict) or type(data.get('version')) is not int
                    or not all(re.fullmatch('[1-9][0-9]*', v) and int(v) < data['version']
                               and isinstance(h, str) and re.fullmatch('[a-f0-9]{64}', h)
                               for v, h in previous.items())):
                raise CommandError(f'{path.parent.name} 的历史指令版本或指纹无效')
            overrides = {'name', 'model', 'custom_args', 'thinking_level', 'service_tier'}
            if (not isinstance(runtimes, dict) or not runtimes or 'provider' in data
                    or overrides.intersection(data)):
                raise CommandError(f'{path.parent.name} 共用声明与运行时字段冲突')
            names = set()
            for backend, settings in runtimes.items():
                allowed = overrides if backend == 'codex' else {'name', 'model'}
                if (backend not in ('codex', 'qoder') or not isinstance(settings, dict)
                        or not settings.keys() <= allowed
                        or any(not isinstance(settings.get(k), str) or not settings[k].strip()
                               or settings[k] != settings[k].strip() for k in ('name', 'model'))
                        or settings['model'].casefold() == 'auto' or settings['name'].casefold() in names):
                    raise CommandError(f'{path.parent.name} 的 {backend} 需要明确的运行时名称和模型')
                names.add(settings['name'].casefold())
            if provider not in runtimes:
                continue
            data = {**data, 'provider': provider, **runtimes[provider]}
        types = AGENT_FIELDS | POLICY_FIELDS | {'version': int}
        invalid = [key for key, value in data.items()
                   if key not in types or (value is not None and type(value) is not types[key])]
        if invalid or not data.get('provider') or not data.get('name'):
            raise CommandError(f'Agent 声明无效：{path.parent.name}（{", ".join(invalid)}）')
        if not data.get('version') or data['version'] < 1:
            raise CommandError(f'{path.parent.name} 的 agent.json 须指定正整数 version')
        # Null leaves the platform default or the existing Agent value in effect.
        data = {key: value for key, value in data.items() if value is not None}
        if data['provider'] != provider:
            continue
        role = path.parent.name
        if role == MAINTAINER:
            data['max_concurrent_tasks'] = maintainer_limit(data)
        instructions = path.with_name('instructions.md').read_text(encoding='utf-8').strip()
        if not instructions:
            raise CommandError(f'{role} 缺少角色指令')
        skills = load_skill_policy(path.with_name('skills.toml'))
        roles[role] = {**data, **skills, 'instructions': instructions}
        if previous:
            roles[role]['previous_instructions'] = previous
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
    fields = {'key', 'name', 'description', 'version', 'schema_version', 'steps'}
    if (not isinstance(definition, dict) or set(definition) != fields
            or type(definition['schema_version']) is not int or definition['schema_version'] != 1):
        raise CommandError('engineering.json 字段或 schema_version 有误')
    if type(definition['version']) is not int or definition['version'] < 1:
        raise CommandError('engineering.json 须指定正整数 version')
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
