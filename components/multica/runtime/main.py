"""装配当前 Multica 工作区的工程配置。"""
import argparse
from contextlib import ExitStack
from copy import copy
import os
import subprocess
import sys
from time import monotonic

from lib.agents import agent_targets, apply_agents, prepare_agents, recheck_agents
from lib.bindings import declarations, digest
from lib.cli import CommandError, Multica
from lib.config import agent_configs, check_config, config_snapshot, squad_config, workflow_config
from lib.coordinator import prepare_proxy
from lib.feitato import prepare_feitato
from lib.maintenance import release_lock
from lib.plan import (choose_group, choose_rebind, include_dependencies, inspect_workspace,
                      print_agent_plan, print_group_plan, read_selection)
from lib.release_state import ComponentPreview, ReleaseClient
from lib.skills import (PLATFORM, TransferCheck, apply_skills, binding_ids, check_platform_package,
                        save_skill_receipts, skill_receipts, skill_versions, workspace_skill_sources)
from lib.squads import apply_fields, apply_squad, resolve_squad
from lib.terminal import action_line
from lib.workflow import (apply_workflow, check_projects, check_release_window, plan_statuses,
                          has_transfer, read_transfer_flows, resolve_workflow, visible_projects, workflow_agents,
                          workflow_steps)


def component_inventory(client, roles, versions, squad, workflow, sources, previous):
    # 备用连接只用于重新读取组件，保留发布连接、原回执和锁。
    connections = getattr(client, 'connections', ())
    for connection in (None, *connections[1:]):
        current = client
        if connection:
            current = copy(client)
            current.use_connection(connection)
        preview = ComponentPreview(current)
        try:
            rows = preview('workflow', 'list')
            groups = inspect_workspace(preview, roles, versions, previous, squad, workflow, rows, sources=sources)
        except (CommandError, subprocess.TimeoutExpired) as error:
            failure = error
            continue
        if connection:
            print(f'已通过同工作区的 CLI profile {connection.profile} 重新读取组件，保留原发布连接。')
            preview.packages.clear()
        return preview, rows, groups
    raise failure


def profiles(*clients):
    return {c.config_path: c for c in clients if c is not None}.values()


def project_scope(*clients, progress=None):
    scopes = set()
    for current in profiles(*clients):
        projects = ReleaseClient(current, progress)('project', 'list')
        if not isinstance(projects, list):
            raise CommandError('无法核实在用项目，请检查工作区连接')
        scopes.add(frozenset(row['id'] for row in projects))
    if len(scopes) != 1:
        raise CommandError('多个 CLI profile 可见的在用项目不一致，请核对工作区连接')
    return scopes.pop()


def lock_packages(locks, clients, required, recoveries):
    for current in profiles(*clients):
        locks.enter_context(release_lock(current))
        pending = skill_receipts(current)[1]['pending']
        conflicts = required.intersection(pending) - recoveries.get(current.config_path, set())
        if conflicts:
            raise CommandError('所选连接仍有未确认的导入，请先按原回执查回：' + '、'.join(sorted(conflicts)))


