"""本机双端复装和所选项目接入。只更改明确选中的负责人、流程或新设备工作树。"""
from contextlib import ExitStack
from dataclasses import dataclass, replace
import json
from pathlib import Path
import os
import subprocess
from tempfile import NamedTemporaryFile

from lib.bindings import digest, require
from lib.config import agent_configs, check_config
from lib.engineering_check import engineering_tag
from lib.feitato import prepare_feitato
from lib.feitato_pair import PROVIDERS, installed_pair, pair_device, resource_kind
from lib.local_project import local_plan
from lib.maintenance import release_lock
from lib.maintenance_release import definition, index, issues, validate_flow
from lib.plan import choose_items, read_selection
from lib.release_reads import parallel
from lib.release_verify import effective_flow
from lib.skills import skill_receipts
from lib.workflow import resolve_workflow


def check_clients():
    """只核对 CLI 的登录状态和模型清单，不读取配置或发送模型请求。"""
    model = agent_configs('qoder', directory='optional')['feitato']['model']
    print('核对本机 Codex 登录和 Qoder 自定义模型清单…', flush=True)
    for cmd in (['codex', 'login', 'status'], ['qodercli', '--list-models']):
        try:
            result = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=150)
        except (OSError, subprocess.SubprocessError):
            raise ValueError(f'无法在本机核对 {cmd[0]}，请在运行 daemon 的用户下配置 CLI') from None
        require(result.returncode == 0, f'请在本机核对 {cmd[0]} 登录和模型')
        if cmd[0] == 'qodercli':
            lines = [s for s in result.stdout.splitlines() if f'({model})' in s or s.strip() == model]
            require(len(lines) == 1 and not any(v in lines[0].lower() for v in ('不可选', 'unavailable', 'disabled')),
                    f'请先在 Qoder 的 /model 中配置可用的百炼 Token Plan 模型 {model}')


def project_facts(project):
    return {k: project.get(k) for k in (
        'id', 'workspace_id', 'title', 'status', 'archived_at', 'visibility', 'description', 'description_revision',
        'lead_type', 'lead_id', 'workflow_id', 'resource_count', 'checkin_enabled')}


@dataclass(frozen=True)
class Route:
    project: dict
    resources: dict
    kind: str
    target: str
    lead: str
    warning: str
    backlog: tuple = ()

    @property
    def pid(self):
        return self.project['id']

    @property
    def switch(self):
        return self.project['workflow_id'] != self.target

    @property
    def assign(self):
        return (self.project['lead_type'], self.project['lead_id']) != ('agent', self.lead)

    def actions(self):
        return '、'.join(text for needed, text in (
            (self.kind == 'missing', '添加本机工作树'), (self.assign, '设置负责人'),
            (self.switch, 'Default 切换到 General')) if needed)


def check_tree(raw):
    path = Path(raw).expanduser()
    require(path.is_absolute() and path.is_dir() and path.resolve() == path, '请指定无软链接的现有仓库根目录')
    result = subprocess.run(['git', '--no-optional-locks', '-C', str(path), 'rev-parse', '--show-toplevel', 'HEAD'],
                            capture_output=True, text=True, timeout=15, env={
                                k: v for k, v in os.environ.items() if not k.startswith('GIT_')})
    require(result.returncode == 0 and result.stdout.splitlines()[:1] == [str(path)], '本机工作树须为已提交的 Git 仓库根')
    return str(path)


def check_switch(client, pid, target):
    count = len(issues(client, pid))
    test = client('project', 'workflow', 'set', pid, target, '--dry-run')
    plan = test.get('plan') or {}
    require(test.get('dry_run') is True and plan.get('affected_issues') == 0 and plan.get('required') == []
            and plan.get('total_issues') == count == sum(r['issue_count'] for r in plan['unchanged']),
            '原流程切换会改动工单或需要映射，保留原绑定')


def general(client, flows):
    spec = definition()
    target = resolve_workflow(client, spec, list(flows.values()))
    if not target:
        print('工作区没有 General。Chat 可独立使用，接入项目前请在常规 apply 中先安装 General。')
        return None
    validate_flow(target, spec)
    return target['id']


def wake_snapshot(wake):
    # 条件检查自动更新两个调度时间。用户规则、版本、触发计数和其他类型的时间字段仍须完全一致。
    if wake.get('kind') == 'event' and wake.get('condition'):
        return digest({k: v for k, v in wake.items() if k not in ('next_fire_at', 'updated_at')})
    return digest(wake)


def protected_backlog(client, pid, previous):
    """旧指派只允许保留静止的 Backlog。核对其唤醒，绝不改派或豁免 project-run。"""
    waiting = []
    for iid, row in sorted(issues(client, pid).items()):
        if (row.get('assignee_type') != 'agent' or row.get('assignee_id') != previous
                or row['status'] in ('done', 'cancelled')):
            continue
        require(row['status'] == 'backlog' and not client('issue', 'runs', iid, '--active'),
                '旧负责人仍有待执行或恢复的原卡，保留其受保护入口')
        wakes = client('issue', 'wakeup', 'list', iid) or []
        require(all(w['issue_id'] == iid and w['workspace_id'] == client.workspace for w in wakes),
                '原卡的唤醒归属不明')
        waiting.append((digest(row), sorted(wake_snapshot(w) for w in wakes),
                        sum(w.get('enabled') is not False for w in wakes)))
    return tuple(waiting)


