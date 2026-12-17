#!/usr/bin/env python3
"""在本轮身份下只读核对一张卡的待部署请求。仅输出预览，不写通知来源。"""
import argparse
from datetime import datetime, timezone
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from uuid import UUID


class Unverified(Exception):
    """仅传递固定原因，不回显正文、环境和服务端错误。"""


def require(condition, reason):
    if not condition:
        raise Unverified(reason)


def number(value):
    return type(value) is int and value > 0


def multica(*args):
    binary = os.environ.get('MULTICA_CLI_PATH', '')
    require(os.path.isabs(binary) and os.environ.get('MULTICA_AGENT_ID')
            and (os.environ.get('MULTICA_TASK_ENV_FILE') or os.environ.get('MULTICA_TASK_ID')),
            '缺少本轮 Multica 身份')
    # 不把独立的 GitHub 身份传给平台命令。
    env = {k: v for k, v in os.environ.items() if k.startswith('MULTICA_') or k in ('HOME', 'TMPDIR', 'PATH')}
    result = subprocess.run([binary, *args, '--output', 'json'], env=env, capture_output=True, timeout=30)
    require(result.returncode == 0, '原卡、私有视图或项目资源不可读')
    return json.loads(result.stdout)


def github(endpoint):
    # 仅由隔离的只读运行环境注入。固定主机与 GET，不读取个人配置或跟随跳转。
    token = os.environ.get('FEIPI_GITHUB_PREVIEW_TOKEN')
    require(token, '缺少隔离的 GitHub 只读身份')
    conn = http.client.HTTPSConnection('api.github.com', timeout=15)
    try:
        conn.request('GET', endpoint, headers={'Accept': 'application/vnd.github+json',
                     'Authorization': 'Bearer ' + token, 'User-Agent': 'kit-deployment-preview'})
        response = conn.getresponse()
        require(response.status == 200, 'GitHub 原系统未返回可核验结果')
        return json.load(response)
    finally:
        conn.close()


def subject(read, view_id, workspace):
    profile = read('user', 'profile', 'get')
    view = read('view', 'get', view_id)
    require(view.get('id') == view_id and view.get('workspace_id') == workspace
            and isinstance(view['query'].get('projectFilters'), list)
            and 'project' not in view['query'].get('negatedFilters', [])
            and view.get('visibility') == 'private' and view.get('owner_id')
            and view['owner_id'] == profile['id'],
            '私有视图归属不符')
    return profile, view['query']['projectFilters']


def binding(read, card, owner):
    # 视图仅用于核对私有主体和项目范围。绑定来自原卡本人置顶的同版记录。
    pins = [p for p in card.get('pinned_comments', []) if p.get('author_type') == 'member'
            and p.get('author_id') == owner and p.get('content', '').startswith('kit-deployment-v1\n')]
    require(len(pins) == 1, '原卡缺少唯一的本人部署绑定')
    pin, = pins
    rows = read('issue', 'comment', 'list', card['id'], '--thread', pin['id'], '--tail', '1')
    require(len(rows) == 1, '绑定已有回复或不可回读')
    root, = rows
    require(all(root[k] == pin[k] for k in ('id', 'content', 'revision', 'author_id', 'author_type'))
            and root['issue_id'] == card['id'] and root.get('pinned_at')
            and root.get('pinned_by_type') == 'member' and root.get('pinned_by_id') == owner
            and not root.get('parent_id') and not root.get('resolved_at'), '本人绑定已变化或失效')
    link = json.loads(root['content'].split('\n', 1)[1])
    require(link['issue_id'] == card['id'] and link['project_id'] == card['project_id']
            and link['workspace_id'] == card['workspace_id'] and link['member_id'] == owner
            and number(link['description_revision']) and link['description_revision'] == card['description_revision']
            and all(number(link[k]) for k in ('github_user_id', 'repository_id', 'run_id', 'run_attempt',
                                              'environment_id', 'comment_revision'))
            and re.fullmatch('[0-9a-f]{40}', link['candidate'])
            and re.fullmatch(r'[\w-]+/[\w-][\w.-]*', link['repository'], re.ASCII)
            and all(isinstance(link[k], str) and link[k].strip()
                    for k in ('environment', 'comment_id', 'author_id')), '卡片与绑定不符')
    resources = read('project', 'resource', 'list', card['project_id'])
    matches = [r for r in resources if r['resource_type'] == 'github_repo'
               and r['project_id'] == card['project_id'] and r['workspace_id'] == card['workspace_id']
               and r['resource_ref']['url'].removesuffix('.git') == 'https://github.com/' + link['repository']]
    require(len(matches) == 1, '项目未绑定对应仓库')
    # 已有发行元数据仅作否决条件，永不凭该字段放行。
    release = card.get('metadata', {}).get('git.release.authorization')
    if release is not None:
        release = json.loads(release) if isinstance(release, str) else release
        require(release['issue_id'] == card['id'] and release['repository'] == link['repository']
                and release['target_sha'] == link['candidate'] and release['decision'] == 'approved'
                and release['release_environment'] == link['environment'], '发行范围与卡片冲突')
    return link