def publish(client, roles, sources, versions, squad, workflow, *, started=None):
    snapshot = config_snapshot()
    print('正在读取工作区组件…', flush=True)
    publisher = client
    path, previous = skill_receipts(publisher)
    preview, workflow_rows, inventory = component_inventory(
        client, roles, versions, squad, workflow, sources, previous)
    skills, agents, squads, workflows = inventory
    groups = (('工作区 Skill', skills), ('Squad', squads), ('Workflow', workflows))
    print('各组回车接受常规安装和升级。在用项目按默认选择升级时，会核对全部受管配置并验收。')
    defaults = True
    for label, changes in groups:
        accepted_default, _ = choose_group(label, changes)
        defaults = defaults and accepted_default
    optional = {'feitato': 'Feitato（直派，补齐所需 Skill）',
                'coordinator': 'Coordinator（私有，更新 Codex 系统代理参数）',
                'feitato-qoder': 'Feitato · Qoder（直派，复用 Feitato 指令和 Skill）',
                'context': 'Feitato 工程四席（仅补上下文原则触发句，保留整席版本与挂载）'}
    default_agents, extras = choose_group('Agent', agents, runtime_name=client.runtime_name, optional=optional)
    rebind = None
    empty_workspace = False
    if defaults and default_agents:
        projects = project_scope(publisher, preview.client)
        empty_workspace = not projects
        if empty_workspace and any(change.full_only for change in skills.values()):
            raise CommandError('工作区没有在用项目，无法全量更新同版 Skill。请单独选择不依赖它的组件')
        if projects:
            # 全量升级依据原回执核对同版更新及其依赖，不套用手动选装的限制。
            rebind, sync = choose_rebind(client, agents)
            if not rebind:
                from lib.release_apply import rollout
                check_config(snapshot)
                if skill_versions(sources) != versions:
                    raise CommandError('组件选择期间本地 Skill 版本发生变化，请重新运行 apply')

                with ExitStack() as locks:
                    locked = {publisher.config_path}

                    def lock_profiles(clients):
                        for current in clients:
                            if current.config_path not in locked:
                                lock_packages(locks, [current], set(sources), {})
                                locked.add(current.config_path)

                    def check_scope(job, *, primary_checked=False):
                        runtimes = (publisher.for_runtime(rid) for rid in job.facts['runtimes'])
                        clients = profiles(publisher, preview.client, *runtimes)
                        lock_profiles(clients)
                        others = [c for c in clients if not primary_checked or c.config_path != publisher.config_path]
                        if projects != set(job.projects) or (others and projects != project_scope(
                                *others, progress=job.client.progress)):
                            raise CommandError('全量升级期间项目范围变化，请重新运行 apply')

                    known = (publisher.for_runtime(change.current['runtime_id']) for change in agents.values()
                             if change.current and change.current.get('runtime_id'))
                    lock_profiles(profiles(preview.client, *known))
                    return rollout(client, roles, sources, versions, squad, workflow[0],
                                   started=started, preview=preview.packages, check_projects_scope=check_scope)

    skipped = include_dependencies(skills, agents, roles, squads, squad, workflows, workflow)
    if skipped is None:
        print('已取消发布。')
        return
    if rebind is None:
        repair = not extras and not any(ch.selected for group in (skills, squads, workflows, agents)
                                        for ch in group.values())
        rebind, sync = choose_rebind(client, agents, repair=repair)
    agent_changes = {key: change for key, change in agents.items() if change.selected or key in rebind}
    targets = ({key: agents[key].current['runtime_id'] for key in rebind} if sync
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
    if chosen_flows or squad_change.selected:
        if not platform or platform.action == '受阻':
            reason = platform.reason if platform else f'缺少 {PLATFORM} 声明，请核对 Kit 来源'
            raise CommandError(f'所选流程或 Squad 依赖未核实的操作包。{reason}')
        if platform.full_only:
            raise CommandError('所选流程或 Squad 依赖操作包同版更新。工作区有在用项目时，请接受各组默认选择并保留执行机绑定')
    skill_refs = {key: change for key, change in skills.items() if change.selected or key in dependencies}
    for key in sorted(dependencies):
        change = skills[key]
        if not change.selected and (change.action != '跳过' or change.installed != change.version):
            raise CommandError(f'所选 Agent 依赖未核实的工作区 Skill，请核对发布选择：{key}')
    if skipped:
        print(f'\n本次已跳过：{"、".join(skipped)}')
    regular = skill_changes or agent_changes or squad_change.selected or chosen_flows
    if not (regular or extras):
        print('没有选中的变更。')
        return

    print('\n发布计划（部分发布）' if skipped else '\n发布计划')
    for label, changes in groups:
        print_group_plan(label, changes)
    print_agent_plan(agent_changes, roles, rebind, targets, client.runtime_name)
    proxy = prepare_proxy(publisher, snapshot) if 'coordinator' in extras else None
    direct = direct_client = None
    direct_targets = {}
    for key, provider in (('feitato', 'codex'), ('feitato-qoder', 'qoder')):
        if key not in extras:
            continue
        runtime = publisher.choose_runtime(provider=provider)
        target = publisher.for_runtime(runtime)
        if direct_client and direct_client.config_path != target.config_path:
            raise CommandError('直派执行机归属不同 CLI profile，请分别选装，避免混用 Skill 回执')
        direct_client = target
        direct_targets[provider] = runtime
    if direct_targets:
        direct = prepare_feitato(direct_client, direct_targets, snapshot, sources, roles, path, previous, skill_refs)
    context = []
    if 'context' in extras:
        from lib.context_update import PRINCIPLE, preview_context, sync_context
        if agent_changes or chosen_flows or squad_change.selected or proxy or set(skill_refs) - {PRINCIPLE}:
            raise CommandError('工程四席指令同步只能搭配上下文包和直派双端')
        context = preview_context(publisher, roles, agents, skills[PRINCIPLE])
        if context:
            skill_refs[PRINCIPLE] = skills[PRINCIPLE]
            dependencies.add(PRINCIPLE)
    if not (regular or proxy or direct or context):
        return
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
    check_config(snapshot)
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
        agent_refs.update(workflow_agents(definition))
        if resolve_workflow(client, definition, confirmed_rows, project_baseline=change.current) != change.current:
            raise CommandError('Workflow 在确认后发生变化，请重新运行 apply')
        steps = workflow_steps(definition, agent_ids, planning=True)
        plan_statuses(client, steps, change.current, status_plans[change.key])
    if agent_refs:
        recheck_agents(client, roles, [agents[key] for key in sorted(agent_refs)])
    shared = any(c.key == PLATFORM and c.current for c in skill_changes)
    seats = bool(context) or any(key.startswith('feitato-') and change.current and change.selected
                for key, change in agent_changes.items())
    if (shared or seats) and engineering.current and not engineering.selected:
        spec = next(item for item in workflow if item['key'] == 'kit-engineering')
        plan_statuses(client, workflow_steps(spec, agent_ids, planning=True), engineering.current)
    protected = [change.current for _, change in chosen_flows if change.current]
    if shared:
        listed = client('workflow', 'list')
        if listed != workflow_rows:
            raise CommandError('操作包引用的流程或项目在预览后变化')
        protected.extend(row for row in listed if row.get('project_ids'))
    # 只有事先登记了明确接管指纹的流程才需要核实原卡。
    protected = [flow for flow in protected if has_transfer(flow)]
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
            if not skills[PLATFORM].current or (shared and (extras or agent_changes or squad_change.selected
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

    # 升级沿用原绑定时，各 Agent 可能分别通过不同的连接写入。
    clients = (publisher, preview.client, client, direct_client, *(item[0] for item in prepared.values()))
    with ExitStack() as locks:
        if skill_refs or direct:
            # 仅补当前连接的回执不使用其他连接的包，也不核销它们的待查记录。
            recovery = {key for key, change in skill_refs.items() if change.selected and change.action == '查回'}
            required = set(skill_refs) - recovery | dependencies
            if existing_flows or transfers:
                required.add(PLATFORM)
            recoveries = {publisher.config_path: recovery}
            if direct:
                required.update(direct.dependencies)
                recoveries.setdefault(direct_client.config_path, set()).update(direct.recoveries)
            lock_packages(locks, clients, required, recoveries)
        elif proxy:
            locks.enter_context(release_lock(publisher))
        if context:
            sync_context(publisher, context)
        if direct:
            direct.before_import()
        if proxy and (regular or direct):
            proxy.recheck()
        if empty_workspace and project_scope(*clients):
            raise CommandError('确认期间工作区项目范围变化，请重新运行 apply')
        confirmed = {}
        if skill_refs:
            if skill_receipts(publisher) != (path, previous):
                raise CommandError('Skill 回执已变化，请重新预览')
            confirmed = apply_skills(client, skill_refs, sources, path, previous, transfer=transfer)
        if direct:
            direct.install(confirmed)
        if squad_change.selected or any(d['key'] == squad['key'] for d, _ in chosen_flows):
            apply_fields(client)
        if agent_refs and (skill_changes or direct):
            recheck_agents(client, roles, [agents[key] for key in sorted(agent_refs)])
        skill_ids = binding_ids(client, dependencies, confirmed, path, previous)
        if context:
            sync_context(publisher, context, write=True)
        agent_ids.update(apply_agents(client, roles, agent_changes, rebind, prepared, skill_ids, targets))

        if proxy:
            proxy.update()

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
                           transfers=transfers.get((workflow_change.current or {}).get('id')))
            detail = f'{workflow_change.name} · {workflow_change.version_label()}'
            print(f'Workflow  {action_line(workflow_change.action, detail)}')
    print('本批写入已回读。')


def main():
    started = monotonic()
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog='./workbench multica', description='装配当前 Multica 工作区',
                                     allow_abbrev=False)
    actions = parser.add_subparsers(dest='action', required=True)
    plan = actions.add_parser('plan', allow_abbrev=False, help='按本地内容只读盘点和生成发布计划',
                              description='只读核对全部在用项目，列出待变更项和阻断项。')
    apply = actions.add_parser('apply', allow_abbrev=False, help='安装、升级组件或切换执行机，确认后写入并回读',
                               description='选择要安装、升级的组件或要切换执行机的 Agent，核对变更后确认发布。')
    for command in (plan, apply):
        command.add_argument('--feitato', action='store_true', help='仅核对本机 Feitato 双端与可接入的 General 项目')
    args = parser.parse_args()
    try:
        snapshot = config_snapshot()
        roles = agent_configs('codex')
        workflow = workflow_config(roles)
        squad = squad_config(roles)
        sources = workspace_skill_sources(roles)
        if args.feitato:
            from lib.feitato_projects import configure
            configure(Multica(purpose='本机 Feitato'), snapshot, roles, sources, workflow, lock_packages,
                      write=args.action == 'apply')
            return 0
        versions = skill_versions(sources)
        if args.action == 'plan':
            from lib.release_apply import inspect_plan
            client = ReleaseClient(Multica(purpose=None))
            check_config(snapshot)
            inspect_plan(client, roles, sources, versions, squad, workflow,
                         started=started)
            return 0
        client = Multica()
        check_config(snapshot)
        publish(client, roles, sources, versions, squad, [workflow, declarations()[1]], started=started)
    except (ValueError, OSError, EOFError, KeyError, TypeError, subprocess.SubprocessError) as error:
        action = '只读计划未通过' if args.action == 'plan' else '配置发布失败'
        print(f'Multica {action}（{error}）', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
