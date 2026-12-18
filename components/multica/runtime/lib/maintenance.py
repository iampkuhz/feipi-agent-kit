"""General 的 Workbench 入口。平台读取沿用注入 CLI，受管任务按独立复核范围执行。"""
from contextlib import contextmanager, nullcontext, redirect_stdout
from fcntl import LOCK_EX, LOCK_NB, flock
import json
import os
from pathlib import Path
import sys
import time
from uuid import UUID

from lib.bindings import require
from lib.cli import CommandError, Multica, in_task_context, run_json
from lib.config import load_json
from lib.maintenance_checks import advance
from lib.maintenance_delivery import admin_publication, deliver, operator_ledger
from lib.maintenance_recovery import changed, evaluate, fingerprint
from lib.maintenance_release import (definition, execute, index, issues, lead_for, preview,
                                     validate_flow, verify_checkout)


def add_commands(actions):
    cmd = actions.add_parser('maintenance', help='预览General、对账或逐项目发布')
    tasks = cmd.add_subparsers(dest='operation', required=True)
    tasks.add_parser('preview', help='离线校验并显示完整流程与角色')
    for name, help_text in [('evaluate', '离线核对一个原卡检查点'),
                            ('advance', '原席提交当前 General 验收并核实换列或一次检查')]:
        task = tasks.add_parser(name, help=help_text)
        task.add_argument('checkpoint', type=Path)
        task.add_argument('--sources', type=Path, help='由当前运行独立回查的私有来源清单')
    monitor = tasks.add_parser('monitor', help='预览、逐步发布、核对工作区异常重审或只读筛选')
    monitor.add_argument('mode', choices=['plan', 'apply', 'verify', 'scan'])
    monitor.add_argument('request', type=Path)
    routes = tasks.add_parser('routes', help='运维、日常和资讯的单项目配置')
    routes.add_argument('mode', choices=['plan', 'apply', 'verify', 'rollback'])
    routes.add_argument('request', type=Path)
    controlled = tasks.add_parser('deliver', help='运维任务按已复核请求发布、关联或回退')
    controlled.add_argument('request', type=Path)
    retire = tasks.add_parser('retire-switch', help='原机管理终端核对旧版只读关联意图')
    retire.add_argument('mode', choices=['plan', 'apply', 'verify', 'rollback'])
    retire.add_argument('request', type=Path)
    retire.add_argument('--expected', help='只读预览返回的处置指纹')
    for name, help_text in [('plan', '只读核查目标项目和配置差异'),
                            ('scan', '只读核对 General 项目异常，按变化报告'),
                            ('release', '发布独立定义或执行零迁移关联')]:
        sub = tasks.add_parser(name, help=help_text)
        sub.add_argument('project', type=lambda x: str(UUID(x)), metavar='项目UUID')
        if name == 'scan':
            sub.add_argument('--records', type=Path, help='已核验的脱敏证据，按工单 UUID 索引')
            sub.add_argument('--ledger', type=Path, required=True, help='项目私有对账数据库')
        else:
            sub.add_argument('--rollback', action='store_true', help='按已核实的原回执恢复流程')
        if name == 'release':
            sub.add_argument('--approval', type=Path, required=True, help='已复核的本机发布记录')


class Reader:
    def __init__(self):
        self.cli = os.environ.get('MULTICA_CLI_PATH') or 'multica'
        # scope() 用目标项目和实际流程的响应确认归属，无需预先查询 workspace。
        self.workspace = os.environ.get('MULTICA_WORKSPACE_ID')
        require(self.workspace, '缺少项目归属工作区')

    def __call__(self, *args):
        require(args[1] in ('get', 'runs', 'list')
                or args[:2] == ('issue', 'timeline') or args == ('daemon', 'status')
                or args[:3] in (('issue', 'comment', 'list'), ('issue', 'wakeup', 'list'), ('issue', 'wakeup', 'runs'),
                                ('project', 'workflow', 'get'),
                                ('project', 'resource', 'list'), ('squad', 'member', 'list'))
                or args[:2] == ('autopilot', 'trigger-list')
                or (args[:3] == ('project', 'workflow', 'set') and args[-1] == '--dry-run'),
                '任务入口只读')
        return run_json([self.cli, *args, '--output', 'json'])


def scope(client, pid):
    project = client('project', 'get', pid)
    flow = client('project', 'workflow', 'get', pid)
    require(project['id'] == flow['project_id'] == pid and not flow['uses_default']
            and project['workspace_id'] == flow['workflow']['workspace_id'] == client.workspace
            and project['workflow_id'] == flow['workflow']['id'], '项目与实际流程不符')
    validate_flow(flow['workflow'], definition())
    agent = client('agent', 'get', project['lead_id'])
    resources = client('project', 'resource', 'list', pid)
    lead_for(client, project, index(client, [agent]), resources,
             index(client, client('runtime', 'list')))
    applied = flow['workflow']
    return agent['id'], fingerprint([client.workspace, pid, applied['id'], applied['description'],
                                     applied['steps'], agent['id'], agent['instructions'],
                                     resources, project['description']])


