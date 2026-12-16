"""Generate a user LaunchAgent or run one Cloud metadata reconciliation. No task dispatch."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import plistlib
import shutil
import sys
import time
from uuid import UUID

from lib.bindings import require
from lib.cli import Multica
from lib.maintenance import scan
from lib.maintenance_recovery import RECOVERY
from lib.maintenance_release import definition, validate_flow
from lib.workflow import resolve_workflow

LABEL = 'local.multica.general-audit'


def reconcile(client, workspace, directory):
    require(client.workspace == workspace and RECOVERY['dispatch'] is False, '巡检身份或策略不符')
    flow = resolve_workflow(client, definition())
    validate_flow(flow, definition())
    for pid in sorted(flow.get('project_ids') or []):
        key = str(UUID(pid))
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
