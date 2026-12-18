"""为另一台本机 daemon 生成独立试跑身份，不改原 Agent、项目或工作区 Skill。"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from lib.agents import (agent_identity, apply_agents, prepare_agents, recheck_agents,
                        resolve_agent, skill_bindings_match)
from lib.bindings import SKILL, declarations, require
from lib.cli import select
from lib.maintenance import release_lock
from lib.maintenance_release import validate_flow
from lib.plan import Change, read_selection
from lib.skills import catalog_skill, read_package, stage_skill
from lib.workflow import apply_workflow, resolve_workflow, step_settings, workflow_version


def device_tag(runtime):
    return sha256(runtime.encode()).hexdigest()[:10]


def engineering_steps(client, spec):
    # 新机复用工作区的交付列，不能借试跑创建或改名全局状态。
    rows = [row for row in client('issue-status', 'list') if not row.get('archived_at')]
    for step in spec['steps']:
        custom = step.pop('new_status', None)
        if not custom:
            continue
        status = select(rows, custom['name'], ('name',), '已发布的交付列')
        require(status['key'] == custom['key'] == 'delivery' and status['name'] == 'Delivery'
                and status['category'] in ('started', 'in_progress') and not status.get('is_system'),
                '交付列键、名称或类别不符')
        step['status_key'] = custom['key']


def check_flow(saved, spec, agents):
    steps = deepcopy(spec['steps'])
    for step in steps:
        h = step.get('handler')
        if h:
            h['id'] = agents[h['id']]
    require(saved and saved['name'] == spec['name'] and workflow_version(saved) == spec['version']
            and step_settings(saved['steps']) == step_settings(steps), '工程流或四席指派不符')


def device(client, roles, sources, engineering):
    runtime = client.choose_runtime()
    client = client.for_runtime(runtime)
    answer = read_selection('同时安装工程四席及独立路由？[y/N] ')
    require(answer in ('', 'n', 'no', 'y', 'yes'), '已取消设备试跑')
    with release_lock(client):
        provision(client, roles, sources, engineering, runtime, answer in ('y', 'yes'))


def device_package(client, rows, skill_id, source):
    row = catalog_skill(client, rows, SKILL)
    require(row and row['id'] == skill_id, '工作区操作包已变化，请重新预览')
    receipt, package = read_package(client, row)
    with TemporaryDirectory() as temp:
        require(stage_skill(source, Path(temp) / SKILL) == package,
                '当前 Kit 和已发布操作包不一致，请先核对主干与工作区')
    return receipt


def provision(client, roles, sources, engineering, runtime, include_engineering):
    tag = device_tag(runtime)
    general = declarations()[1]
    validate_flow(resolve_workflow(client, general), general)
    rows = client('skill', 'list')
    skills = {}
    keys = ['general-task-executor']
    if include_engineering:
        engineering = deepcopy(engineering)
        engineering_steps(client, engineering)
        keys += [s['handler']['id'] for s in engineering['steps'] if s.get('handler')]
    for name in {s for k in keys for s in roles[k]['workspace_skills']}:
        skills[name] = select(rows, name, ('name',), '工作区 Skill')['id']
    baseline = device_package(client, rows, skills[SKILL], sources[SKILL])

    def verify_package():
        current = device_package(client, client('skill', 'list'), skills[SKILL], sources[SKILL])
        require(current == baseline, '操作包修订已变化，请重新预览设备流程')

    agents = client('agent', 'list', '--include-archived')
    originals = {}
    for key in keys:
        role = roles[key]
        source = resolve_agent(client, agents, key, role)
        require(source and not source.get('archived_at') and agent_identity(source) == (key, role['version'])
                and source['instructions'] == role['instructions'] and skill_bindings_match(
                    source['skills'], [skills[n] for n in role['workspace_skills']]), '标准角色尚未同步 ' + key)
        originals[key] = source
    if include_engineering:
        check_flow(resolve_workflow(client, engineering), engineering, {k: a['id'] for k, a in originals.items()})
    if all(a['runtime_id'] == runtime for a in originals.values()):
        print('当前设备已绑定标准角色，使用 General 和现有工程路由。未创建副本。')
        return
    require(all(a['runtime_id'] != runtime for a in originals.values()), '本机仅绑定部分标准角色，停止混用')
    desired, changes, ids = {}, {}, {}
    for key in keys:
        role = roles[key]
        require(not any(role.get(k) for k in ('environment', 'mcp_servers', 'public_to_members',
                                              'public_to_workspace')), '设备入口仅支持无秘密私有角色')
        alias = f'device-{tag}-{key}'
        name = f'{role["name"]} · {tag}'
        desired[alias] = dict(role, name=name, max_concurrent_tasks=1, permission_mode='private')
        existing = resolve_agent(client, agents, alias, desired[alias])
        if existing:
            require(agent_identity(existing)[0] == alias and existing['runtime_id'] == runtime
                    and not existing.get('archived_at') and existing['name'] == name
                    and existing.get('permission_mode') == 'private'
                    and not existing.get('custom_env_key_count') and not existing.get('invocation_targets')
                    and existing.get('status', 'idle') == 'idle', '设备角色冲突或正在工作 ' + name)
            ids[alias] = existing['id']
        change = Change(alias, name, role['version'])
        marker = agent_identity(existing or {})[1]
        require(not marker or marker <= role['version'], '本机 Kit 版本过旧')
        change.assess(existing, marker)
        change.selected = change.selectable
        if not change.selected:
            require(existing['instructions'] == role['instructions'] and existing['max_concurrent_tasks'] == 1
                    and skill_bindings_match(existing['skills'], [skills[n] for n in role['workspace_skills']]),
                    '设备角色内容已有差异 ' + name)
        changes[alias] = change
        print(f'{change.action} {name} · v{role["version"]}')
    if include_engineering:
        engineering['key'] += '-device-' + tag
        engineering['name'] += ' · ' + tag
        for step in engineering['steps']:
            h = step.get('handler')
            if h:
                h['id'] = f'device-{tag}-' + h['id']
        current = resolve_workflow(client, engineering)
        require(not current or (workflow_version(current) or 0) <= engineering['version'], '已有更高版本设备流程')
        if current and workflow_version(current) == engineering['version']:
            check_flow(current, engineering, ids)
        elif current:
            require(not current.get('project_ids'), '已有项目引用此设备流程，先核对该项目再升级')
        print('工程 Workflow ' + engineering['name'])
    if read_selection('确认仅写入以上设备角色及所选流程？[y/N] ') not in ('y', 'yes'):
        print('只读预览，未发布设备角色。')
        return
    targets = dict.fromkeys(changes, runtime)
    prepared = prepare_agents(client, desired, changes, (), targets)
    recheck_agents(client, desired, changes.values())
    pending = {k: v for k, v in changes.items() if v.selected or prepared[k][-1]}
    ids.update(apply_agents(client, desired, pending, (), prepared, skills, targets))
    after = client('agent', 'list', '--include-archived')
    for k, role in desired.items():
        row = resolve_agent(client, after, k, role)
        require(row['id'] == ids[k] and row['runtime_id'] == runtime and row['permission_mode'] == 'private'
                and row['instructions'] == role['instructions'] and row['max_concurrent_tasks'] == 1
                and agent_identity(row) == (k, role['version']) and skill_bindings_match(
                    row['skills'], [skills[n] for n in role['workspace_skills']]), '设备角色回读不符')
    if include_engineering:
        require(resolve_workflow(client, engineering) == current, '设备工程流程已变化')
        if not current or workflow_version(current) != engineering['version']:
            apply_workflow(client, ids, engineering, current, verify_package=verify_package)
        check_flow(resolve_workflow(client, engineering), engineering, ids)
    print(f'试跑时将新项目负责人设为 General Task Executor · {tag}，选择 General。未切换任何项目。')
