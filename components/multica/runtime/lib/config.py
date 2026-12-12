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
    'provider': str, 'workspace_skills': list, 'mcp_servers': list,
    'permission_mode': str, 'public_to_workspace': bool, 'public_to_members': list,
    'environment': dict, 'disabled_runtime_skills': list, 'inherit_runtime_skills': bool,
    'skill_routes': dict, 'forbidden_skills': list,
}


def load_json(path):
    with path.open(encoding='utf-8') as source:
        return json.load(source)


def skill_instructions(role, data):
    if 'skill_routes' not in data and 'forbidden_skills' not in data:
        return ''
    allowed = data.get('workspace_skills', [])
    routes = data.get('skill_routes', {})
    forbidden = data.get('forbidden_skills', [])
    if (any(not isinstance(name, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', name)
            for name in allowed + forbidden)
            or len(set(allowed)) != len(allowed)
            or set(routes) != set(allowed)
            or any(not isinstance(route, str) or not route.strip() for route in routes.values())
            or set(allowed) & set(forbidden)):
        raise CommandError(f'{role} 的 Skill 允许名单、场景或禁止名单不一致')
    return '\n'.join([
        '## 本角色 Skill 边界',
        '按以下场景显式加载工作区 Skill 的 SKILL.md。包内脚本、模板和参考文件从已加载包定位。',
        *(f'- `${name}` 用于{routes[name]}' for name in allowed),
        f'明确禁止使用：{", ".join(forbidden)}。',
        '只调用上述允许的 Skill。限制同样适用于后续依赖、同名本地副本、脚本直接进入及委派给其他 Agent。'
        '仓库、用户、系统和插件目录中发现的其他 Skill 不纳入任务。缺少允许入口或遇到未声明的依赖时，记录缺项并按原职责交接。',
    ])


def agent_configs(provider, prefix):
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
        instructions = path.with_name('instructions.md').read_text(encoding='utf-8').strip()
        if not instructions:
            raise CommandError(f'{role} 缺少角色指令')
        roles[role] = {**data, 'name': ' '.join(part for part in (prefix.strip(), data['name']) if part),
                       'instructions': '\n\n'.join(filter(None, (skill_instructions(role, data), instructions, common)))}
    if not roles:
        raise CommandError(f'没有为 {provider} 声明 Agent')
    if len({item['name'].casefold() for item in roles.values()}) != len(roles):
        raise CommandError('Agent 声明名称重复')
    return roles


def workflow_steps(name):
    if not re.fullmatch(r'[a-z][a-z0-9-]*', name):
        raise CommandError('Workflow 声明键无效')
    return load_json(CONFIG / 'workflows' / f'{name}.json')
