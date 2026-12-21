"""发布工作区工程 Workflow。"""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import UUID

from lib.cli import CommandError
from lib.maintenance_recovery import LEGACY_REGISTRATION, WAIT_HISTORY

WORKFLOW_KEY_PREFIX = '[workbench workflow key: '
VERSION_MARKER = re.compile(r'\[workbench workflow version: ([1-9][0-9]*)\]')
LEGACY_NAMES = {'kit-engineering': 'Feipi Agent Kit · 原生审查与交付'}
ROUTE_FIELDS = ('next_status_key', 'back_status_key')


def check_delivery_route(current, steps):
    def routes(items):
        result = []
        for step in items:
            key = step.get('status_key') or step['new_status']['key']
            handler = step.get('handler') or {}
            kind = handler.get('type', 'none')
            if step.get('route_by_instructions') or (kind == 'agent' and not handler.get('id')):
                raise CommandError('无法核实工程 Workflow 的固定路由和接手人')
            links = [step.get(k) for k in ROUTE_FIELDS]
            result.append((key, kind, handler.get('id'), *links))
        return result

    if routes(current['steps']) != routes(steps):
        raise CommandError('原工程 Workflow 的步骤、路由或接手人不符')


def visible_projects(flow):
    ids = flow.get('project_ids')
    if (not isinstance(ids, list) or not all(isinstance(key, str) and key.strip() for key in ids)
            or len(set(ids)) != len(ids)):
        raise CommandError('Workflow 项目关联回读不完整，请先核对可见项目，勿重绑')
    return sorted(ids)


def check_projects(current, flows, *details):
    # v0.15.0 的详情查询在可见性查询失败时可能少报项目，用列表独立查回。
    listed = [flow for flow in flows if flow['id'] == current['id']]
    before = visible_projects(current)
    if len(listed) != 1:
        raise CommandError('无法从列表核实 Workflow 项目关联，请先查回')
    for item in (listed[0], *details):
        if (not isinstance(item, dict) or item.get('id') != current['id']
                or item.get('workspace_id') != current.get('workspace_id')
                or visible_projects(item) != before):
            raise CommandError('无法确认 Workflow 项目关联未变，已停止发布，请先核对可见项目，勿重绑')


def retained_markers(flow):
    """沿用原流程已签发的登记依据。发布不为单卡重签，也不静默丢弃旧原件。"""
    prefixes = ('[wc1:', '[g1:', '[workbench wait checkpoint: ', '[workbench wait transfer: ')
    return [s for s in ((flow or {}).get('description') or '').splitlines() if s.startswith(prefixes)]


def has_transfer(flow):
    return any(s.startswith('[workbench wait transfer: ') for s in (flow.get('description') or '').splitlines())


def read_transfer_flows(client, protected):
    """从当前列表和原 ID 的详情重建接管范围，不凭预检时的指纹放行。"""
    listed = client('workflow', 'list')
    bound = {row['id'] for row in listed if row.get('project_ids') and has_transfer(row)}
    if bound != {flow['id'] for flow in protected}:
        raise CommandError('操作包引用的流程已变化')
    current = []
    for flow in protected:
        saved = client('workflow', 'get', flow['id'])
        check_projects(flow, listed, saved)
        row = next(item for item in listed if item['id'] == flow['id'])
        if (saved['workspace_id'] != client.workspace or not isinstance(saved['steps'], list)
                or any(row[key] != saved[key] for key in ('description', 'steps', 'is_default') if key in row)):
            raise CommandError('流程列表与详情不一致')
        current.append(dict(saved, project_ids=visible_projects(saved)))
    return current


