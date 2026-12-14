"""读取工作区状态并交互选择发布动作。"""
from dataclasses import dataclass
import re

from lib.agents import agent_identity, resolve_agent
from lib.cli import CommandError
from lib.skills import resolve_skill
from lib.squads import resolve_squad, squad_identity
from lib.workflow import resolve_workflow, workflow_version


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

    @property
    def selectable(self):
        return self.action in ('新建', '升级', '登记并升级')

    @property
    def automatic(self):
        return self.action in ('新建', '升级')

    def assess(self, current, installed, *, managed=True, archived=False):
        self.current, self.installed = current, installed
        if current is None:
            self.action, self.reason = '新建', '工作区尚无此对象'
        elif installed is not None and installed > self.version:
            self.action, self.reason = '跳过', '线上版本较新'
        elif archived:
            self.action, self.reason = '登记并升级', '已归档，选择后会恢复原 UUID'
        elif installed == self.version:
            self.action, self.reason = '跳过', '版本相同，可复用'
        elif managed:
            self.action = '升级'
            self.reason = '版本可升级' if installed is not None else '为现有 Kit 对象登记发布版本'
        else:
            self.action, self.reason = '登记并升级', '同名旧对象缺少 Kit 发布标记，需手动选择'

    def block(self, reason):
        self.action, self.reason, self.selected = '受阻', reason, False

    def brief(self):
        if self.current and self.installed is None:
            version = f'线上版本未登记 → v{self.version}'
        elif self.current:
            version = f'线上 v{self.installed} · 仓库 v{self.version}'
        else:
            version = f'仓库 v{self.version}'
        identity = f' · {self.current["id"]}' if self.current else ''
        return f'{self.name} · {self.action} · {version}{identity} · {self.reason}'


def inspect_workspace(client, roles, versions, previous, squad, workflow):
    skill_rows = client('skill', 'list')
    skills, receipts = {}, {}
    for key, version in sorted(versions.items()):
        change = skills[key] = Change(key, key, version)
        try:
            current, receipt = resolve_skill(client, skill_rows, key, previous)
            if receipt:
                receipts[key] = receipt
            change.assess(current, receipt['version'] if receipt else None)
        except CommandError as error:
            change.block(str(error))

    agent_rows = client('agent', 'list', '--include-archived')
    agents = {}
    for key, desired in roles.items():
        change = agents[key] = Change(key, desired['name'], desired['version'])
        try:
            current = resolve_agent(client, agent_rows, key, desired)
            role, version = agent_identity(current or {})
            change.assess(current, version, managed=role == key, archived=bool((current or {}).get('archived_at')))
            missing = [name for name in desired['workspace_skills'] if skills[name].action == '受阻']
            if change.selectable and missing:
                change.block(f'所需工作区 Skill 受阻：{", ".join(missing)}')
        except CommandError as error:
            change.block(str(error))

    groups = {}
    for label, definition, resolve, get_version in (
        ('Squad', squad, resolve_squad, lambda row: squad_identity(row)[1]),
        ('Workflow', workflow, resolve_workflow, workflow_version),
    ):
        key = definition['key']
        change = Change(key, definition['name'], definition['version'])
        groups[label] = {key: change}
        try:
            current = resolve(client, definition)
            managed = label == 'Workflow' or not current or bool(
                squad_identity(current)[0] or definition.get('id'))
            change.assess(current, get_version(current) if current else None, managed=managed)
        except CommandError as error:
            change.block(str(error))
    return skills, agents, groups['Squad'], groups['Workflow'], receipts


def read_selection(prompt):
    try:
        return input(prompt).strip().casefold()
    except (EOFError, KeyboardInterrupt):
        return None


def choose_items(options, defaults, label):
    if not options:
        return set()
    while True:
        choice = read_selection(f'{label}（回车接受默认，all 全选，none 清空，或输入序号）：')
        if choice is None:
            return None
        if not choice:
            return set(defaults)
        if choice == 'all':
            return set(options)
        if choice == 'none':
            return set()
        numbers = re.split(r'[\s,，]+', choice)
        if all(number in options for number in numbers):
            return set(numbers)
        print('请输入列表中的序号，多个序号用空格或逗号分隔。')


def choose_group(label, changes):
    print(f'\n{label}')
    options, defaults = {}, set()
    for change in changes.values():
        if change.selectable:
            number = str(len(options) + 1)
            options[number] = change
            if change.automatic:
                defaults.add(number)
            print(f'  {number}. [{"x" if change.automatic else " "}] {change.brief()}')
        else:
            print(f'     {change.brief()}')
    chosen = choose_items(options, defaults, f'选择 {label}')
    if chosen is None:
        return False
    for number in chosen:
        options[number].selected = True
    return True


def include_dependencies(skills, agents, roles, squads, squad, workflows, workflow):
    squad_roles = set(squad['members'])
    workflow_roles = {step['handler']['id'] for step in workflow['steps'] if step.get('handler')}
    for change, required in ((squads[squad['key']], squad_roles), (workflows[workflow['key']], workflow_roles)):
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
                missing.append(dependency.name)
        if missing:
            change.block(f'缺少已登记且可用的 Agent，请先选择新建、登记或恢复：{", ".join(missing)}')
            print(change.brief())
            continue
        for key in sorted(required):
            dependency = agents[key]
            if dependency.action == '新建' and not dependency.selected:
                dependency.selected = True
                print(f'依赖 {change.name} → 新建 Agent {dependency.name}')
            elif not dependency.selected:
                print(f'依赖 {change.name} → 复用 Agent {dependency.name}（{dependency.current["id"]}）')
    for key, change in agents.items():
        if not change.selected:
            continue
        for name in roles[key]['workspace_skills']:
            dependency = skills[name]
            if dependency.action == '新建' and not dependency.selected:
                dependency.selected = True
                print(f'依赖 Agent {change.name} → 新建工作区 Skill {name}')


def choose_rebind(agents):
    options = {}
    for key, change in agents.items():
        if not change.current or (change.current.get('archived_at') and not change.selected):
            continue
        if change.selected or change.installed == change.version:
            number = str(len(options) + 1)
            options[number] = key
    if not options:
        return set()
    print('\nAgent · 切换 Runtime（独立于升级，默认不选）')
    for number, key in options.items():
        change = agents[key]
        print(f'  {number}. [ ] {change.name} · 当前 Runtime {change.current.get("runtime_id") or "未绑定"}')
    chosen = choose_items(options, (), '选择要切换 Runtime 的 Agent')
    return {options[number] for number in chosen} if chosen is not None else None
