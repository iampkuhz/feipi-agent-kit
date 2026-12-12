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
    'environment': dict, 'disabled_runtime_skills': list,
}


def load_json(path):
    with path.open(encoding='utf-8') as source:
        return json.load(source)


def agent_configs(provider, prefix):
    common = (CONFIG / 'collaboration.md').read_text(encoding='utf-8').strip()
    roles = {}
    for path in sorted((CONFIG / 'agents').glob('*/agent.json')):
        data = load_json(path)
        types = AGENT_FIELDS | POLICY_FIELDS
        invalid = [key for key, value in data.items() if type(value) is not types.get(key)]
        if invalid or not data.get('provider') or not data.get('name'):
            raise CommandError(f'Agent 声明无效：{path.parent.name}（{", ".join(invalid)}）')
        if data['provider'] != provider:
            continue
        role = path.parent.name
        instructions = path.with_name('instructions.md').read_text(encoding='utf-8').strip()
        if not instructions:
            raise CommandError(f'{role} 缺少角色指令')
        roles[role] = {**data, 'name': ' '.join(part for part in (prefix.strip(), data['name']) if part),
                       'instructions': instructions + '\n\n' + common}
    if not roles:
        raise CommandError(f'没有为 {provider} 声明 Agent')
    if len({item['name'].casefold() for item in roles.values()}) != len(roles):
        raise CommandError('Agent 声明名称重复')
    return roles


def workflow_steps(name):
    if not re.fullmatch(r'[a-z][a-z0-9-]*', name):
        raise CommandError('Workflow 声明键无效')
    return load_json(CONFIG / 'workflows' / f'{name}.json')
