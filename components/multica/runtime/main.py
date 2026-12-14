"""装配当前 Multica 工作区的工程配置。"""
import argparse
import json
import os
import subprocess
import sys

from lib.agents import apply_agents, confirm_agents, recheck_agents
from lib.cli import CommandError, Multica, select
from lib.config import CONFIG, agent_configs, load_json, squad_config, workflow_config
from lib.skills import apply_skills, skill_versions, workspace_skill_sources
from lib.squads import apply_squad, resolve_squad
from lib.workflow import apply_workflow, resolve_workflow


def apply_fields(client):
    kit = CONFIG.parents[3]
    skill = kit / load_json(CONFIG / 'workspace-skills.json')['feipi-multica-manage-tasks']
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
            saved = client('property', 'update', item['id'], '--description', field['description'])
            action = '更新'
        else:
            saved = client('property', 'create', '--name', name, '--type', field['type'],
                           '--description', field['description'])
            action = '创建'
        if any(saved.get(key) != field[key] for key in ('name', 'type', 'description')):
            raise CommandError(f'工单字段{action}结果与声明不符：{name}')
        print(f'工单字段已{action}：{name}')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog='./workbench multica', description='装配当前 Multica 工作区')
    actions = parser.add_subparsers(dest='action', required=True)
    apply = actions.add_parser('apply', help='发布工程配置')
    apply.add_argument('--preview', action='store_true', help='校验本地声明并预览 Skill 绑定')
    args = parser.parse_args()
    try:
        roles = agent_configs('codex')
        workflow = workflow_config(roles)
        squad = squad_config(roles)
        sources = workspace_skill_sources(roles)
        versions = skill_versions(sources)
        if args.preview:
            fields = ('version', 'name', 'workspace_skills', 'inherit_runtime_skills', 'forbidden')
            print(json.dumps({role: {field: data[field] for field in fields} for role, data in roles.items()},
                             ensure_ascii=False, indent=2))
            return 0
        client = Multica()
        confirmed = confirm_agents(client, roles)
        publish_squad = squad['members'].keys() <= confirmed.keys()
        publish_workflow = all(step['handler']['id'] in confirmed for step in workflow['steps'] if step.get('handler'))
        if not publish_squad:
            print('工程 Squad 已跳过，所需的 Agent 替换已取消。')
        if not publish_workflow:
            print('工程 Workflow 已跳过，所需的 Agent 替换已取消。')
        if not confirmed:
            return 0
        selected_roles = {key: roles[key] for key in confirmed}
        selected_skills = {name for role in selected_roles.values() for name in role['workspace_skills']}
        declined_skills = {name for key in roles.keys() - confirmed.keys() for name in roles[key]['workspace_skills']}
        skipped_skills = declined_skills - selected_skills
        sources = {name: source for name, source in sources.items() if name not in skipped_skills}
        current_workflow = resolve_workflow(client, workflow) if publish_workflow else None
        current_squad = resolve_squad(client, squad) if publish_squad else None
        runtime_skills = client.runtime_skills()
        if any(item.get('provider') != client.runtime['provider'] or item.get('can_disable') is not True
               for item in runtime_skills):
            raise CommandError('当前 runtime 返回了无法按角色禁用的本机 Skill')
        recheck_agents(client, selected_roles, confirmed)
        apply_fields(client)
        skills = apply_skills(client, sources, versions)
        agents = apply_agents(client, selected_roles, confirmed, runtime_skills, skills)
        if publish_squad:
            apply_squad(client, agents, squad, current_squad)
        if publish_workflow:
            apply_workflow(client, agents, workflow, current_workflow)
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f'Multica 配置发布失败：{error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
