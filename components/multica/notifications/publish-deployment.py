#!/usr/bin/env python3
"""受管端的单次核验与发布。命令行只核对安装和私有存储，不接受外部快照。"""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import re
import time


def sibling(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


client = sibling('task-notifications')
verify = sibling('verify-deployment')


def initialize(config):
    """切换前仅在全新私有目录建立一对文件。绝不重置已有的回执。"""
    store = client.DecisionStore(config)
    with store.locked():
        if any(store.path.parent.iterdir()):
            raise client.Unavailable('只允许在新的空目录初始化，已有文件须先核对')
        client.private_write(store.state, dict(decision_identity=store.identity,
                                               workspace_id=store.binding['workspace_id']))
        client.private_write(store.path, dict(schema=store.SCHEMA, identity=store.identity,
                                              records={}, history={}, inactive={}))
        store.receipts()
        store.load()


def check(config):
    store = client.DecisionStore(config)
    with store.locked():
        store.receipts()
        data = store.load()
        records = data['records']
        inactive = len(store.recent_empty(data))
        failures = sum(row['state'] == 'unverified' for row in records.values())
        expired = sum(row['state'] == 'pending' and client.instant(row['expires_at']).timestamp() <= time.time()
                      for row in records.values())
        expired += len(data['inactive']) - inactive
        if failures or expired or not (records or inactive):
            state = 'unverified'
        else:
            state = 'store_checked' if records else 'inactive'
        return dict(state=state, failures=failures, expired=expired, records=len(records), inactive=inactive)


def view_status(config, issue, read):
    """独立检查私有视图的查询结果。既不据此生成动作，也不推断用户已看到。"""
    store = client.DecisionStore(config)
    workspace, view = store.binding['workspace_id'], store.scope['view_id']
    try:
        profile, projects = verify.subject(read, view, workspace)
        if (profile['id'] != store.binding['decision_owner_id']
                or set(projects) != set(store.scope['projects'])):
            return 'unverified'
        card = read('issue', 'get', issue)
        if (card['id'] != issue or card['workspace_id'] != workspace
                or card['project_id'] not in projects or not client.positive(card['revision'])):
            return 'unverified'
        fields = ('id', 'workspace_id', 'project_id', 'revision')
        args = ('view', 'issues', view, '--fields', ','.join(fields), '--limit', '100')
        cursors = set()
        page = read(*args)
        while True:
            if not isinstance(page['issues'], list):
                return 'unverified'
            for row in page['issues']:
                if row['id'] == issue:
                    return 'listed' if all(row[k] == card[k] for k in fields) else 'unverified'
            if page['has_more'] is False:
                return 'absent'
            cursor = page.get('next_cursor')
            if (page['has_more'] is not True or not page['issues'] or not isinstance(cursor, str)
                    or not cursor or cursor in cursors):
                return 'unverified'
            cursors.add(cursor)
            page = read(*args, '--cursor', cursor)
    except Exception:
        return 'unverified'


def observe(store, issue, read, get, seen, persist):
    """事件只给出卡号。锁内现查两端，不能把排队前的结果交给写入端。"""
    workspace = store.binding['workspace_id']
    projects = store.scope['projects']
    owner = store.binding['decision_owner_id']
    github_id = store.binding['github_user_id']

    card = None

    def scoped_read(*args):
        nonlocal card
        result = read(*args)
        if args == ('user', 'profile', 'get'):
            verify.require(result['id'] == owner and verify.linked_id(result) == github_id,
                           '受管接收人与平台主体不符')
        elif args[:2] == ('view', 'get'):
            verify.require(set(result['query']['projectFilters']) == set(projects), '私有视图范围已变化')
        elif args[:2] == ('issue', 'get'):
            verify.require(result['workspace_id'] == workspace and result['id'] == args[2]
                           and result['project_id'] in projects, '原卡或前置不在受管范围内')
            verify.require(seen.remember(seen.issues, args[2], result['revision']), '原卡或前置为旧修订')
            persist()
            if args[2] == issue:
                card = result
        return result

    def scoped_get(endpoint):
        result = get(endpoint)
        if endpoint == '/user':
            verify.require(result['id'] == github_id, 'GitHub 当前主体与接收绑定不符')
        return result

    def observe_attempt(repository, run, attempt):
        verify.require(seen.remember(seen.attempts, f'{repository}:{run}', attempt), '运行尝试号已回退')
        persist()

    report, records = verify.probe(scoped_read, scoped_get, workspace, store.scope['view_id'], issue,
                                   str(store.path.parent), binding=store.binding, observe_attempt=observe_attempt)
    return report, records, card


def fault(store, issue):
    return dict(workspace_id=store.binding['workspace_id'], issue_id=issue, state='unverified',
                checked_at=datetime.now(timezone.utc).isoformat())


def reconcile(store, issue, read, get, data, persist):
    records = data['records']
    seen = client.Observations(data['history'])
    inactive_revisions = data['history'].setdefault('inactive_revisions', {})
    started = datetime.now(timezone.utc).isoformat()
    result, update, card = observe(store, issue, read, get, seen, persist)
    if result.get('state') == 'inactive':
        # 首次撤回后可能已经没有活动或暂存请求。每次确认空集仍独立记下修订。
        seen.remember(inactive_revisions, issue, card['revision'])
        seen.retire(issue, card['revision'])
        persist()
        records.pop(issue, None)
        data['inactive'][issue] = dict(checked_at=started, project_id=card['project_id'], revision=card['revision'])
        return result
    if result.get('preview'):
        row = update[issue]
        token = client.eligible(store.config, issue, card, row, time.time())
        # 客户端可能错过整个撤回或换版区间。发布端也要保留这些单调约束。
        checked = int(client.instant(row['checked_at']).timestamp() * 1_000_000)
        # 空集只延长本卡已撤回指纹的失效范围，不阻止同一修订下首次出现的新请求。
        withdrawn = token in seen.withdrawn and row['revision'] <= max(
            seen.withdrawn[token], inactive_revisions.get(issue, 0))
        if (token and seen.current_attempt(row) and not withdrawn
                and checked > seen.failures.get(issue, 0)
                and ('comment_id' not in row or seen.comment(issue, row['comment_id'], row['comment_revision']))):
            seen.source(store.config, issue, row)
            persist()
            records[issue] = row
            return dict(state='pending')
        result = verify.diagnostic(verify.Unverified('证据已过期、回退或撤回'), {'stage': 'consumer'}, issue)
    records[issue] = fault(store, issue)
    seen.pause(issue, records[issue])
    return result


def refresh(config, issue, read, get, *, publish=False):
    """可信调用者注入只读传输。默认预览，不改来源或回执。"""
    store = client.DecisionStore(config)
    if type(publish) is not bool or not isinstance(issue, str) or not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9-]{0,127}', issue):
        raise client.Unavailable('须指定单张受管原卡')
    with store.locked():
        receipts = store.receipts()
        baseline = store.load()
        data = deepcopy(baseline)

        def persist():
            # 锁内先持久化已见事实。直到最后一次替换，目标卡都只有无动作标记。
            nonlocal baseline
            if not publish or data == baseline:
                return
            current = client.DecisionStore(config)
            if current.identity != store.identity or current.load() != baseline or current.receipts() != receipts:
                raise client.Unavailable('绑定、快照或回执已变化，停止发布')
            client.private_write(store.path, data)
            baseline = store.load()
            if baseline != data:
                raise client.Unavailable('快照写入后读回不符，停止消费并核对')

        data['inactive'].pop(issue, None)
        if publish:
            marker = fault(store, issue)
            data['records'][issue] = marker
            client.Observations(data['history']).pause(issue, marker)
            persist()
        result = reconcile(store, issue, read, get, data, persist)
        persist()
        report = dict(state=result['state'], published=publish)
        if result['state'] == 'unverified':
            report.update(stage=result['checks']['stage'], reason=result['reason'], recovery=result['recovery'])
        return report