def check_delivery_status(client, current, steps, catalog, row):
    flows = client('workflow', 'list') if current else []
    if current:
        check_projects(current, flows)
        if [r.get('steps') for r in flows if r['id'] == current['id']] != [current.get('steps')]:
            raise CommandError('工程流程在预览期间变化')
    existing = (current or {}).get('steps', [])
    if row is None:
        if existing:
            raise CommandError('状态目录缺少原工程 Workflow 的交付列')
        return
    if (row['key'] != 'delivery' or row['name'] != 'Delivery' or row.get('is_system')
            or sum(item['key'] == 'delivery' for item in catalog) != 1):
        raise CommandError('交付列必须为 delivery / Delivery，先完成受管迁移，禁止改名代替改键')
    if existing:
        check_delivery_route(current, steps)


def approved_transfer(client, flow, target, row, waiting, runs, rules):
    uid = row['id']
    card = client('issue', 'get', uid)
    if (not all(card[k] == row[k] for k in row) or card['assignee_type'] != 'agent'
            or card['blocked_count'] or not target):
        raise ValueError('未消费等待没有可核实的目标')
    plan = WAIT_HISTORY['transfer_plan'](client, card, flow, target, waiting, runs,
                                         datetime.now(timezone.utc), LEGACY_REGISTRATION)
    marker = plan['marker']
    # 只认独立复核后由发布方写入源流程的精确目标指纹。卡片元数据和候选参数不能授权。
    if ((flow.get('description') or '').splitlines().count(marker) != 1
            or client('issue', 'wakeup', 'list', uid) != rules or client('issue', 'runs', uid, '--active')
            or client('issue', 'get', uid) != card):
        raise ValueError('未消费等待缺少已复核接管指纹或在核对中变化')
    return [marker] + ([plan['checkpoint']] if plan.get('checkpoint') else [])


def check_release_window(client, flows, targets=None):
    """显式移交旧等待时核对来源、接手人与原始登记。"""
    checked, transfers = set(), {}
    for flow in flows:
        for pid in visible_projects(flow):
            if pid in checked:
                continue
            checked.add(pid)
            offset, total = 0, None
            seen = set()
            while True:
                page = client('issue', 'list', '--project', pid, '--include-closed', '--limit', '100',
                              '--offset', str(offset), '--fields',
                              'id,project_id,workspace_id,status,status_category,metadata,revision,assignee_id')
                if total is None:
                    total = page['total']
                if total != page['total'] or page['offset'] != offset:
                    raise CommandError('发布前工单分页漂移')
                for row in page['issues'] or []:
                    uid = row['id']
                    if row['project_id'] != pid or row['workspace_id'] != client.workspace or uid in seen:
                        raise CommandError('发布前工单归属或分页异常')
                    seen.add(uid)
                    if row.get('status_category') in ('done', 'closed') or row['status'] in ('done', 'cancelled'):
                        continue
                    rules = client('issue', 'wakeup', 'list', uid)
                    if (client('issue', 'runs', uid, '--active')
                            or any(w.get('enabled') is not False or w.get('paused_reason') for w in rules)):
                        raise CommandError('仍有在途 Run 或待核实等待，保留原入口，暂停相关发布')
                    if any(k == 'kit_external_wait' or k.startswith(('kit_external_wait.', 'kit_wait.'))
                           for k in row['metadata']):
                        try:
                            runs = client('issue', 'runs', uid)
                            waiting = WAIT_HISTORY['pending'](client, row, runs)
                            if waiting:
                                target = (targets or {}).get(flow['id'], flow.get('steps'))
                                markers = approved_transfer(client, flow, target, row, waiting, runs, rules)
                                transfers.setdefault(flow['id'], []).extend(markers)
                        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
                            raise CommandError(f'工单 {uid} 等待尚未核实，保留原入口。{exc}') from exc
                if not page['has_more']:
                    if len(seen) != page['total']:
                        raise CommandError('发布前工单清单不完整')
                    break
                if not page['issues'] or len(seen) >= total:
                    raise CommandError('发布前工单分页异常')
                offset = len(seen)
    return {fid: sorted(values) for fid, values in transfers.items()}


