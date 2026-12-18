"""只识别已审计的只读关联版本，不执行历史源码，也不靠当前配置推断未发送。"""
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from lib.bindings import require
from lib.maintenance_recovery import fingerprint
from lib.maintenance_release import definition, index
from lib.workflow import workflow_marker


# 版本锁定到审过 deliver / preview / manifest 的完整合并及第二父。
# 新版本即使返回同名状态也可能已经调用 project workflow set。
LEGACY = '3133c78893649b5b1884bd884ee492f6a0d8d7ff'
HEAD = '0a99a980aaf162a591cd9b50955baa8df8308f17'
SPEC = '46d31c1c6ec833a6ea8c4a225531132865de6cc02334b5672192d7cb51941024'
KEY = 'project-maintenance-v2'


def private_bytes(path):
    require(path.is_absolute() and path.resolve() == path and path.is_file()
            and path.stat().st_nlink == 1 and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077, '须提供原机私有文件，不能使用链接或共享副本')
    return path.read_bytes()


def original_reviewer(value, operator, owner):
    """旧请求也可能用外部签署人标识。保留原件，UUID 不得换一种写法冒充独立方。"""
    require(isinstance(value, str) and value and value == value.strip(), '原复核人标识无效')
    try:
        reviewer = UUID(value.lower())
    except ValueError:
        # 旧版未要求 UUID。非平台标识的实际签署人仍须回原系统核实。
        return
    require(str(reviewer) == value and value not in (operator, owner), '原复核人不独立或标识不规范')


def original(archive, workspace, operator):
    """用已验的定义发布回执重建关联前态。只接受首个零迁移试点。"""
    raw = {name: private_bytes(archive / (name + '.json')) for name in
           ('publish-request', 'publish-result', 'switch-request', 'switch-result')}
    publish, published = json.loads(raw['publish-request']), json.loads(raw['publish-result'])
    switch, result = json.loads(raw['switch-request']), json.loads(raw['switch-result'])
    state = switch['plan']['before']
    grant = switch['grant']
    pid, projects = switch['pilot'], switch['projects']
    require(switch['main'] == LEGACY and switch['candidate'] == HEAD and state['spec'] == SPEC
            and operator == switch['operator'] != state['owner'] == state['owners'][pid]
            and workspace == switch['workspace'] == state['workspace']
            and len(projects) == len(set(projects)) == 6 and pid == state['project'] == projects[0]
            and set(projects) <= state['owners'].keys() and grant['project'] not in projects
            and type(grant['revision']) is int and grant['revision'] > 0
            and state['source'] == state['v1'] != state['v2'] and state['switched'] == []
            and state['pin'] == fingerprint([workspace, pid, projects, HEAD, LEGACY, SPEC])
            and all(str(UUID(x)) == x for x in (*projects, operator, state['owner'], state['v1'], state['v2'],
                                                grant['issue'], grant['run'], grant['project'])),
            '原只读入口、声明、项目顺序或意图不符')
    before = dict(state, pin=None, v2=None)
    for request, action, source in ((publish, 'publish', before), (switch, 'switch', state)):
        expected = fingerprint([action, source])
        review = request['review']
        original_reviewer(review.get('reviewer'), operator, state['owner'])
        require(request['plan'] == dict(action=action, before=source, expected=expected)
                and request['expected'] == review['expected'] == expected
                and request['action'] == action and request['project'] == pid
                and request['grant'] == grant and review['issue'] == grant['issue']
                and review['description'] == grant['description'] and review['projects'] == projects
                and review['main'] == LEGACY and review.get('action', action) == action
                and all(item['passed'] is True and item['head'] == HEAD and item['evidence']
                        for item in (review, request['ci']))
                and all(request[k] == switch[k] for k in
                        ('main', 'candidate', 'operator', 'workspace', 'projects', 'pilot'))
                and 'previous_operation' not in request, '原请求、授权、复核或预览不符')
    receipt = dict(publish['plan'], after=state)
    created = fingerprint([workspace, KEY, 'publish', None])
    operation = fingerprint([workspace, KEY, 'switch', switch['expected']])
    require(published == dict(status='verified', receipt=receipt, operation=created)
            and result == dict(status='await_platform_link', project=pid,
                               action='switch', expected=switch['expected']), '原始回读不符')
    return dict(operation=operation, expected=switch['expected'], grant=grant, state=state,
                publication=(created, publish['expected'], fingerprint(receipt)),
                files={name: sha256(data).hexdigest() for name, data in raw.items()})


