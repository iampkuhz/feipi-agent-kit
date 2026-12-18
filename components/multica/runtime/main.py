"""装配当前 Multica 工作区的工程配置。"""
import argparse
from contextlib import nullcontext
import json
import os
import subprocess
import sys
from time import monotonic

from lib.agents import agent_targets, apply_agents, prepare_agents, recheck_agents
from lib.bindings import declarations, digest
from lib.cli import CommandError, Multica, select
from lib.config import CONFIG, agent_configs, load_json, squad_config, workflow_config
from lib.maintenance import add_commands, maintenance, release_lock
from lib.plan import (Change, choose_group, choose_rebind, include_dependencies, inspect_workspace,
                      print_agent_plan, print_group_plan, read_selection)
from lib.skills import (PLATFORM, REQUIREMENTS, TransferCheck, apply_skills, binding_ids, check_platform_package,
                        plan_skill, save_skill_receipts, skill_receipts, skill_versions, workspace_skill_sources)
from lib.squads import apply_squad, resolve_squad
from lib.terminal import action_line
from lib.workflow import (apply_workflow, check_projects, check_release_window, plan_statuses,
                          read_transfer_flows, resolve_workflow, visible_projects, workflow_steps)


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


def refresh_requirements(client, sources, versions):
    """只处理已复核的需求管理包修订，不能附带 Agent、流程或其他包。"""
    from lib import maintenance_delivery
    path, previous = skill_receipts(client)
    change = Change(REQUIREMENTS, REQUIREMENTS, versions[REQUIREMENTS])
    rows = client('skill', 'list')
    plan_skill(client, rows, change, sources[REQUIREMENTS], previous, REQUIREMENTS)
    if change.action == '跳过':
        print('需求管理包已与目标一致，未写入。')
        return
    change.selected = True
    plan = change.package_plan
    print(f'{change.action} {REQUIREMENTS} v2 · {plan.before["manifest"]} → {plan.target}')
    if read_selection('确认仅处理此需求管理包？[y/N] ') not in ('y', 'yes'):
        print('已取消发布。')
        return
    publication = getattr(maintenance_delivery, 'admin_publication', None)
    if not callable(publication):
        raise CommandError('当前版本缺少共享发布账本，禁止写入')
    with release_lock(client), publication(client):
        if skill_receipts(client) != (path, previous):
            raise CommandError('Skill 回执已变化，请重新预览')
        apply_skills(client, {REQUIREMENTS: change}, sources, path, previous)