def plan_statuses(client, steps, current, expected=None):
    custom = [step['new_status'] for step in steps if step.get('new_status')]
    if not custom:
        return {}
    catalog = client('issue-status', 'list', '--include-archived')
    plan = {}
    for status in custom:
        key, name, category = status['key'], status['name'], status['category']
        delivery = key == 'delivery' and name == 'Delivery'
        matches = [row for row in catalog if row['key'] == key or
                   (not row.get('archived_at') and row['name'].casefold() == name.casefold())]
        allowed = {category, 'in_progress'} if category == 'started' else {category}
        row = matches[0] if matches else None
        if len(matches) > 1 or (row and (row.get('archived_at') or row['category'] not in allowed)):
            raise CommandError(f'状态目录中的名称或类别冲突：{name}')
        if delivery:
            check_delivery_status(client, current, steps, catalog, row)
        elif row and (row['key'] != key or row['name'] != name):
            raise CommandError('状态标识已被其他阶段占用')
        plan[key] = row
    if expected is not None and plan != expected:
        raise CommandError('状态目录在确认后发生变化，请重新运行 apply')
    return plan


def resolve_statuses(client, steps, current=None, expected=None):
    plan = plan_statuses(client, steps, current, expected)
    for step in steps:
        status = step.pop('new_status', None)
        if not status:
            continue
        key, name = status['key'], status['name']
        if not plan[key]:
            print(f'创建工作区状态：{name}（{key}）')
            created = client('issue-status', 'create', '--name', name, '--key', key,
                             '--category', status['category'], '--color', status['color'])
            if created['key'] != key:
                raise CommandError(f'创建的工作区状态键与声明不符：{key}')
        step['status_key'] = key


def step_settings(steps):
    return [(step['status_key'], (step.get('handler') or {}).get('type', 'none'),
             (step.get('handler') or {}).get('id'), step.get('instructions') or '',
             step.get('next_status_key') or '', step.get('back_status_key') or '') for step in steps]


def workflow_marker(definition):
    return f'{WORKFLOW_KEY_PREFIX}{definition["key"]}]'


def last_description_line(workflow):
    lines = (workflow.get('description') or '').rstrip().splitlines()
    return lines[-1] if lines else ''


def workflow_version(workflow):
    lines = (workflow.get('description') or '').rstrip().splitlines()
    marker = VERSION_MARKER.fullmatch(lines[-2]) if len(lines) > 1 else None
    return int(marker[1]) if marker and lines[-1].startswith(WORKFLOW_KEY_PREFIX) else None


def resolve_workflow(client, definition, workflows=None, *, project_baseline=None):
    if workflows is None:
        workflows = client('workflow', 'list')
    if project_baseline is not None:
        check_projects(project_baseline, workflows)
    marker = workflow_marker(definition)
    matches = [row for row in workflows if last_description_line(row) == marker]
    legacy_name = LEGACY_NAMES.get(definition['key'], '').casefold()
    if not matches and legacy_name:
        # 迁移旧版 apply 发布的对象，首次改声明名称时也沿用原 UUID。
        matches = [row for row in workflows if row['name'].casefold() == legacy_name
                   and not last_description_line(row).startswith(WORKFLOW_KEY_PREFIX)]
    if len(matches) > 1:
        raise CommandError(f'工作区中有多个 Workflow 对应 {definition["key"]}')
    workflow_id = str(UUID(matches[0]['id'])) if matches else None
    if any(row['name'].casefold() == definition['name'].casefold() and row['id'] != workflow_id
           for row in workflows):
        raise CommandError(f'工作区已有同名 Workflow：{definition["name"]}')
    if workflow_id is None:
        return None
    saved = client('workflow', 'get', workflow_id)
    if (not isinstance(saved, dict) or saved.get('id') != workflow_id
            or saved.get('workspace_id') != client.workspace
            or saved.get('is_default')):
        raise CommandError(f'无法核实此工作区的工程 Workflow：{definition["name"]}')
    projects = saved.get('project_ids')
    if (definition['key'] == 'kit-engineering' and isinstance(projects, list)
            and all(isinstance(i, str) for i in projects)):
        saved = dict(saved, project_ids=sorted(projects))
    return saved