def comment(client, issue, ref):
    require(str(UUID(ref)) == ref, '原帖定位无效')
    rows = client('issue', 'comment', 'list', issue, '--thread', ref, '--tail', '0')
    matches = [row for row in rows if row['id'] == ref and row['issue_id'] == issue]
    require(len(matches) == 1 and matches[0]['revision'] == 1, '原帖缺失或已修订')
    return matches[0]


def original_report(client, archive, proof, post, attachment):
    rows = [a for a in post['attachments'] if a['id'] == attachment and a['comment_id'] == post['id']
            and a['issue_id'] == post['issue_id'] and a['workspace_id'] == client.workspace
            and a['uploader_type'] == 'agent' and a['uploader_id'] == post['author_id']]
    require(len(rows) == 1 and str(UUID(attachment)) == attachment, '无法定位原始发布附件')
    name = rows[0]['filename']
    require(Path(name).name == name and name.endswith('.md'), '原始发布附件类型不符')
    data = private_bytes(archive / name)
    with TemporaryDirectory(dir=os.environ.get('FEIPI_TMP_ROOT')) as temp:
        client('attachment', 'download', attachment, '--output-dir', temp)
        downloaded = Path(temp) / name
        require(downloaded.is_file() and not downloaded.is_symlink() and downloaded.read_bytes() == data,
                '未取得原附件或原机归档与原卡发布附件不同')
    report = data.decode()
    require(LEGACY in report and HEAD in report and proof['publication'][1] in report
            and any(proof['expected'] in line and '`await_platform_link`' in line
                    for line in report.splitlines()), '原附件未同时证实版本、预览与等待结果')
    return name, sha256(data).hexdigest()


def instant(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def evidence(client, operator, request, archive):
    proof = original(archive, client.workspace, operator['id'])
    grant, state = proof['grant'], proof['state']
    issue, pid = grant['issue'], state['project']
    card = client('issue', 'get', issue)
    require(card['workspace_id'] == client.workspace and card['id'] == issue
            and card['project_id'] == grant['project'] and card['creator_type'] == 'member'
            and card['assignee_type'] == 'agent' and card['assignee_id'] == operator['id']
            and card['revision'] > grant['revision'] and card['status'] == 'done'
            and fingerprint(card['description']) == grant['description'] and pid in card['description']
            and not client('issue', 'runs', issue, '--active')
            and all(w['enabled'] is False for w in client('issue', 'wakeup', 'list', issue)),
            '原卡未终结、授权已变或仍可能续接')
    post, change, close = [comment(client, issue, request[k]) for k in ('publication', 'replacement', 'closure')]
    runs = client('issue', 'runs', issue)
    matched = [r for r in runs if r['id'] == grant['run']]
    require(len(matched) == 1, '缺少原 Run')
    run = matched[0]
    require(run['issue_id'] == issue and run['workspace_id'] == client.workspace
            and run['runtime_id'] == operator['runtime_id'] and run['status'] == 'completed'
            and run['agent_id'] == post['author_id'] == operator['id']
            and post['author_type'] == 'agent' and post['source_task_id'] == grant['run']
            and instant(run['started_at']) <= instant(post['created_at']) <= instant(run['completed_at'])
            < instant(change['created_at']) < instant(close['created_at'])
            and all(row['author_type'] == 'member' and row['author_id'] == card['creator_id']
                    and row['content'].strip() for row in (change, close))
            and all(r['completed_at'] and instant(r['completed_at']) <= instant(run['started_at'])
                    for r in runs if r['id'] != run['id']), '原执行来源不符或存在重叠或后续执行')
    name, report = original_report(client, archive, proof, post, request['attachment'])
    flows = index(client, client('workflow', 'list'))
    current = client('project', 'workflow', 'get', pid)
    flow = current['workflow']
    require(current['project_id'] == pid and current['uses_default'] is False
            and flow == flows[flow['id']] and pid in flow['project_ids']
            and flow['description'].endswith(workflow_marker(definition()))
            and not {state['v1'], state['v2']} & flows.keys()
            and not any((f['description'] or '').rstrip().endswith(f'[workbench workflow key: {key}]')
                        for f in flows.values() for key in ('project-maintenance', KEY)),
            '未证实旧定义已停用或替代流程关联不符')
    # 两项成员决定的实际语义和外部副作用由独立复核核实，不能把词语匹配当成许可。
    history = fingerprint([card['revision'], run['id'], run['completed_at'], request['attachment'],
                           [[r['id'], r['content']] for r in (post, change, close)], flows])
    return dict(proof, history=history, report=report, filename=name)