def publish(client, roles, sources, versions, squad, workflow, *, sync=False, refresh=False):
    publisher = client
    path, previous = (None, {}) if sync else skill_receipts(publisher)
    workflow_rows = client('workflow', 'list')
    skills, agents, squads, workflows = inspect_workspace(
        client, roles, versions, previous, squad, workflow, workflow_rows,
        sources=None if sync else sources, refresh=refresh)
    groups = (('工作区 Skill', skills), ('Squad', squads), ('Workflow', workflows))
    skipped = []
    if not sync:
        for label, changes in groups:
            if not choose_group(label, changes):
                print('已取消发布。')
                return
        if not choose_group('Agent', agents, runtime_name=client.runtime_name):
            print('已取消发布。')
            return
        skipped = include_dependencies(skills, agents, roles, squads, squad, workflows, workflow)
        if skipped is None:
            print('已取消发布。')
            return
    rebind = choose_rebind(client, agents, sync=sync)
    if rebind is None:
        print('已取消发布。')
        return
    agent_changes = {key: change for key, change in agents.items() if change.selected or key in rebind}
    targets = ({key: change.current['runtime_id'] for key, change in agent_changes.items()} if sync
               else agent_targets(client, agent_changes, rebind))
    explicit_runtimes = {targets[key] for key, change in agent_changes.items() if key in rebind or change.current is None}
    if len(explicit_runtimes) == 1:
        client = client.for_runtime(explicit_runtimes.pop())
    skill_changes = [change for change in skills.values() if change.selected]
    squad_change = squads[squad['key']]
    chosen_flows = [(item, workflows[item['key']]) for item in workflow if workflows[item['key']].selected]
    dependencies = {name for key, change in agent_changes.items() if change.selected
                    for name in roles[key]['workspace_skills']}
    platform = skills.get(PLATFORM)
    if (chosen_flows or squad_change.selected) and (not platform or platform.action == '受阻'):
        reason = platform.reason if platform else f'缺少 {PLATFORM} 声明，请核对 Kit 来源'
        raise CommandError(f'所选流程或 Squad 依赖未核实的操作包。{reason}')
    skill_refs = {key: change for key, change in skills.items() if change.selected or key in dependencies}
    for key in sorted(dependencies):
        change = skills[key]
        if not change.selected and (change.action != '跳过' or change.installed != change.version):
            raise CommandError(f'所选 Agent 依赖未核实的工作区 Skill，请核对发布选择：{key}')
    if skipped:
        print(f'\n本次已跳过：{"、".join(skipped)}')
    if not (skill_changes or agent_changes or squad_change.selected or chosen_flows):
        print('没有选中的变更。')
        return

    print('\n发布计划（部分发布）' if skipped else '\n发布计划')
    for label, changes in groups:
        print_group_plan(label, changes)
    print_agent_plan(agent_changes, roles, rebind, targets, client.runtime_name)
    agent_ids = {key: change.current['id'] for key, change in agents.items()
                 if change.current and (change.selected or not change.current.get('archived_at'))}
    engineering = workflows['kit-engineering']
    general_selected = workflows['kit-general'].selected
    if general_selected and engineering.action == '受阻':
        raise CommandError(f'无法核实工程 Workflow，暂停发布 General：{engineering.reason}')
    resume_general = general_selected and engineering.installed == engineering.version
    project_baseline = engineering.current if engineering.selected or resume_general else None
    if project_baseline:
        check_projects(project_baseline, workflow_rows)
    status_plans = {}
    existing_flows = []
    for definition, change in chosen_flows:
        if change.current:
            check_projects(change.current, workflow_rows)
            # 列表和详情都只返回可见项目，空集合不能证明没有接手人。
            existing_flows.append(change.name)
        steps = workflow_steps(definition, agent_ids, planning=True)
        plan = plan_statuses(client, steps, change.current)
        status_plans[change.key] = plan
    if existing_flows:
        # 负责人动态解析，固定席也可复用。流程依赖只参加取件，不补选角色或改变绑定。
        print(f'升级已有流程 {"、".join(existing_flows)} 需要 {PLATFORM} v{platform.version}，写前复核完整包。')
        skill_refs[PLATFORM] = platform
    prompt = '确认仅发布以上剩余变更？' if skipped else '确认发布以上变更？'
    if read_selection(f'\n{prompt}[y/N] ') not in ('y', 'yes'):
        print('已取消发布。')
        return
    if existing_flows:
        # 新建会得到新 ID，不能凭一次成功导入推断已有接手人已挂载它。
        if not platform.current:
            raise CommandError(f'已有 Workflow 缺少操作包 {PLATFORM}。'
                               '请先单独发布，核对接手人已启用原定的包，再重新预览流程')
        reusable = platform.action == '跳过' and platform.installed == platform.version
        if not reusable and not platform.selected:
            raise CommandError(f'已有 Workflow 依赖操作包 {PLATFORM} v{platform.version}。'
                               '请核实来源和版本，先单独发布或查回匹配的包，再重新预览流程。勿降级或换绑')

    prepared = prepare_agents(client, roles, agent_changes, rebind, targets)
    agent_refs = set(agent_changes)
    if squad_change.selected:
        agent_refs.update(squad['members'])
        if resolve_squad(client, squad) != squad_change.current:
            raise CommandError('Squad 在确认后发生变化，请重新运行 apply')
    confirmed_rows = client('workflow', 'list') if chosen_flows else []
    if project_baseline:
        check_projects(project_baseline, confirmed_rows)
    for definition, change in chosen_flows:
        agent_refs.update(step['handler']['id'] for step in definition['steps']
                          if (step.get('handler') or {}).get('type') == 'agent')
        if resolve_workflow(client, definition, confirmed_rows, project_baseline=change.current) != change.current:
            raise CommandError('Workflow 在确认后发生变化，请重新运行 apply')
        steps = workflow_steps(definition, agent_ids, planning=True)
        plan_statuses(client, steps, change.current, status_plans[change.key])
    if agent_refs:
        recheck_agents(client, roles, [agents[key] for key in sorted(agent_refs)])
    shared = any(c.key == PLATFORM and c.current for c in skill_changes)
    seats = any(key.startswith('feitato-') and change.current and change.selected
                for key, change in agent_changes.items())
    if (shared or seats) and engineering.current and not engineering.selected:
        spec = next(item for item in workflow if item['key'] == 'kit-engineering')
        plan_statuses(client, workflow_steps(spec, agent_ids, planning=True), engineering.current)
    protected = [change.current for _, change in chosen_flows if change.current]
    if seats and engineering.current:
        protected.append(engineering.current)
    if shared:
        listed = client('workflow', 'list')
        if listed != workflow_rows:
            raise CommandError('操作包引用的流程或项目在预览后变化')
        protected.extend(row for row in listed if row.get('project_ids'))
    transfers = {}
    if protected:
        workflow_targets = {}
        for definition, change in chosen_flows:
            if change.current:
                target = workflow_steps(definition, agent_ids, planning=True)
                for step in target:
                    if 'new_status' in step:
                        step['status_key'] = step.pop('new_status')['key']
                workflow_targets[change.current['id']] = target
        transfers = check_release_window(client, protected, workflow_targets)
        if transfers:
            if not skills[PLATFORM].current or (shared and (agent_changes or squad_change.selected
                    or chosen_flows or len(skill_changes) != 1)):
                raise CommandError('未消费原帖接管要求操作包单独发布，不得与流程或席位合批')
            if not shared:
                # 即使只切流程，也要按原 ID 重新取件，不接受跳过的升级或尚未查回的包。
                platform = skills[PLATFORM]
                if platform.action != '跳过' or platform.installed != platform.version:
                    raise CommandError('原席未安装同版接管入口，保留原流程')
                skill_refs[PLATFORM] = platform

    def verify_transfer(receipt):
        try:
            current = read_transfer_flows(client, protected)
            if check_release_window(client, current) != transfers:
                raise CommandError('接管条件已变化')
            # 原帖和运行记录需要多次查询，结束时再确认期间包和流程没有改变。
            check_platform_package(client, skills[PLATFORM], sources[PLATFORM], receipt)
            if read_transfer_flows(client, current) != current:
                raise CommandError('复核期间流程已变化')
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, StopIteration,
                OSError, subprocess.SubprocessError):
            raise CommandError('接管清单未能确认，保留待查记录，勿重发') from None

    transfer = None
    if shared and transfers:
        projects = {flow['id']: visible_projects(flow) for flow in protected}
        transfer = TransferCheck(digest([projects, transfers]), verify_transfer)

    with release_lock(publisher) if skill_refs else nullcontext():
        confirmed = {}
        if skill_refs:
            if skill_receipts(publisher) != (path, previous):
                raise CommandError('Skill 回执已变化，请重新预览')
            confirmed = apply_skills(client, skill_refs, sources, path, previous, transfer=transfer)
        if squad_change.selected or any(d['key'] == squad['key'] for d, _ in chosen_flows):
            apply_fields(client)
        if agent_refs and skill_changes:
            recheck_agents(client, roles, [agents[key] for key in sorted(agent_refs)])
        skill_ids = binding_ids(client, dependencies, confirmed, path, previous)
        agent_ids.update(apply_agents(client, roles, agent_changes, rebind, prepared, skill_ids, targets))

        def verify_package():
            if skill_receipts(publisher) != (path, previous):
                raise CommandError('操作包回执已变化，请重新预览')
            try:
                check_platform_package(client, skills[PLATFORM], sources[PLATFORM], confirmed[PLATFORM])
            except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError):
                # 尚未发送流程更新，只撤下失效证明，不写入新的导入意图。
                if PLATFORM in previous['skills'] and skill_receipts(publisher) == (path, previous):
                    del previous['skills'][PLATFORM]
                    save_skill_receipts(publisher, path, previous)
                raise CommandError('写入前操作包未能确认，请查回原对象和包内容后重新预览') from None

        if squad_change.selected:
            apply_squad(client, agent_ids, squad, squad_change.current)
            detail = f'{squad_change.name} · {squad_change.version_label()}'
            print(f'Squad  {action_line(squad_change.action, detail)}')
        for definition, workflow_change in chosen_flows:
            # 工程更新已提交但回读失败时，重试会按版本跳过工程流程。
            if resume_general and workflow_change.key == 'kit-general':
                current = engineering.current
                saved = client('workflow', 'get', current['id'])
                check_projects(current, client('workflow', 'list'), saved)
            apply_workflow(client, agent_ids, definition, workflow_change.current,
                           status_plan=status_plans[workflow_change.key], verify_package=verify_package,
                           transfers=transfers.get((workflow_change.current or {}).get('id'), ()))
            detail = f'{workflow_change.name} · {workflow_change.version_label()}'
            print(f'Workflow  {action_line(workflow_change.action, detail)}')
    print('本批写入已回读。发布验收须在全部配置就位后运行 ./workbench multica verify。')