def inspect_route(client, pid, daemon, lead, target, *, flows=None):
    if flows is None:
        flows = index(client, client('workflow', 'list'))
    validate_flow(flows[target], definition())
    p, binding, resources = parallel(lambda args: client(*args), [
        ('project', 'get', pid), ('project', 'workflow', 'get', pid), ('project', 'resource', 'list', pid)])
    require(p['id'] == pid and p['workspace_id'] == client.workspace and not p.get('archived_at')
            and p['status'] in ('planned', 'in_progress'), '项目已停用或归属变化')
    flow = effective_flow(p, binding, flows)
    require(flow['id'] == target or binding['uses_default'], '只接入 General 或无自动处理人的 Default')
    if binding['uses_default']:
        check_switch(client, pid, target)
    kind = resource_kind(client, p, resources, daemon)
    warning = ''
    backlog = ()
    if kind == 'in_place':
        if p['visibility'] != 'private':
            warning = '保留工作区可见性，仅接入负责人，project-run 仍拒绝本机业务命令'
        else:
            require(not local_plan(client, p, resources, daemon).difference(), '请先核对独立副本的 project-run')
            if p.get('lead_type') == 'agent' and p.get('lead_id') != lead:
                backlog = protected_backlog(client, pid, p['lead_id'])
                if backlog:
                    warning = (f'保留旧指派 Backlog {len(backlog)} 张和已启用唤醒 {sum(r[2] for r in backlog)} 条，'
                               '唤醒后仍拦截旧负责人的 project-run 命令')
    if kind == 'worktree':
        ref, = [r['resource_ref'] for r in resources if r['resource_type'] == 'local_directory'
                and r['resource_ref']['daemon_id'] == daemon]
        check_tree(ref['local_path'])
    return Route(project_facts(p), index(client, resources), kind, target, lead, warning, backlog)


def read_projects(client, daemon, lead, engineering):
    flows = index(client, client('workflow', 'list'))
    target = general(client, flows)
    if not target:
        return {}, []
    items = index(client, client('project', 'list'))
    ids = []
    for pid, p in items.items():
        if p.get('archived_at') or p.get('status') not in ('planned', 'in_progress'):
            continue
        flow = flows.get(p.get('workflow_id'))
        if flow and engineering_tag(flow, engineering) is not None:
            print(f"保留工程四席 · {p['title']}")
        elif p.get('workflow_id') and not (flow and (flow['is_default'] or flow['id'] == target)):
            print(f"保留其他流程 · {p['title']}")
        else:
            ids.append(pid)

    def preview(pid):
        try:
            return inspect_route(client, pid, daemon, lead, target, flows=flows)
        except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
            return f"{items[pid]['title']} · {error}"

    available, blocked = {}, []
    for item in parallel(preview, ids):
        if isinstance(item, str):
            blocked.append(item)
            print('不可选 · ' + item)
            continue
        if item.kind == 'remote':
            print(f"保留其他设备的受保护副本 · {item.project['title']}")
            continue
        number = str(len(available) + 1)
        available[number] = item
        print(f"{number}. {item.project['title']} · {item.kind} · {item.actions() or '已就绪'}"
              + (f' · {item.warning}' if item.warning else ''))
    return available, blocked


def add_tree(client, route, daemon, path):
    require(route.kind == 'missing', '本机已有项目资源或项目不使用工作树')
    path = check_tree(path)
    client('project', 'resource', 'add', route.pid, '--type', 'local_directory', '--daemon-id', daemon,
           '--local-path', path, '--execution-mode', 'worktree', output=False)
    current = inspect_route(client, route.pid, daemon, route.lead, route.target)
    expected = dict(route.project, resource_count=len(route.resources) + 1)
    additions = current.resources.keys() - route.resources.keys()
    require(len(additions) == 1 and current.project == expected and current.kind == 'worktree'
            and all(current.resources.get(k) == v for k, v in route.resources.items())
            and current.resources[next(iter(additions))]['resource_ref']['local_path'] == path,
            '新设备工作树回读不符，请查回原项目')
    return current


def apply_one(client, route, daemon, path=None):
    def readback(expected):
        require(inspect_route(client, route.pid, daemon, route.lead, route.target) == expected,
                '项目、负责人、流程或资源与预览不符，请查回原项目')

    readback(route)
    if route.kind == 'missing':
        route = add_tree(client, route, daemon, path)
    if route.assign:
        previous = route.project['lead_id']
        # CLI 0.15 和 0.17 的 project update 共用 matchAssignee，完整 UUID 优先于名称。
        client('project', 'update', route.pid, '--lead', route.lead, output=False)
        if route.backlog:
            require(protected_backlog(client, route.pid, previous) == route.backlog,
                    '切换期间原卡或唤醒已变化，请查回原项目')
            route = replace(route, backlog=(), warning='')
        route = replace(route, project=dict(route.project, lead_type='agent', lead_id=route.lead))
        readback(route)
    if route.switch:
        client('project', 'workflow', 'set', route.pid, route.target, output=False)
        route = replace(route, project=dict(route.project, workflow_id=route.target))
        readback(route)
    print(f"已回读 {route.project['title']} · General · {route.kind}", flush=True)