def installed(path):
    """只比较程序文件，不加载旧客户端、配置、订阅或消息。"""
    files = ('task-notifications.py', 'verify-deployment.py', 'publish-deployment.py')
    if path.name != files[0]:
        raise client.Unavailable('须指定通知客户端程序')
    same = {name: path.with_name(name).is_file() and
            path.with_name(name).read_bytes() == Path(__file__).with_name(name).read_bytes() for name in files}
    return dict(state='code_matched' if all(same.values()) else 'unverified', matches=same)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--check-client', type=Path, help='比较登记的脚本与同目录核验、发布程序')
    group.add_argument('--check-store', type=Path, help='用受管非密绑定检查来源和回执')
    args = parser.parse_args()
    try:
        if args.check_client:
            report = installed(args.check_client)
        else:
            client.private_directory(args.check_store.parent)
            report = check(client.private_json(args.check_store))
    except (client.Unavailable, OSError, ValueError, KeyError, TypeError) as exc:
        report = dict(state='unverified', reason=str(exc) if isinstance(exc, client.Unavailable)
                      else '无法核对安装或私有存储，保持停用')
    print(json.dumps(report, ensure_ascii=False))
    return 2 if report['state'] == 'unverified' else 0


if __name__ == '__main__':
    raise SystemExit(main())
