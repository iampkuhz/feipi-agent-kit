"""只读核对直派试用条件，每次最多展示一条供管理员审阅的命令。"""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import sys
from uuid import UUID

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'runtime'))
from lib.cli import CommandError, Multica, select
from lib.config import load_skill_policy


def bindings(client, names):
    catalog = {}
    for row in client('skill', 'list'):
        if row['workspace_id'] == client.workspace and row['name'] in names:
            catalog.setdefault(row['name'], []).append(row['id'])
    unresolved = [name for name in names if len(catalog.get(name, [])) != 1]
    if unresolved:
        raise CommandError('工作区缺少或重名的 Skill，先核对来源：' + '、'.join(unresolved))
    return {name: str(UUID(catalog[name][0])) for name in names}


def preview(client, runtime_id, name=None):
    agent = json.loads((HERE / 'agent.json').read_text(encoding='utf-8'))
    policy = load_skill_policy(HERE / 'skills.toml')
    if not policy['inherit_runtime_skills'] or policy['forbidden'] or agent['provider'] != 'codex':
        raise CommandError('本模板仅支持继承本机 Skill 的 Codex Runtime')
    runtime = select(client('runtime', 'list'), runtime_id, ['id'], '本机 Runtime')
    if (runtime['workspace_id'] != client.workspace or runtime['provider'] != 'codex'
            or runtime['status'] != 'online' or runtime['runtime_mode'] != 'local'
            or 'local-worktree-v1' not in runtime['metadata']['capabilities']):
        raise CommandError('需要当前工作区支持隔离工作树的在线本机 Codex Runtime')
    workflow = client('workflow', 'get', 'default')
    steps = workflow['steps']
    if (not workflow['is_default'] or workflow['workspace_id'] != client.workspace
            or not {'todo', 'in_progress', 'done', 'blocked'} <= {s['status_key'] for s in steps}
            or any(s['handler']['type'] != 'none' for s in steps)):
        raise CommandError('请核对 Default 的状态和处理人，不能在有自动接力的流程上直派')
    skills = bindings(client, policy['workspace_skills'])
    fields = {key: agent[key] for key in (
        'name', 'description', 'permission_mode', 'model', 'thinking_level',
        'service_tier', 'max_concurrent_tasks', 'custom_args')}
    if name is not None:
        name = name.strip()
        if not name or name.startswith('-'):
            raise CommandError('请使用非空且不以短横线开头的试用名')
        fields['name'] = name
    fields['runtime_id'] = runtime_id
    fields['instructions'] = (HERE / 'instructions.md').read_text(encoding='utf-8').strip()
    matches = [a for a in client('agent', 'list')
               if a['name'].casefold() == fields['name'].casefold()]
    if not matches:
        command = [*client.command, 'agent', 'create']
        for key, value in fields.items():
            command.extend(['--' + key.replace('_', '-'),
                            json.dumps(value) if key == 'custom_args' else str(value)])
        return shlex.join([*command, '--output', 'json'])

    existing = select(matches, fields['name'], ['name'], '同名 Agent')
    current = client('agent', 'get', existing['id'])
    if (current['workspace_id'] != client.workspace or current['id'] != existing['id']
            or current['archived_at'] or current['has_custom_env'] or current['mcp_config_redacted']
            or current['mcp_config'] or current['runtime_config'] or current['disabled_runtime_skills']):
        raise CommandError('同名 Agent 归属或额外配置不同，请另取试用名')
    diff = [key for key, value in fields.items() if current.get(key) != value]
    if diff:
        raise CommandError('同名 Agent 配置不同，请另取试用名。差异字段：' + '、'.join(diff))
    assigned = current['skills'] or []
    if any(not s['enabled'] or skills.get(s['name']) != s['id'] for s in assigned):
        raise CommandError('同名 Agent 包含额外、停用或来源不同的 Skill，请另取试用名')
    missing = sorted(skills.keys() - {s['name'] for s in assigned})
    if missing:
        return shlex.join([*client.command, 'agent', 'skills', 'add', str(UUID(current['id'])),
                           '--skill-ids', ','.join(skills[key] for key in missing)])
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name', nargs='?', help='试用 Agent 的显示名，默认 Feitato')
    args = parser.parse_args()
    client = Multica(purpose='只读预览 Feitato 直派')
    runtime = client.choose_runtime()
    print('本机 Codex Runtime', client.runtime_name(runtime), runtime)
    command = preview(client.for_runtime(runtime), runtime, args.name)
    if command:
        print('尚未就绪。以下命令未执行，核对后再自行运行。执行后重新预览。')
        print(command)
        return 2
    print('Agent 配置、工作区 Skill 挂载和 Default 处理人核对通过。项目绑定和实际派发仍需试跑。')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        sys.exit(f'直派预览停止：{error}')