def save_before(client, selected):
    with NamedTemporaryFile(dir=client.config_path.parent, prefix='feitato-projects-', suffix='.json',
                            mode='w', delete=False) as stream:
        json.dump(dict(server=client.server, workspace=client.workspace, projects=[
            dict(id=r.pid, lead_id=r.project['lead_id'], lead_type=r.project['lead_type'],
                 workflow_id=r.project['workflow_id'], visibility=r.project['visibility'],
                 resources={k: digest(v) for k, v in r.resources.items()}) for r in selected]), stream)
        stream.flush()
        os.fsync(stream.fileno())
        print(f'原绑定已保存在当前 CLI profile 旁的 {Path(stream.name).name}', flush=True)


def connect(client, targets, engineering, snapshot, *, write, clients_checked=False):
    daemon, pair = installed_pair(client, targets)
    lead = pair['codex']
    print(f"项目负责人 {lead['name']} · {lead['model']}，另一入口 {pair['qoder']['name']} · {pair['qoder']['model']}")
    options, blocked = read_projects(client, daemon, lead['id'], engineering)
    if not write:
        require(not blocked, '部分项目未通过本机检查，应用时只可选择已核实的项目')
        return
    if not options and not blocked:
        print('本机双端已就绪，无可选项目。')
        return
    if not any(r.actions() for r in options.values()):
        require(not blocked, '仍有不可选的项目')
        print('可选项目已就绪，无需写入。')
        return
    keys, _ = choose_items(options, (), '仅选择在本机接入的项目')
    selected = [r for key, r in options.items() if key in keys and r.actions()]
    if not selected:
        print('没有选中的项目变更。')
        return
    paths = {}
    for r in selected:
        if r.kind == 'missing':
            raw = input(f"{r.project['title']} · 请核对仓库来源并输入本机独立 Git 副本的绝对路径：").strip()
            paths[r.pid] = check_tree(raw)
        print(f"{r.project['title']} · {r.project['lead_id'] or '未设置'} → {lead['id']} · {r.actions()}"
              + (f' · {paths[r.pid]}' if r.pid in paths else '') + (f' · {r.warning}' if r.warning else ''))
    print('只切换上述项目。新的未指派 Todo 由项目负责人接手，保留旧工单及指派，不迁移旧执行机凭据。')
    if read_selection('确认接入上述项目？[y/N] ') not in ('y', 'yes'):
        print('已取消项目变更。')
        return
    if not clients_checked:
        check_clients()
    with release_lock(client):
        check_config(snapshot)
        save_before(client, selected)
        for route in selected:
            check_config(snapshot)
            require(installed_pair(client, targets) == (daemon, pair), '双端配置已变化')
            apply_one(client, route, daemon, paths.get(route.pid))
        require(installed_pair(client, targets) == (daemon, pair), '双端配置已变化，请查回原项目')
        print(f'已核对 {len(selected)} 个选中项目。')


def configure(client, snapshot, roles, sources, engineering, lock_packages, *, write):
    targets = {kind: client.choose_runtime(provider=kind) for kind in PROVIDERS}
    primary, second = (client.for_runtime(uid) for uid in targets.values())
    client = primary
    device = pair_device(client, targets, index(client, client('runtime', 'list')))
    if primary.config_path != second.config_path:
        print('两个连接的安装回执分别保管。缺少入口时先用 apply 在各连接单独选装。')
        require(installed_pair(primary, targets) == installed_pair(second, targets), '两个连接的双端配置不一致')
        return connect(client, targets, engineering, snapshot, write=write)
    path, state = skill_receipts(client)
    plan = prepare_feitato(client, targets, snapshot, sources, roles, path, state, {}, paired=True)
    if plan:
        if not write:
            print('下列为装配双端后的项目预览。实际接入前将重新核对。')
            _, blocked = read_projects(client, device[0], plan.existing_lead or '待创建', engineering)
            require(not blocked, '部分项目未通过本机检查')
            return
        if read_selection('确认仅装配以上双端及必要的挂载？[y/N] ') not in ('y', 'yes'):
            print('已取消装配。')
            return
        check_clients()
        with ExitStack() as locks:
            lock_packages(locks, [client], plan.dependencies, {client.config_path: plan.recoveries})
            require(pair_device(client, targets, index(client, client('runtime', 'list'))) == device,
                    '预览后执行机归属变化')
            plan.before_import()
            plan.install({})
    check_config(snapshot)
    connect(client, targets, engineering, snapshot, write=write, clients_checked=bool(plan))
