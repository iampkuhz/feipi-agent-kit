"""管理员端每个工作区保存一份调度回执。未确认的写入只查回。"""
import json
import os
from tempfile import NamedTemporaryFile

from lib.bindings import require
from lib.cli import CommandError
from lib.maintenance_recovery import fingerprint, reassessment
from lib.maintenance_review import instant


def receipt_path(client):
    return client.config_path.with_name(f'monitor-{client.workspace}.json')


def previous(client, request):
    # 任务只读预览不访问管理终端的目录，也不能替发布方选择另一份回执。
    if not hasattr(client, 'config_path'):
        return request.get('monitor_receipt')
    record = read_record(client)
    if record is None:
        return None
    require(record.get('state') == 'confirmed' and record['receipt']['autopilot_id'],
            '调度请求尚未核实，保留现场，禁止重发')
    return record['receipt']


def read_record(client):
    path = receipt_path(client)
    if not path.exists() and not path.is_symlink():
        return None
    require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077, '须核对管理员的私有调度回执')
    record = json.loads(path.read_text())
    require(record.get('workspace') == client.workspace, '原发布回执工作区不符')
    return record


def checkpoint(before):
    # 共享账本不保存指令、命令参数或试点原文。
    saved = {k: before[k] for k in ('action', 'expected', 'count', 'other', 'package', 'manager_updated')}
    target = before.get('monitor_receipt')
    return dict(saved, scope_digest=fingerprint(before['scope']),
                target_digest=fingerprint(target['autopilot_id']) if target else None,
                history_digest=fingerprint(before.get('history')))


def resume(client, saved):
    # 只认同一次写入后落盘的原生回执。仅有发送意图时绝不按同名对象补认。
    record = read_record(client)
    require(record and record.get('state') in ('pending', 'confirmed')
            and record.get('action') == saved['action'] and record.get('expected') == saved['expected']
            and record.get('receipt') and saved.get('receipt_digest') == fingerprint(record['receipt']),
            '缺少同一请求的原生回执，仅查原请求，禁止重发或接管')
    return record


def save(client, record):
    path = receipt_path(client)
    with NamedTemporaryFile('w', dir=path.parent, delete=False) as stream:
        json.dump(dict(record, workspace=client.workspace), stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)


def check_first_due(spec, created, reported):
    try:
        expected = reassessment()['first_due'](spec, created)
    except ValueError as exc:
        raise CommandError('无法核实定时规则或创建时刻') from exc
    require(instant(reported) == expected, '首次计划时间与创建时刻和声明不符，停止发布')


def native_receipt(action, row, prior, trigger):
    """只接受写入本身返回的标识，不能用事后按名称查到的对象代替。"""
    require(isinstance(row, dict) and isinstance(row.get('id'), str) and row['id'].strip(),
            '缺少原生写入回执，停止发布')
    if action == 'create':
        require('last_run_at' in row and row['last_run_at'] is None, '创建回执未证实零运行')
        return dict(autopilot_id=row['id'], trigger_id=None)
    uid = prior['autopilot_id']
    if action == 'schedule':
        require(row.get('autopilot_id') == uid, '加时回执归属不符')
        require(all(row.get(key) == value for key, value in trigger.items()),
                '加时回执与声明的触发器、时间或时区不符')
        require('last_fired_at' in row and row['last_fired_at'] is None, '未确认触发器尚未触发')
        check_first_due(trigger, row.get('created_at'), row.get('next_run_at'))
        return dict(autopilot_id=uid, trigger_id=row['id'], created_at=row['created_at'],
                    first_due=row['next_run_at'])
    require(action == 'expand' and row['id'] == uid, '更新回执目标不符')
    return prior


def observe(client, uid):
    """保留独立读取的证据。只返回运行摘要，不复制任务内容。"""
    detail = client('autopilot', 'get', uid)
    rules = client('autopilot', 'trigger-list', uid)
    page = client('autopilot', 'runs', uid)
    triggers = detail['triggers']
    require(isinstance(triggers, list) and rules['total'] == len(triggers) <= 1
            and rules['triggers'] == triggers, '触发器清单与调度详情不一致')
    require(isinstance(page, dict) and type(page.get('total')) is int and page['total'] >= 0,
            '原生运行列表缺少总数')
    total = page['total']
    runs = {}
    while True:
        batch = page.get('runs')
        require(page.get('total') == total and isinstance(batch, list)
                and (batch or total == 0), '运行清单不完整')
        for run in batch:
            require(run.get('id') and run['id'] not in runs, '运行重复或缺少标识')
            runs[run['id']] = run
        require(len(runs) <= total, '运行总数发生变化')
        if len(runs) == total:
            break
        page = client('autopilot', 'runs', uid, '--offset', str(len(runs)))
    trigger = triggers[0] if triggers else {}
    if triggers:
        require(trigger.get('id') and trigger.get('autopilot_id') == uid, '触发器归属不符')
    require(all(trigger and run.get('autopilot_id') == uid and run.get('trigger_id') == trigger['id']
                and run.get('source') == 'schedule' for run in runs.values()), '存在非本调度触发的运行')
    first = min((instant(run.get('triggered_at')) for run in runs.values()), default=None)
    return detail, dict(total=total, digest=fingerprint(runs), first=first.isoformat() if first else None)


def check_identity(row, detail, history, receipt, *, launching, spec):
    task = detail['autopilot']
    triggers = detail['triggers']
    trigger = triggers[0] if triggers else {}
    require(receipt and row['id'] == task['id'] == receipt['autopilot_id']
            and (not triggers or trigger.get('id')) and trigger.get('id') == receipt['trigger_id'],
            '调度或触发器与原写入回执不符，禁止替换或重建')
    require('last_run_at' in row and 'last_run_at' in task and (not triggers or 'last_fired_at' in trigger),
            '缺少运行时间或触发时间字段')
    # trigger-list 也读取详情接口。列表若给出额外的启用规则或下次时间，不能忽略。
    kinds = [tr['kind'] for tr in triggers if tr.get('enabled')]
    require(row.get('trigger_kinds', kinds) == kinds
            and row.get('next_run_at', trigger.get('next_run_at')) == trigger.get('next_run_at'),
            '调度列表与详情的有效触发器不一致')
    fields = ('workspace_id', 'project_id', 'status', 'title', 'description', 'execution_mode',
              'assignee_id', 'assignee_type', 'subscribers', 'last_run_at', 'created_at', 'updated_at')
    require(all(row.get(key) == task.get(key) for key in fields), '调度列表与详情在核对期间变化')
    if triggers:
        require(instant(trigger.get('created_at')) == instant(receipt.get('created_at')),
                '触发器创建时间与加时回执不符')
        check_first_due(spec, trigger['created_at'], receipt.get('first_due'))
    if not history['total']:
        require(row['last_run_at'] is None and not row.get('last_run_status')
                and trigger.get('last_fired_at') is None, '已有触发或运行，停止发布，核查原记录')
        if triggers:
            require(trigger.get('next_run_at') == receipt['first_due'], '首次计划时间发生变化')
        return
    require(not launching and triggers, '调度启用前已有运行，停止发布')
    due = instant(receipt['first_due'])
    require(all(instant(value) >= due for value in
                (history['first'], task['last_run_at'], trigger['last_fired_at'])), '存在早于首次计划的运行或触发')