def pending(get, link, login):
    require(isinstance(login, str) and login.strip(), '当前 Multica 成员没有可核对的 GitHub 绑定')
    actor = get('/user')
    uid = link['github_user_id']
    require(actor['type'] == 'User' and number(actor['id']) and actor['id'] == uid
            and actor['login'].casefold() == login.casefold(), 'GitHub 当前身份不符')
    path = f"/repos/{link['repository']}/actions/runs/{link['run_id']}"
    run = get(path)
    require(run['status'] == 'waiting' and run['conclusion'] is None, '运行未处在审批等待阶段')
    require(number(run['id']) and run['id'] == link['run_id'] and number(run['run_attempt'])
            and run['run_attempt'] == link['run_attempt'] and run['head_sha'] == link['candidate']
            and all(number(run[k]['id']) and run[k]['id'] == link['repository_id']
                    and run[k]['full_name'] == link['repository'] for k in ('repository', 'head_repository')),
            '仓库、候选或运行尝试已变化')
    deployments = get(path + '/pending_deployments')
    matches = [d for d in deployments if number(d['environment']['id'])
               and d['environment']['id'] == link['environment_id']]
    require(len(matches) == 1, '待部署已撤回、已处理或环境不唯一')
    deployment, = matches
    require(deployment['environment']['name'] == link['environment']
            and deployment['current_user_can_approve'] is True, '环境不符或当前无法操作')
    require(any(r['type'] == 'User' and number(r['reviewer']['id'])
                and r['reviewer']['id'] == uid for r in deployment['reviewers']), '本人不是具名审核人')
    return dict(repository=link['repository'], id=run['id'], run_attempt=run['run_attempt'],
                environment_id=link['environment_id'], head_sha=run['head_sha'], status=run['status'],
                conclusion=run['conclusion'], user_id=uid, reviewer_user_ids=[uid], current_user_can_approve=True)


def verify(read, get, workspace, view_id, issue):
    profile, projects = subject(read, view_id, workspace)
    owner = profile['id']
    card = read('issue', 'get', issue)
    require(card['id'] == issue and card['workspace_id'] == workspace and card['project_id'] in projects
            and card['status'] == 'blocked' and card['blocked_count'] == 0 and not card['blocked_by'],
            '非目标 Blocked 卡或存在依赖记录')
    link = binding(read, card, owner)
    expiry = datetime.fromisoformat(link['expires_at'].replace('Z', '+00:00'))
    require(expiry.tzinfo and time.time() < expiry.timestamp(), '原卡绑定已过期')
    checked = datetime.now(timezone.utc)
    run = pending(get, link, profile.get('github_login'))
    require(time.time() < expiry.timestamp(), '查询期间原卡绑定已过期')
    source = f"{run['repository']}:{run['id']}:{run['run_attempt']}:{run['environment_id']}"
    entry = f"https://github.com/{run['repository']}/actions/runs/{run['id']}/attempts/{run['run_attempt']}"
    record = {k: card[k] for k in ('workspace_id', 'project_id', 'revision', 'description_revision',
                                    'last_activity_at')}
    record.update({k: link[k] for k in ('candidate', 'author_id', 'comment_id', 'comment_revision', 'expires_at')})
    record.update(issue_id=issue, request_id=source, source='live_protection_rule', source_ref=source,
                  decider_id=owner, action='github_deployment', current_candidate=run['head_sha'], entry=entry,
                  checked_at=checked.isoformat(), state='pending', can_act=True, run=run, chat_id='preview-only')
    return card, record


def preview(read, get, workspace, view_id, issue, scratch):
    card, record = verify(read, get, workspace, view_id, issue)
    spec = importlib.util.spec_from_file_location('preview_client', Path(__file__).with_name('task-notifications.py'))
    client = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(client)
    client.cli = lambda config, *args: (read(*args), '')
    config = dict(workspace_id=workspace, workspace_slug='preview', web_url='https://multica.ai',
                  decision_source=str(scratch / 'verified.json'), decision_owner_id=record['decider_id'],
                  telegram_chat_id='preview-only', github_user_id=record['run']['user_id'])
    state = scratch / 'preview-state.json'
    client.private_write(config['decision_source'], {issue: record})
    actions = []

    def collect(*_):
        return {'issues': {issue: card}}

    def capture(_, message):
        # 只保存动作入口。再次向两端求证，绝不调用正式发送器。
        fresh, proof = verify(read, get, workspace, view_id, issue)
        require(fresh == card and all(v == proof[k] for k, v in record.items() if k != 'checked_at')
                and client.eligible(config, issue, fresh, proof, time.time())
                and f"[打开本次审批]({proof['entry']})" in message['rich_message']['markdown'],
                '预览前请求已变化')
        actions.append(proof['entry'])
        return len(actions)

    for _ in range(3):  # 建立隔离基线、投递到假通道、重复读取。
        client.tick(config, state, collect, capture)
    require(actions == [record['entry']], '客户端未确认唯一动作，请核对摘要、候选及当前版本')
    return {'preview': True, 'entry': actions[0], 'candidate': record['candidate'], 'count': 1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--view', required=True, type=UUID, help='本人的私有视图 UUID')
    parser.add_argument('--issue', required=True, type=UUID, help='要核对的原卡 UUID')
    args = parser.parse_args()
    try:
        root = os.environ.get('FEIPI_TMP_ROOT')
        workspace = os.environ.get('MULTICA_WORKSPACE_ID')
        require(root and os.path.isabs(root) and workspace, '缺少项目隔离目录或工作区身份')
        with tempfile.TemporaryDirectory(dir=root) as directory:
            result = preview(multica, github, workspace, str(args.view), str(args.issue), Path(directory))
    except Unverified as exc:
        result = {'preview': False, 'count': 0, 'reason': str(exc)}
    except Exception:
        result = {'preview': False, 'count': 0, 'reason': '原系统读取失败或返回结构不完整，未核验'}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['preview'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
