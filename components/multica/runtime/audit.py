"""生成当前用户的 LaunchAgent 或只读核对 Cloud 工单元数据。不会派发任务。"""
from argparse import ArgumentParser
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import sys
import time
from uuid import UUID

from lib.agents import agent_identity
from lib.bindings import require
from lib.cli import Multica
from lib.maintenance import scan
from lib.maintenance_recovery import RECOVERY, reassessment
from lib.maintenance_release import definition, validate_flow
from lib.workflow import resolve_workflow

LABEL = 'local.multica.general-audit'


def monitor(client, mode, request, now):
    from lib.routes import review_plan
    plan = review_plan(client, request)
    if mode == 'plan':
        return plan
    require(plan['deployed'], '需求角色、指令和技能绑定尚未就绪')
    if mode == 'verify':
        require(plan['action'] == 'verified', '重评计划尚未按声明启用')
        return plan
    require(mode == 'scan' and plan['action'] == 'verified', '只允许已核实计划执行只读筛选')
    engine = reassessment()
    # 管理端仅诊断，不写需求席的持久记录。
    import sqlite3
    db = sqlite3.connect(':memory:')
    try:
        engine['initialize'](db)
        return engine['scan'](client, plan['scope'], db, now, 'schedule')
    finally:
        db.close()


def reconcile(client, workspace, directory):
    require(client.workspace == workspace and RECOVERY['dispatch'] is False, '巡检身份或策略不符')
    flow = resolve_workflow(client, definition())
    validate_flow(flow, definition())
    # General 同时承载独立试跑。设备角色不在受管项目清单里，也不参与本机补偿。
    trials = {a['id'] for a in client('agent', 'list') if a.get('workspace_id') == workspace
              and re.fullmatch(r'device-[0-9a-f]{10}-general-task-executor', agent_identity(a)[0] or '')}
    for pid in sorted(flow.get('project_ids') or []):
        key = str(UUID(pid))
        if trials:
            project = client('project', 'get', key)
            if (project.get('workspace_id') == workspace and project['id'] == key
                    and project.get('lead_type') == 'agent' and project.get('lead_id') in trials):
                continue
        ledger = directory / (key + '.sqlite3')
        require(not ledger.is_symlink() and (not ledger.exists() or not ledger.stat().st_mode & 0o077),
                '巡检账本非私有')
        result = scan(client, key, {}, ledger, int(time.time()))
        if result['changes']:
            print(json.dumps(dict(project=key, **result)), flush=True)


def manifest(workspace, directory):
    cli = shutil.which('multica')
    require(cli and Path(cli).is_absolute(), '未找到官方 CLI')
    return dict(Label=LABEL, ProgramArguments=[sys.executable, '-B', str(Path(__file__).resolve()), workspace],
                EnvironmentVariables={'MULTICA_CLI_PATH': cli, 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin'},
                StartInterval=60 * RECOVERY['scan_interval_minutes'],
                StandardOutPath=str(directory / 'changes.log'), StandardErrorPath=str(directory / 'errors.log'))


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=lambda value: str(UUID(value)))
    parser.add_argument('--plist', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    path = Path.home() / '.local/state/multica/cloud/audit' / args.workspace
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not path.is_symlink() and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077, '工作区状态目录非私有')
    if args.plist:
        plistlib.dump(manifest(args.workspace, path), sys.stdout.buffer)
    else:
        with redirect_stdout(sys.stderr):
            cloud = Multica(purpose='只读巡检')
        reconcile(cloud, args.workspace, path)
