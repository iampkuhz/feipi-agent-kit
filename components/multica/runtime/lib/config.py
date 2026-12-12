"""读取当前版本的声明，拒绝未知字段和错误类型。"""
import json
from pathlib import Path
import re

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


def workflow_steps():
    return load_json(CONFIG / 'workflows' / 'engineering.json')