def choose_full_release():
    print('\n1. 升级全部在用项目并验收（默认）\n2. 按组件选择安装、升级或切换执行机')
    while True:
        choice = read_selection('选择发布范围 [1/2]，回车选 1，q 取消：')
        if choice in ('', '1', '2'):
            return choice != '2'
        if choice in (None, 'q'):
            raise CommandError('已取消发布，未写入')
        print('请输入 1、2 或 q。')


def main():
    started = monotonic()
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog='./workbench multica', description='装配当前 Multica 工作区')
    actions = parser.add_subparsers(dest='action', required=True)
    apply = actions.add_parser('apply', help='交互选择发布范围，确认后写入',
                               description='回车盘点全部在用项目，也可以按组件选择安装、升级或换绑。写入前须确认。')
    publication = apply.add_mutually_exclusive_group()
    publication.add_argument('--plan', action='store_true', help='只读盘点全部在用项目和发布差异')
    publication.add_argument('--deploy-plan', metavar='摘要', help='只部署已核准计划，停在验收前')
    plan = actions.add_parser('plan', help='按远端主干只读盘点和生成发布计划')
    source = plan.add_mutually_exclusive_group()
    source.add_argument('--history', action='store_true', help='只读本机最近的正式计划耗时，不访问工作区')
    plan.add_argument('--timing', action='store_true', help='列出阶段耗时、CLI 调用与重试次数')
    plan.add_argument('--verbose', action='store_true', help='展开未变项、核对范围和完整计划摘要')
    source.add_argument('--final', action='store_true', help='存在差异则返回非零')
    actions.add_parser('test', help='只读检查真实路由并隔离回放功能场景')
    verify = actions.add_parser('verify', help='只读验收全部在用项目、工作区角色和 Skill，有差异时退出非零')
    verify.set_defaults(prepare=False, names=[])
    actions.add_parser('collection', help='安装本机长时采集入口和终态通知（macOS）')
    add_commands(actions)
    device = actions.add_parser('device', help='在本机独立试跑，不重绑已有 Agent')
    device.add_argument('--engineering', action='store_true', help='同时装配本机工程四席及路由')
    device.add_argument('--apply', action='store_true', help='只写本机试跑身份，默认只读预览')
    publication.add_argument('--sync-runtime-skills', action='store_true',
                             help='只同步选中 Agent 当前执行机的本机技能策略，不切换执行机')
    publication.add_argument('--refresh-requirements-skill', action='store_true',
                             help='单独核对并正向刷新需求管理包 v2 的核定修订')
    publication.add_argument('--refresh-platform-skill', action='store_true',
                             help='比较同版平台操作包的实际内容，有差异时纳入升级计划')
    publication.add_argument('--preview', action='store_true', help='校验本地声明并预览 Skill 绑定')
    project = actions.add_parser(
        'projects', help='查看平台关联，或准备单个项目的本机入口',
        description='只读核对现有配置。受管路由经 maintenance 分批切换。')
    project.add_argument('names', nargs='*', metavar='项目', help='全名或 ID，默认查看全部项目')
    project.add_argument('--prepare', action='store_true', help='仅安装指定项目本机副本旁的运行入口')
    if sys.argv[1:2] == ['projects'] and {'--apply', '--restore'}.intersection(sys.argv[2:]):
        project.error('请在 Multica 项目页面选择或恢复负责人和工作流。旧版登记快照保留在本机。')
    args = parser.parse_args()
    if args.action == 'projects' and args.prepare and len(args.names) != 1:
        project.error('--prepare 需要一个项目全名或 ID')
    try:
        if args.action == 'plan' and args.history:
            from lib.release_display import show_history
            return show_history(args.verbose, args.timing)
        if args.action == 'collection':
            from lib.collect import install
            install(Multica(purpose='绑定本机采集终态通知'))
            return 0
        if args.action == 'maintenance':
            return maintenance(args)
        roles = agent_configs('codex')
        workflow = workflow_config(roles)
        squad = squad_config(roles)
        sources = workspace_skill_sources(roles)
        versions = skill_versions(sources)
        if args.action == 'device':
            from lib.device import device as publish_device
            publish_device(Multica(purpose='设备试跑'), roles, sources, workflow,
                           include_engineering=args.engineering, apply=args.apply)
            return 0
        if args.action in ('plan', 'test', 'verify'):
            from lib.release_apply import stage
            if args.action == 'plan':
                return stage(Multica(purpose=None), roles, sources, versions, squad, workflow,
                             final=args.final, started=started, timing=args.timing, verbose=args.verbose)
            return stage(Multica(), roles, sources, versions, squad, workflow,
                         test=args.action == 'test', verify=args.action == 'verify')
        if args.action == 'projects':
            from lib.projects import projects
            return projects(Multica(purpose='核对工作区'), args, roles, workflow, versions) or 0
        if args.refresh_requirements_skill:
            refresh_requirements(Multica(), sources, versions)
            return 0
        if args.preview:
            fields = ('version', 'name', 'workspace_skills', 'inherit_runtime_skills', 'forbidden')
            print(json.dumps({role: {field: data[field] for field in fields} for role, data in roles.items()},
                             ensure_ascii=False, indent=2))
            return 0
        client = Multica()
        if args.plan or args.deploy_plan is not None or (
                not (args.refresh_platform_skill or args.sync_runtime_skills) and choose_full_release()):
            from lib.release_apply import rollout
            return rollout(client, roles, sources, versions, squad, workflow, preview=args.plan,
                           deploy_plan=args.deploy_plan)
        publish(client, roles, sources, versions, squad, [workflow, declarations()[1]],
                sync=args.sync_runtime_skills, refresh=args.refresh_platform_skill)
    except (ValueError, OSError, EOFError, KeyError, TypeError, subprocess.SubprocessError) as error:
        action = {'projects': '项目配置核对或执行失败', 'verify': '发布验收未通过',
                  'plan': '只读计划未通过', 'test': '功能验收未通过'}.get(args.action, '配置发布失败')
        print(f'Multica {action}（{error}）', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
