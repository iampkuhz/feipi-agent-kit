"""装配当前 Multica 工作区的工程配置。"""
import argparse
import json
import os
import subprocess
import sys

from lib.agents import agent_targets, apply_agents, prepare_agents, recheck_agents
from lib.cli import CommandError, Multica, select
from lib.config import CONFIG, agent_configs, load_json, squad_config, workflow_config
from lib.plan import (choose_group, choose_rebind, include_dependencies, inspect_workspace,
                      print_agent_plan, print_group_plan, read_selection)
from lib.skills import apply_skills, resolve_skill, skill_receipts, skill_versions, workspace_skill_sources
from lib.squads import apply_squad, resolve_squad
from lib.terminal import action_line
from lib.workflow import apply_workflow, resolve_workflow


def apply_fields(client):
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
            saved = client('property', 'update', item['id'], '--description', field['description'])
            action = '更新'
        else:
            saved = client('property', 'create', '--name', name, '--type', field['type'],
                           '--description', field['description'])
            action = '创建'
        if any(saved.get(key) != field[key] for key in ('name', 'type', 'description')):
            raise CommandError(f'工单字段{action}结果与声明不符：{name}')
        print(f'工单字段已{action}：{name}')


def publish(client, roles, sources, versions, squad, workflow):
    path, previous = skill_receipts(client)
    skills, agents, squads, workflows, receipts = inspect_workspace(
        client, roles, versions, previous, squad, workflow)
    groups = (('工作区 Skill', skills), ('Squad', squads), ('Workflow', workflows))
    for label, changes in groups:
        if not choose_group(label, changes):
            print('已取消发布。')
            return
    if not choose_group('Agent', agents, runtime_name=client.runtime_name):
        print('已取消发布。')
        return
    blocked = include_dependencies(skills, agents, roles, squads, squad, workflows, workflow)

    rebind = choose_rebind(agents)
    if rebind is None:
        print('已取消发布。')
        return
    agent_changes = {key: change for key, change in agents.items() if change.selected or key in rebind}
    targets = agent_targets(client, agent_changes, rebind)
    explicit_runtimes = {targets[key] for key, change in agent_changes.items() if key in rebind or change.current is None}
    if len(explicit_runtimes) == 1:
        client = client.for_runtime(explicit_runtimes.pop())
    skill_changes = [change for change in skills.values() if change.selected]
    squad_change = squads[squad['key']]
    workflow_change = workflows[workflow['key']]
    for change in blocked:
        detail = f'{change.name} · {change.reason}'
        print(f'  {action_line(change.action, detail)}')
    if not (skill_changes or agent_changes or squad_change.selected or workflow_change.selected):
        print('没有选中的变更。')
        return

    print('\n发布计划')
    for label, changes in groups:
        print_group_plan(label, changes)
    print_agent_plan(agent_changes, roles, rebind, targets, client.runtime_name)
    if read_selection('\n确认发布以上变更？[y/N] ') not in ('y', 'yes'):
        print('已取消发布。')
        return

    prepared = prepare_agents(client, roles, agent_changes, rebind, targets)
    agent_refs = set(agent_changes)
    if squad_change.selected:
        agent_refs.update(squad['members'])
        if resolve_squad(client, squad) != squad_change.current:
            raise CommandError('Squad 在确认后发生变化，请重新运行 apply')
    if workflow_change.selected:
        agent_refs.update(step['handler']['id'] for step in workflow['steps'] if step.get('handler'))
        if resolve_workflow(client, workflow) != workflow_change.current:
            raise CommandError('Workflow 在确认后发生变化，请重新运行 apply')
    if agent_refs:
        recheck_agents(client, roles, [agents[key] for key in sorted(agent_refs)])
    skill_refs = {change.key for change in skill_changes}
    for key, change in agent_changes.items():
        if change.selected:
            skill_refs.update(roles[key]['workspace_skills'])
    if skill_refs:
        rows = client('skill', 'list')
        for key in sorted(skill_refs):
            current, _ = resolve_skill(client, rows, key, receipts)
            if current != skills[key].current:
                raise CommandError(f'工作区 Skill 在确认后发生变化，请重新运行 apply：{key}')

    if workflow_change.selected or squad_change.selected:
        apply_fields(client)
    skill_ids = {key: change.current['id'] for key, change in skills.items() if change.current}
    if skill_refs:
        skill_ids = apply_skills(client, skill_changes, sources, path, receipts, skill_ids)
    if agent_refs and skill_changes:
        recheck_agents(client, roles, [agents[key] for key in sorted(agent_refs)])
    agent_ids = {key: change.current['id'] for key, change in agents.items()
                 if change.current and not change.current.get('archived_at')}
    agent_ids.update(apply_agents(client, roles, agent_changes, rebind, prepared, skill_ids, targets))
    if squad_change.selected:
        apply_squad(client, agent_ids, squad, squad_change.current)
        detail = f'{squad_change.name} · {squad_change.version_label()}'
        print(f'Squad  {action_line(squad_change.action, detail)}')
    if workflow_change.selected:
        apply_workflow(client, agent_ids, workflow, workflow_change.current)
        detail = f'{workflow_change.name} · {workflow_change.version_label()}'
        print(f'Workflow  {action_line(workflow_change.action, detail)}')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog='./workbench multica', description='装配当前 Multica 工作区')
    actions = parser.add_subparsers(dest='action', required=True)
    apply = actions.add_parser('apply', help='发布工程配置')
    apply.add_argument('--preview', action='store_true', help='校验本地声明并预览 Skill 绑定')
    project = actions.add_parser('projects', help='在线预览项目映射，按顺序登记、更新或恢复')
    project.add_argument('names', nargs='*', metavar='项目', help='项目全名或 ID，可指定多项。省略时可按序号登记')
    mode = project.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true', help='预览并确认逐项替换，默认只读')
    mode.add_argument('--restore', action='store_true', help='恢复一个项目原有的角色、技能和工作流')
    args = parser.parse_args()
    try:
        roles = agent_configs('codex')
        workflow = workflow_config(roles)
        squad = squad_config(roles)
        sources = workspace_skill_sources(roles)
        versions = skill_versions(sources)
        if args.action == 'projects':
            from lib.projects import projects
            projects(Multica(), args, roles, workflow, versions)
            return 0
        if args.preview:
            fields = ('version', 'name', 'workspace_skills', 'inherit_runtime_skills', 'forbidden')
            print(json.dumps({role: {field: data[field] for field in fields} for role, data in roles.items()},
                             ensure_ascii=False, indent=2))
            return 0
        publish(Multica(), roles, sources, versions, squad, workflow)
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f'Multica 配置发布失败：{error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