def scan(client, pid, records, ledger, now):
    owner, version = scope(client, pid)
    rows = issues(client, pid, watch=True)
    observations = []
    for card in rows.values():
        key = card['id']
        runs = client('issue', 'runs', key)
        wakes = client('issue', 'wakeup', 'list', key)
        require(isinstance(runs, list) and isinstance(wakes, list), '执行或唤醒清单不可用')
        runs.sort(key=lambda r: r['created_at'], reverse=True)
        entry = records.get(key, {})
        finding = evaluate(card, owner, runs, wakes, entry.get('record', entry), now,
                           sources=entry.get('sources', []) if 'record' in entry else [])
        if finding['reason'] == 'check_sources' and key not in records:
            finding = {'reason': 'review_without_record'}
        observations.append((card, finding))
    require(scope(client, pid) == (owner, version) and rows == issues(client, pid, watch=True),
            '对账期间项目或工单变化，请重新核实')
    return dict(dispatch=False, inspected=len(observations),
                changes=changed(ledger, client.workspace, pid, observations))


@contextmanager
def release_lock(client):
    path = client.config_path.with_name(f'maintenance-{client.workspace}.lock')
    with path.open('a') as lock:
        flock(lock, LOCK_EX | LOCK_NB)
        yield


@contextmanager
def advance_lock(checkpoint):
    # 与等待入口共用任务目录锁。检查点和回执都可被原子替换，不能锁它们的旧 inode。
    directory = Path(os.environ.get('MULTICA_TASK_ENV_FILE') or checkpoint).resolve().parent
    lock = os.open(directory, os.O_RDONLY)
    try:
        try:
            flock(lock, LOCK_EX | LOCK_NB)
        except BlockingIOError as exc:
            raise CommandError('本轮已有等待或验收操作在执行，禁止并发写入') from exc
        yield
    finally:
        os.close(lock)


def maintenance(args):
    # 管理员选择工作区等交互提示不能混进可复用的 JSON 回执。
    with redirect_stdout(sys.stderr):
        result = _run(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def checked_sources(args):
    path = args.sources
    if not path:
        return []
    require(path.is_file() and not path.is_symlink() and not path.samefile(args.checkpoint)
            and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077,
            '须单独提供当前运行方的私有来源清单')
    rows = load_json(path)
    require(isinstance(rows, list), '来源清单须为数组')
    return rows


def _run(args):
    task = args.operation
    started = time.monotonic()
    now = time.time()
    if task == 'monitor':
        from audit import monitor
        require(args.request.is_file() and not args.request.is_symlink()
                and args.request.stat().st_uid == os.getuid() and not args.request.stat().st_mode & 0o077,
                '须提供私有范围文件')
        client = Reader() if in_task_context() else Multica(purpose='核对工作区异常重审')
        if args.mode == 'apply':
            from lib.routes import apply_review
            require(not in_task_context(), '调度发布仅限已核对的管理终端')
            request = load_json(args.request)
            with release_lock(client), admin_publication(client, task, request) as journal:
                result = apply_review(client, request, journal=journal)
        else:
            result = monitor(client, args.mode, load_json(args.request), int(now))
    elif task == 'retire-switch':
        from lib.switch_retirement import recover
        require(not in_task_context(), '旧意图处置仅限原机管理终端')
        result = recover(Multica(purpose='核查旧关联意图'), args.request, args.mode, args.expected)
    elif task == 'preview':
        result = definition()
    elif task == 'evaluate':
        data = load_json(args.checkpoint)
        result = evaluate(data['card'], data['lead'], data['runs'], data['wakes'], data['record'],
                          now, data.get('current_run'), sources=checked_sources(args))
    elif task == 'advance':
        require(in_task_context() and args.checkpoint.is_file() and not args.checkpoint.is_symlink()
                and not args.checkpoint.stat().st_mode & 0o077, '须由原任务提供私有检查点')
        with advance_lock(args.checkpoint):
            result = advance(Reader(), load_json(args.checkpoint), now, scope, started=started,
                             journal=args.checkpoint.with_suffix('.wait.json'), sources=checked_sources(args))
    elif task == 'deliver':
        require(in_task_context() and not args.request.is_symlink() and args.request.is_file()
                and args.request.stat().st_uid == os.getuid() and not args.request.stat().st_mode & 0o077,
                '须为当前运维任务的私有发布请求')
        client = Reader()
        result = deliver(client, load_json(args.request), operator_ledger(client.workspace))
    elif task == 'routes':
        from lib.routes import route
        client = Multica(purpose='核对 General 项目和自动化')
        require(args.request.is_file() and not args.request.is_symlink()
                and args.request.stat().st_uid == os.getuid() and not args.request.stat().st_mode & 0o077,
                '路由回执须为当前用户的私有文件')
        write = args.mode in ('apply', 'rollback')
        request = load_json(args.request)
        publication = admin_publication(client, (task, args.mode), request) if write else nullcontext()
        with release_lock(client), publication as journal:
            result = route(client, request, args.mode, journal=journal)
    elif task == 'release':
        client = Multica(purpose='逐项目发布General')
        require(not args.approval.is_symlink() and not args.approval.stat().st_mode & 0o077,
                '复核记录须为私有文件')
        approval = load_json(args.approval)
        scope_key = (task, args.project, args.rollback)
        with release_lock(client), admin_publication(client, scope_key, approval) as journal:
            verify_checkout(approval)
            plan = journal.saved or preview(client, args.project, args.rollback)
            result = execute(client, plan, approval, journal=journal)
    else:
        client = Reader() if in_task_context() else Multica(purpose='核对General')
        if task == 'plan':
            result = preview(client, args.project, args.rollback)
        else:
            require(not args.ledger.is_symlink() and (not args.ledger.exists()
                    or not args.ledger.stat().st_mode & 0o077), '对账记录须为私有文件')
            records = load_json(args.records) if args.records else {}
            result = scan(client, args.project, records, args.ledger, now)
    return result
