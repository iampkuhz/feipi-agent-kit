"""全量升级只迁移已识别的工程交付步骤，保留旧列与历史。"""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from lib.bindings import require
from lib.maintenance_release import index
from lib.workflow import (check_projects, step_settings, workflow_description, workflow_steps,
                          workflow_version)

OLD = 'engineering_merge_ready'
NEW = 'delivery'


def normalized(steps):
    result = deepcopy(steps)
    for step in result:
        if 'new_status' in step:
            step['status_key'] = step.pop('new_status')['key']
        for field in ('status_key', 'next_status_key', 'back_status_key'):
            if step.get(field) == OLD:
                step[field] = NEW
    return result


def delivery_change(flow, spec, ids, statuses):
    target = workflow_steps(spec, ids)
    prior = flow['steps']
    legacy = any(s['status_key'] == OLD for s in prior)
    active = {s['key']: s for s in statuses if not s.get('archived_at')}
    if not legacy:
        require(NEW in active, '工程流程没有可识别的交付步骤，请核对原流程')
        return None
    require(OLD in active and active[OLD]['category'] in ('started', 'in_progress')
            and not active[OLD].get('is_system'), '旧交付列身份或类别异常，请核对待合入列')
    require(not any(s.get('route_by_instructions') for s in prior), '工程流程使用动态路由，无法确定四席')
    def routes(steps):
        return [s[:3] + s[4:] for s in step_settings(normalized(steps))]
    require(routes(prior) == routes(target), '除交付列外，工程席位或流转方向也已改变，请核对原流程')
    if NEW in active:
        return normalized(target)
    require(not any(s['key'] == NEW or (not s.get('archived_at') and s['name'].casefold() == NEW)
                    for s in statuses), 'Delivery 已被其他列占用或归档，请先核实状态身份')
    return target


def switch_engineering(job, flow, spec, steps):
    c = job.client
    fid = flow['id']
    pids = set(flow['project_ids'])
    require(not job.before.running(pids), '工程任务仍在执行，结束后重新运行 apply')
    moved = {uid for uid, card in job.before.cards.items()
             if card['project_id'] in pids and card['status'] == OLD}
    require(not any(job.before.states[uid][1] for uid in moved), '待合入卡仍有生效的唤醒，请先核对')
    require(all(proof[0] == 'restart' for uid, proof in job.before.waits.items()
                if job.before.cards[uid]['project_id'] in pids),
            '仍有可续接的旧等待，需先核实新版接管凭据')
    description = workflow_description(spec)
    with TemporaryDirectory(prefix='kit-delivery-') as folder:
        path = Path(folder) / 'steps.json'
        path.write_text(json.dumps(steps, ensure_ascii=False), encoding='utf-8')
        args = ('workflow', 'update', fid, '--steps-file', str(path), '--description', description,
                '--name', spec['name'])
        if moved:
            args += ('--map', f'{OLD}={NEW}')
        dry = c(*args, '--dry-run')
        require(dry.get('dry_run') is True and dry['plan']['affected_issues'] == len(moved),
                '平台预演的迁移数量与原卡清单不一致，未提交工作流')
        job.verify_flow_input()
        require(c('workflow', 'get', fid) == flow, '工程流程在迁移前发生变化')
        c(*args, output=False)
    saved = c('workflow', 'get', fid)
    flows = index(c, c('workflow', 'list'))
    check_projects(flow, list(flows.values()), saved)
    require(saved == flows[fid] and saved['name'] == spec['name'] and saved['description'] == description
            and workflow_version(saved) == spec['version']
            and step_settings(saved['steps']) == step_settings(normalized(steps)),
            '工作流迁移后回读不符，请检查原流程，勿重复提交')
    require(flows.keys() == job.flows.keys(), '迁移期间工作流清单发生变化')
    for key, old in job.flows.items():
        if key == fid or flows[key] == old:
            continue
        # 部分平台会自动将新列加入默认流程。其他步骤和绑定必须原样保留。
        new = flows[key]
        added = [s for s in new['steps'] if s['status_key'] == NEW]
        require(old['is_default'] and len(added) == 1 and not added[0].get('route_by_instructions')
                and (added[0].get('handler') or {}).get('type', 'none') == 'none'
                and dict(new, steps=[s for s in new['steps'] if s['status_key'] != NEW],
                         updated_at=old.get('updated_at')) == dict(old, updated_at=old.get('updated_at')), '默认工作流出现预期外变化')
    job.flows = flows
    for uid in moved:
        old = job.before.cards[uid]
        row = c('issue', 'get', uid)
        require(row['status'] == NEW and row['revision'] >= old['revision']
                and all(row[k] == v for k, v in old.items() if k not in ('status', 'revision')),
                f'迁移后工单 {uid} 归属或等待记录变化，请核对原卡')
        old.update(status=NEW, revision=row['revision'])
    job.check(full=True)
