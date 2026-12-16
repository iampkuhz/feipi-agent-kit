"""原卡外部等待。先登记脱敏意图，身份和阶段变化时停止写入。"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import UUID

from delivery import client, CommandError

POLICY = json.loads((Path(__file__).resolve().parents[1] / 'assets/wakeup-policies.json').read_text())
KEY = 'kit_external_wait'


def require(ok, message):
    if not ok:
        raise CommandError(message)


def identity():
    env = os.environ
    if env.get('MULTICA_TASK_ENV_FILE'):
        path = Path(env['MULTICA_TASK_ENV_FILE'])
        require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
                and not path.stat().st_mode & 0o077, '任务上下文权限异常')
        data = json.loads(path.read_text())
        require(data.get('active') is True, '任务已失效')
        env = data['env']
    task = env.get('MULTICA_TASK_ID')
    require(task and os.environ.get('MULTICA_CLI_PATH') and env.get('MULTICA_TOKEN', '').startswith('mat_'),
            '仅允许使用本轮注入的任务 CLI')
    return os.environ['MULTICA_WORKSPACE_ID'], os.environ['MULTICA_AGENT_ID'], task


def current(key):
    ws, owner, run = identity()
    issue = client('issue', 'get', key)
    uid, pid = issue['id'], issue['project_id']
    active = client('issue', 'runs', uid, '--active')
    require(issue['workspace_id'] == ws and issue['assignee_id'] == owner and
            issue['assignee_type'] == 'agent' and issue['blocked_count'] == 0 and
            len(active) == 1 and active[0]['id'] == run and active[0]['status'] == 'running' and
            active[0]['issue_id'] == uid and active[0]['workspace_id'] == ws and active[0]['agent_id'] == owner,
            '身份、依赖或唯一运行不符')
    flow = client('project', 'workflow', 'get', pid)['workflow']
    require(flow['workspace_id'] == ws and not flow['is_default'], '工作流归属不符')
    steps = {row['status_key']: row.get('handler') or {} for row in flow['steps']}
    require(steps.get('blocked', {}).get('type') == 'none', '阻塞时必须保留负责人')
    owned = [s for s, h in steps.items() if h.get('type') == 'agent' and h.get('id') == owner]
    if steps.get('todo') == {'type': 'project_lead'}:
        project = client('project', 'get', pid)
        require(project['lead_id'] == owner and project['lead_type'] == 'agent', '负责人已变更')
        owned = [s for s in ('todo', 'in_progress', 'in_review') if s in steps]
    digest = sha256(json.dumps([ws, uid, pid, owner, flow['id'], flow['steps'], issue.get('description')],
                               sort_keys=True).encode()).hexdigest()
    return issue, owned, digest, active[0]


def wakeups(uid):
    return client('issue', 'wakeup', 'list', uid)


def record(uid):
    raw = client('issue', 'metadata', 'list', uid).get(KEY)
    return json.loads(raw) if isinstance(raw, str) else raw


def move(uid, snapshot, dest):
    latest = current(uid)
    require(latest[0]['revision'] == snapshot[0]['revision'] and latest[0]['status'] == snapshot[0]['status']
            and latest[1:3] == snapshot[1:3] and latest[3]['id'] == snapshot[3]['id'],
            '写入前发生变化，请核实当前阶段')
    try:
        client('issue', 'status', uid, dest, '--no-start', output=False)
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    after = current(uid)
    require(after[0]['status'] == dest and after[0]['revision'] > snapshot[0]['revision']
            and after[2] == snapshot[2], '未核实换列，核对回执，禁止重发')
    return after


def handle(args):
    before = current(args.issue)
    card, owned, digest, run = before
    uid, stage = card['id'], card['status']
    prior = record(uid)
    if args.action == 'block':
        require(stage in owned and stage not in ('done', 'cancelled', 'backlog', 'blocked'), '不属于本阶段')
        require(not any(w.get('enabled') is not False for w in wakeups(uid)), '已有其他唤醒')
        if args.at:
            require(args.at.tzinfo and args.at > datetime.now(timezone.utc), '核查时间须在未来')
        require(args.source and args.reason and len(args.reason) <= 100, '先记录缺项与真实证据入口')
        if not args.at:
            thread = client('issue', 'comment', 'list', uid, '--thread', args.source, '--full')
            require(any(r['id'] == args.source and r['issue_id'] == uid and r['author_type'] == 'agent'
                        and r['author_id'] == run['agent_id'] for r in thread), '须使用原卡本席的等待评论')
        intent = dict(registered=datetime.now(timezone.utc).isoformat(), stage=stage, owner=run['agent_id'], run=run['id'], source=args.source,
                      reason=args.reason, digest=digest, revision=card['revision'],
                      at=args.at.isoformat() if args.at else None)
        require(not prior or prior['run'] != run['id'], '已登记等待，先核对原记录')
        client('issue', 'metadata', 'set', uid, '--key', KEY, '--type', 'string',
               '--value', json.dumps(intent, ensure_ascii=False), output=False)
        require(record(uid) == intent, '未核实唯一等待意图')
        fresh = current(uid)
        require(fresh[2] == digest and fresh[0]['status'] == stage, '登记期间阶段变化')
        after = move(uid, fresh, 'blocked')
        if args.at:
            marker = 'Kit wait ' + run['id']
            require(not any(w.get('enabled') is not False for w in wakeups(uid)), '出现其他入口')
            policy = POLICY['external']
            try:
                client('issue', 'wakeup', 'create', uid, '--kind', policy['kind'], '--at', intent['at'],
                       '--mode', policy['mode'], '--agent-id', run['agent_id'], '--instruction',
                       marker + '。按平台操作包 references/engineering-waits.md 重读原等待记录和实物。只恢复原阶段。')
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
            matches = [w for w in wakeups(uid) if marker in (w.get('instruction') or '')]
            require(len(matches) == 1 and matches[0]['agent_id'] == run['agent_id']
                    and matches[0]['enabled'], '唤醒登记结果未知，请查原操作，保留等待记录')
        return dict(status=after[0]['status'], resume=stage, via='at' if args.at else POLICY['reply'])
    require(stage == 'blocked' and prior and not prior.get('consumed') and prior['digest'] == digest and prior['stage'] in owned
            and prior['owner'] == run['agent_id'] and prior['run'] != run['id']
            and prior['revision'] < card['revision'], '等待记录已过期或无法定位')
    require(args.evidence == prior['source'] and args.verified, '须重读同一来源并核实缺项确已解除')
    rules = wakeups(uid)
    require(not any(w.get('enabled') is not False for w in rules), '存在其他未完成等待')
    if prior['at']:
        matches = [w for w in rules if 'Kit wait ' + prior['run'] in (w.get('instruction') or '')]
        require(len(matches) == 1 and matches[0]['agent_id'] == run['agent_id']
                and matches[0]['id'] == run.get('wakeup_id'), '唤醒不属于本次等待')
    else:
        replies = client('issue', 'comment', 'list', uid, '--thread', prior['source'], '--full')
        require(any(row['id'] == args.reply and row.get('actor_type', row.get('author_type')) == 'member'
                    and row['issue_id'] == uid and row.get('parent_id') == prior['source']
                    and datetime.fromisoformat(row['created_at'].replace('Z', '+00:00'))
                    > datetime.fromisoformat(prior['registered']) for row in replies), '未找到原线程成员答复')
    require(record(uid) == prior, '等待已变化')
    # 先消耗等待再恢复。丢回执时必须查回，不得把同一回复用于下一次阻塞。
    consumed = dict(prior, consumed=run['id'])
    client('issue', 'metadata', 'set', uid, '--key', KEY, '--type', 'string',
           '--value', json.dumps(consumed, ensure_ascii=False), output=False)
    require(record(uid) == consumed, '等待消费结果未知，先核实原记录')
    latest = current(uid)
    require(latest[2] == digest and latest[0]['status'] == 'blocked' and latest[3]['id'] == run['id'],
            '等待消费期间卡片变化，停止恢复')
    return dict(status=move(uid, latest, prior['stage'])[0]['status'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('block', 'resume'))
    parser.add_argument('issue')
    parser.add_argument('--source', help='答复用原卡等待评论 UUID，定时用可复查资源标识')
    parser.add_argument('--reason', help='脱敏缺项')
    parser.add_argument('--at', type=datetime.fromisoformat)
    parser.add_argument('--reply', type=lambda s: str(UUID(s)))
    parser.add_argument('--evidence')
    parser.add_argument('--verified', action='store_true', help='当前 Agent 已核实同版真实交付')
    args = parser.parse_args()
    if args.action == 'block' and not args.at:
        require(args.source and str(UUID(args.source)) == args.source, '缺少原卡评论 UUID')
    print(json.dumps(handle(args), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error) if isinstance(error, CommandError) else '请核对当前身份、阶段及原始回执')
