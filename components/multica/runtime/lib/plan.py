"""读取工作区状态并交互选择发布动作。"""
from dataclasses import dataclass
import re

from lib.agents import agent_identity, resolve_agent
from lib.bindings import require
from lib.cli import CommandError
from lib.config import MAINTAINER, concurrency_problem, maintainer_limit
from lib.release_reads import parallel
from lib.skills import SkillPlan, plan_skill
from lib.squads import resolve_squad, squad_identity
from lib.terminal import action_line, table
from lib.workflow import resolve_workflow, workflow_agents, workflow_version


@dataclass
class Change:
    key: str
    name: str
    version: int
    current: dict | None = None
    installed: int | None = None
    action: str = ''
    reason: str = ''
    selected: bool = False
    required: bool = False
    package_plan: SkillPlan | None = None

    @property
    def selectable(self):
        return self.automatic or self.action == '登记并升级'

    @property
    def automatic(self):
        return self.action in ('新建', '升级', '查回')

    @property
    def full_only(self):
        return self.action in ('同版更新', '随全量升级')

    def assess(self, current, installed, *, managed=True, archived=False):
        self.current, self.installed = current, installed
        if current is None:
            self.action = '新建'
        elif installed is not None and installed > self.version:
            self.action, self.reason = '跳过', f'已高于 v{self.version}'
        elif archived:
            self.action, self.reason = '登记并升级', '已归档，选择后恢复'
        elif installed == self.version:
            self.action, self.reason = '跳过', '版本相同，可复用'
        elif managed:
            self.action = '升级'
            if installed is None:
                self.reason = '为现有 Kit 对象登记发布版本'
        else:
            self.action, self.reason = '登记并升级', '同名旧对象缺少 Kit 发布标记，需手动选择'

    def block(self, reason):
        self.action, self.reason, self.selected = '受阻', reason, False

    def version_label(self):
        if not self.current:
            return f'v{self.version}'
        previous = f'v{self.installed}' if self.installed is not None else '未登记'
        if self.action in ('升级', '登记并升级', '随全量升级') and self.installed != self.version:
            return f'{previous} → v{self.version}'
        return previous


def check_role_upgrade(key, role, row):
    identity, version = agent_identity(row)
    require(identity == key and version, '同名角色缺少 Kit 登记或版本，请核实归属后在 apply 中登记')
    require(version <= role['version'], '线上角色版本更高，不能降级')
    require(not row.get('archived_at') and row.get('status') != 'disabled' and row.get('enabled') is not False,
            '原角色已归档或停用，请先核对原角色')
    require(row.get('runtime_bound'), '原角色未绑定执行机，请在 apply 中核对绑定')


def inspect_workspace(client, roles, versions, previous, squad, workflow, workflow_rows=None, *,
                      sources=None):
    skill_rows = client('skill', 'list') if sources is not None else []

    def inspect(key):
        change = Change(key, key, versions[key])
        try:
            if sources is not None:
                plan_skill(client, skill_rows, change, sources[key], previous)
        except CommandError as error:
            change.block(str(error))
        return change

    skills = {item.key: item for item in parallel(inspect, sorted(versions), limit=8)}
    agent_rows = client('agent', 'list', '--include-archived')
    agents = {}
    for key, desired in roles.items():
        change = agents[key] = Change(key, desired['name'], desired['version'])
        try:
            current = resolve_agent(client, agent_rows, key, desired)
            role, version = agent_identity(current or {})
            change.assess(current, version, managed=role == key, archived=bool((current or {}).get('archived_at')))
            if key == MAINTAINER and current is not None:
                problem = concurrency_problem(current, maintainer_limit(desired))
                if problem:
                    change.block(problem + '，保留现场设置')
            required = desired['workspace_skills']
            missing = [name for name in required if skills[name].action == '受阻']
            updates = [name for name in required if skills[name].full_only]
            if change.selectable and missing:
                change.block(f'所需工作区 Skill 受阻：{", ".join(missing)}')
            elif change.selectable and updates:
                if current:
                    check_role_upgrade(key, desired, current)
                change.action = '随全量升级'
                change.reason = f'依赖 Skill 同版更新：{", ".join(updates)}'
        except CommandError as error:
            change.block(str(error))

    if workflow_rows is None and workflow:
        workflow_rows = client('workflow', 'list')
    groups = {'Squad': {}, 'Workflow': {}}
    for label, definition, resolve, get_version in (
        ('Squad', squad, resolve_squad, lambda row: squad_identity(row)[1]),
        *(('Workflow', item, resolve_workflow, workflow_version) for item in workflow),
    ):
        key = definition['key']
        change = Change(key, definition['name'], definition['version'])
        groups[label][key] = change
        try:
            if label == 'Workflow':
                current = resolve(client, definition, workflow_rows)
            else:
                current = resolve(client, definition)
            if key == 'kit-general' and any((f.get('description') or '').endswith(
                    '[workbench workflow key: project-maintenance]') for f in workflow_rows):
                change.block('原流程仍在工作区，须按 General 维护规程分批切换')
                continue
            managed = label == 'Workflow' or not current or bool(
                squad_identity(current)[0] or definition.get('id'))
            change.assess(current, get_version(current) if current else None, managed=managed)
        except CommandError as error:
            change.block(str(error))
    return skills, agents, groups['Squad'], groups['Workflow']