def workflow_agents(definition):
    return {step['handler']['id'] for step in definition['steps']
            if (step.get('handler') or {}).get('type') == 'agent'}


def workflow_steps(definition, agents, *, planning=False):
    steps = deepcopy(definition['steps'])
    for step in steps:
        handler = step.get('handler')
        if handler and handler['type'] == 'agent':
            role = handler['id']
            handler['id'] = agents.get(role)
            if not planning and not handler['id']:
                raise CommandError(f'工作流依赖的 {role} 尚未回读，停止写入')
    return steps


def workflow_description(definition, transfers=()):
    suffix = (f'[workbench workflow version: {definition["version"]}]\n'
              f'{workflow_marker(definition)}')
    text = '\n'.join([*transfers, definition['description'], '', suffix])
    if len(text) > 256 and transfers:
        # 只省略展示说明。版本、键和每份完整凭据不可截断。
        scope = [s for s in definition['description'].splitlines() if s.startswith('[maintenance scope:')]
        text = '\n'.join([*transfers, *scope, suffix])
    if len(text) > 256:
        raise CommandError('Workflow 说明超过 256 字符，保留原入口，分批处理等待')
    return text


def apply_workflow(client, agents, definition, current, *, status_plan=None, transfers=None, verify_package=None):
    name = definition['name']
    markers = retained_markers(current) if transfers is None else transfers
    description = workflow_description(definition, markers)
    steps = workflow_steps(definition, agents)
    if status_plan is not None or transfers:
        if resolve_workflow(client, definition, project_baseline=current) != current:
            raise CommandError('Workflow 在确认后发生变化，请重新运行 apply')
    resolve_statuses(client, steps, current, status_plan)
    if current and (current.get('steps') or visible_projects(current)):
        check_delivery_route(current, steps)
    if current and transfers is not None:
        # 显式移交时核实同一批登记。
        expected = {current['id']: list(transfers)} if transfers else {}
        if check_release_window(client, [current], {current['id']: steps}) != expected:
            raise CommandError('写入前接管清单变化，停止发布')
    if (current and current['name'] == name and current.get('description') == description
            and step_settings(current['steps']) == step_settings(steps)):
        return
    with TemporaryDirectory(prefix='multica-workflow-') as directory:
        path = Path(directory) / 'steps.json'
        path.write_text(json.dumps(steps, ensure_ascii=False), encoding='utf-8')
        if current:
            # 可见项目未变或为空时，仍须复核操作包。
            if resolve_workflow(client, definition, project_baseline=current) != current:
                raise CommandError('写入前 Workflow 已变化，请重新预览')
            if verify_package is None:
                raise CommandError('已有 Workflow 缺少操作包复核，请通过 apply 重新预览')
            verify_package()
            workflow_id = current['id']
            client('workflow', 'update', workflow_id, '--name', name, '--description', description,
                   '--steps-file', str(path), output=False)
        else:
            created = client('workflow', 'create', '--name', name, '--description', description,
                             '--steps-file', str(path))
            workflow_id = str(UUID(created['id']))
    saved = client('workflow', 'get', workflow_id)
    if current:
        check_projects(current, client('workflow', 'list'), saved)
    if (saved.get('id') != workflow_id or saved['workspace_id'] != client.workspace
            or saved.get('name') != name or saved.get('description') != description
            or step_settings(saved['steps']) != step_settings(steps)):
        raise CommandError(f'{name} Workflow 读回结果与声明不符')
    if current and transfers is not None and check_release_window(client, [saved]) != expected:
        raise CommandError('未能回读同版等待接管结果，停止扩大发布')
    return saved
