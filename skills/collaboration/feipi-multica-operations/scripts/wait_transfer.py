"""只读预演原帖等待跨流程版本的接管。不会写卡、改配置、消费回复或触发 Run。"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path

from delivery import client
from project import task_identity
from wait_history import (KEY, fingerprint, original_thread, pending, require, same_route,
                          transfer_marker, verified_origin)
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
    require(all(r['status'] in ('completed', 'failed', 'cancelled', 'succeeded') for r in runs)
            and not any(w.get('enabled') is not False or w.get('paused_reason')
                        for w in rules), '仍有在途运行或其他等待')
    waiting = pending(read, card, runs)
    require(waiting, '不存在未消费的等待')
    key, row = waiting
    require(any(r['id'] == row['run'] and r['status'] == 'completed' for r in runs), '登记未正常结束')
    same_route(flow['steps'], target, row)
    path = read('issue', 'timeline', uid, '--action', 'created,status_changed,assignee_changed', '--tail', '3')
    thread = original_thread(read, card, row)
    if key == KEY:
        wait_legacy.parse(card['metadata'][key])
        wait_legacy.bind(card, row, read('issue', 'timeline', uid, '--tail', '4000'), fingerprint, path, now)
    require(row['thread'] == thread and row['anchor'] == path[-2]['id'], '原帖或阶段锚点变化')
    origin = verified_origin(card, flow, key, row, row['anchor'], thread)
    before = transfer_marker(card, flow, key, row['anchor'], thread, origin)
    after = transfer_marker(card, dict(flow, steps=target), key, row['anchor'], thread, origin)
    markers = (flow.get('description') or '').splitlines()
    require(read('issue', 'get', uid) == card and read('issue', 'runs', uid) == runs
            and read('issue', 'wakeup', 'list', uid) == rules
            and read('project', 'workflow', 'get', pid)['workflow'] == flow
            and original_thread(read, card, row) == thread, '预演期间原卡、运行、原帖或流程已变化')
    return dict(marker=after, before=before, installed=before == after and markers.count(after) == 1,
                original=fingerprint([card['metadata'], path, row['run'], row['source'], thread]),
                revision=card['revision'], dispatch=False)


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