def read_selection(prompt):
    try:
        return input(prompt).strip().casefold()
    except (EOFError, KeyboardInterrupt):
        return None


def choose_items(options, defaults, label, *, optional=()):
    if not options and not optional:
        return set(), True
    select_all = 'all 选常规项' if optional else 'all 全选'
    while True:
        choice = read_selection(f'{label}（回车接受默认，{select_all}，none 清空，或输入序号）：')
        if choice is None:
            raise CommandError('选择中断，已取消发布，未写入')
        if not choice:
            return set(defaults), True
        if choice == 'all':
            return set(options), False
        if choice == 'none':
            return set(), False
        numbers = re.split(r'[\s,，]+', choice)
        if all(number in options or number in optional for number in numbers):
            return set(numbers), False
        print('请输入可选序号，多个序号用空格或逗号分隔。')


def numbered_changes(changes):
    ordered = sorted(changes.values(), key=lambda c: (not c.selectable, not c.full_only))
    return enumerate(ordered, 1)


def choose_group(label, changes, *, runtime_name=None, optional=None):
    print(f'\n{label}')
    options, defaults = {}, set()
    optional = optional or {}
    width = len(str(len(changes) + len(optional)))
    for number, change in numbered_changes(changes):
        if change.selectable:
            options[str(number)] = change
            if change.automatic:
                defaults.add(str(number))
        mark = 'x' if change.automatic else ' ' if change.selectable else '-'
        if change.full_only:
            mark = '↻'
        binding = ''
        if runtime_name:
            if change.current:
                binding = f' · Runtime {runtime_name(change.current.get("runtime_id"))}'
            elif change.action == '新建':
                binding = ' · Runtime 待选'
        reason = f' · {change.reason}' if change.reason else ''
        detail = f'{change.name} · {change.version_label()}{binding}{reason}'
        print(f'  {number:>{width}}. [{mark}] {action_line(change.action, detail, align=True)}')
    extra = {}
    for number, (key, name) in enumerate(optional.items(), len(changes) + 1):
        extra[str(number)] = key
        print(f'  {number:>{width}}. [ ] 选装  {name} · 仅按序号选择')
    chosen, default = choose_items(options, defaults, f'选择 {label}', optional=extra)
    for number in chosen.intersection(options):
        options[number].selected = True
    return default, {extra[number] for number in chosen.intersection(extra)}


def choose_missing_agents(label, missing):
    print(f'\n{label}缺少已登记且可用的 Agent')
    for change in missing:
        detail = f'{change.name} · {change.version_label()} · {change.reason}'
        print(f'  {action_line(change.action, detail)}')
    can_add = all(change.selectable for change in missing)
    if can_add:
        print('补选后，发布时会更新以上角色的配置和技能，并恢复其中已归档的角色。')
    else:
        print('存在不可选的 Agent，需先解决上述问题再重新运行 apply。')
    prompt = '输入 add 补选以上所有 Agent，' if can_add else ''
    while True:
        choice = read_selection(f'{prompt}输入 skip 仅跳过 {label}，回车取消本次发布：')
        if not choice or choice == 'cancel':
            return None
        if choice == 'skip' or (choice == 'add' and can_add):
            return choice
        print('无法识别此选择。')


def include_dependencies(skills, agents, roles, squads, squad, workflows, workflow):
    skipped = []
    dependencies = [('Squad', squads[squad['key']], squad['members'])]
    for item in workflow:
        dependencies.append(('Workflow', workflows[item['key']], workflow_agents(item)))
    for kind, change, required in dependencies:
        if not change.selected:
            continue
        missing = []
        for key in sorted(required):
            dependency = agents[key]
            if dependency.selected or dependency.action == '新建':
                continue
            current = dependency.current or {}
            role, version = agent_identity(current)
            if role != key or version is None or current.get('archived_at'):
                missing.append(dependency)
        if missing:
            label = f'{kind}「{change.name}」'
            choice = choose_missing_agents(label, missing)
            if choice is None:
                return None
            if choice == 'skip':
                change.selected = False
                skipped.append(label)
                continue
            for dependency in missing:
                dependency.selected = dependency.required = True
        for key in sorted(required):
            dependency = agents[key]
            if dependency.action == '新建' and not dependency.selected:
                dependency.selected = dependency.required = True
    for key, change in agents.items():
        if not change.selected:
            continue
        for name in roles[key]['workspace_skills']:
            dependency = skills[name]
            if dependency.action == '新建' and not dependency.selected:
                dependency.selected = dependency.required = True
    return skipped


