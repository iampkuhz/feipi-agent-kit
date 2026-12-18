"""只读预演原帖等待跨流程版本的接管。不会写卡、改配置、消费回复或触发 Run。"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path

from delivery import client
from project import task_identity
from wait_history import pending, require, transfer_plan
import wait_legacy


def preview(read, workspace, uid, target, now):
    card = read('issue', 'get', uid)
    require(card['workspace_id'] == workspace and card['id'] == uid and card['status'] == 'blocked'
            and card['assignee_type'] == 'agent' and card['blocked_count'] == 0, '非当前工作区独立等待')
    pid = card['project_id']
    flow = read('project', 'workflow', 'get', pid)['workflow']
    require(flow['workspace_id'] == workspace and not flow['is_default'], '原流程归属不符')
    runs = read('issue', 'runs', uid)
    rules = read('issue', 'wakeup', 'list', uid)
    require(not any(w.get('enabled') is not False or w.get('paused_reason') for w in rules), '仍有其他等待')
    waiting = pending(read, card, runs)
    require(waiting, '不存在未消费的等待')
    plan = transfer_plan(read, card, flow, target, waiting, runs, now, wait_legacy.registration)
    require(read('issue', 'wakeup', 'list', uid) == rules
            and read('project', 'workflow', 'get', pid)['workflow'] == flow, '预演期间等待或流程已变化')
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('issue')
    parser.add_argument('steps', type=Path, help='私有目标步骤 JSON 数组，使用已解析的实际席位')
    args = parser.parse_args()
    require(os.environ.get('MULTICA_CLI_PATH'), '需要本轮 CLI')
    workspace, _, _ = task_identity()
    require(args.steps.is_file() and not args.steps.is_symlink() and args.steps.stat().st_uid == os.getuid()
            and not args.steps.stat().st_mode & 0o077, '预演文件须私有')
    print(json.dumps(preview(client, workspace, args.issue, json.loads(args.steps.read_text(encoding='utf-8')),
                             datetime.now(timezone.utc)), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, TypeError, IndexError, KeyError, OSError) as exc:
        raise SystemExit('接管凭证未核实，保持原入口。' + type(exc).__name__) from None