def choose_rebind(client, agents, *, repair=False):
    options, rows, same = {}, [], {}
    eligible = 0
    client.load_runtimes()
    for number, change in numbered_changes(agents):
        if change.action == '受阻' or change.full_only or not change.current or (
                change.current.get('archived_at') and not change.selected):
            continue
        if not change.selected and change.installed != change.version:
            continue
        eligible += 1
        current = change.current.get('runtime_id')
        targets = [key for key in client.runtime_candidates if key != current]
        if repair and current in client.runtime_candidates:
            same[str(number)] = change.key
        if not targets:
            continue
        options[str(number)] = change.key
        rows.append((number, change.name, client.runtime_name(current),
                     '、'.join(client.runtime_name(key) for key in targets)))
    if not eligible:
        return (), False
    print('\n切换执行机（Runtime）')
    if not options:
        if client.runtime_lookup_error is not None:
            print('未能完整获取执行机清单，请检查 CLI 连接。保留现有绑定。')
        elif not client.runtime_candidates:
            print('本工作区没有可用的本机在线 Codex Runtime，跳过切换。')
        else:
            name = client.runtime_name(next(iter(client.runtime_candidates)))
            print(f'唯一可用的本机在线 Codex Runtime 为 {name}。')
            print(f'{eligible} 个 Agent 均已绑定此执行机，没有其他可切换目标。')
    else:
        print('仅列出有其他可用本机 Codex 执行机的 Agent。回车保留原绑定。')
        table(('序号', 'Agent', '当前 Runtime', '可切换到'), rows)
        chosen, _ = choose_items(options, (), '选择要切换 Runtime 的 Agent')
        if chosen:
            return tuple(key for number, key in options.items() if number in chosen), False
    if not same or client.runtime_lookup_error is not None:
        return (), False
    print('只同步当前执行机的本机 Skill 启用策略，保留绑定和工作区挂载。')
    table(('序号', 'Agent', '当前 Runtime'), [(number, agents[key].name,
          client.runtime_name(agents[key].current['runtime_id'])) for number, key in same.items()])
    chosen, _ = choose_items(same, (), '选择要同步本机技能的 Agent')
    return tuple(key for number, key in same.items() if number in chosen), True


def print_group_plan(label, changes):
    selected = [change for change in changes.values() if change.selected]
    if not selected:
        return
    print(f'  {label}（{len(selected)} 项）')
    for change in selected:
        required = ' · 依赖' if change.required else ''
        detail = f'{change.name} · {change.version_label()}{required}'
        if plan := change.package_plan:
            before = plan.before['manifest'][:12] + ' → ' if plan.before else ''
            detail += f' · {plan.count} 项 · SHA-256 {before}{plan.target[:12]}'
        print(f'    {action_line(change.action, detail, align=True)}')


def print_agent_plan(changes, roles, rebind, targets, runtime_name):
    if not changes:
        return
    print(f'  Agent（{len(changes)} 项）')
    for key, change in changes.items():
        role = roles[key]
        print(f'    {change.name}')
        if change.selected:
            detail = ' · 依赖' if change.required else ''
            if (change.current or {}).get('archived_at'):
                detail += ' · 恢复归档'
            print(f'      {action_line(change.action, change.version_label() + detail)}')
        current = (change.current or {}).get('runtime_id')
        target = targets[key]
        if key in rebind and current != target:
            detail = f'Runtime {runtime_name(current)} → {runtime_name(target)}'
            print(f'      {action_line("覆盖", detail)}')
        elif key in rebind:
            print(f'      Runtime  {runtime_name(target)} · 重新同步本机 Skill')
        else:
            print(f'      Runtime  {runtime_name(target)}')
        inherited = f'继承，禁用 {len(role["forbidden"])} 项' if role['inherit_runtime_skills'] else '全部禁用'
        mounts = f'工作区 Skill {len(role["workspace_skills"])} 项 · ' if change.selected else ''
        print(f'      {mounts}本机 Skill {inherited}')
