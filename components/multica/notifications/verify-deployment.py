#!/usr/bin/env python3
"""在本轮身份下只读核对一张卡的待部署请求。仅输出预览，不写通知来源。"""
import argparse
from datetime import datetime, timedelta, timezone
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


class Inactive(Unverified):
    """有明确反证。只撤下本次入口，不能推断其他卡的状态。"""


RECOVERY = {
    'scope': '核对任务身份、原卡与已有私有视图的归属和项目范围',
    'dependencies': '复核原卡未结计数、前置结果与反向关系',
    'locator': '核对项目仓库、原生发行记录或关联 PR。均缺时核对首屏正式版本及仓库标签指向',
    'identity': '由身份维护方核实 Multica 已有 GitHub 关联及隔离只读用户身份',
    'github': '核对隔离身份的读取范围、仓库、正式工作流、标签与当前运行，勿借用个人登录',
    'consumer': '重读原卡、摘要和请求版本，确认未撤回后再做隔离预览',
}


def require(condition, reason):
    if not condition:
        raise Unverified(reason)


def number(value):
    return type(value) is int and value > 0


def multica(*args):
    # 预览限受管任务。读取私有视图无需先证明当前 Run 或读取凭据。
    require(os.environ.get('MULTICA_AGENT_ID'), '部署预览须由指定 Agent 执行')
    binary = os.environ.get('MULTICA_CLI_PATH') or 'multica'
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


def linked_promotion(links, get, repos, workspace):
    merged = [p for p in links if p['provider'] == 'github' and p['workspace_id'] == workspace
              and p['state'] == 'merged' and p['snapshot_available'] is True and p['snapshot_stale'] is False
              and p['repo_owner'] + '/' + p['repo_name'] in repos]
    require(len(merged) == 1 and number(merged[0]['number']),
            '无原生发行定位，且缺少唯一可核验的已合入关联 PR')
    link, = merged
    repo = link['repo_owner'] + '/' + link['repo_name']
    require(repos.count(repo) == 1, '项目仓库绑定不唯一')
    pr = get(f"/repos/{repo}/pulls/{link['number']}")
    sha = pr['merge_commit_sha']
    require(pr['merged'] is True and number(pr['number']) and pr['number'] == link['number']
            and pr['base']['repo']['full_name'] == repo
            and pr['base']['ref'] == 'main' and re.fullmatch('[0-9a-f]{40}', sha), '无法确认关联 PR 合入结果')
    return dict(repository=repo, target_sha=sha, release_environment='release-public',
                repository_id=pr['base']['repo']['id'], pull_request=link['number'])


def release_target(read, get, card):
    """发行字段只定位查询。批准标记、评论及标签不参与判定。"""
    resources = read('project', 'resource', 'list', card['project_id'])
    repos = []
    bindings = [row for row in resources if row['resource_type'] == 'github_repo']
    for row in bindings:
        if (row['workspace_id'] == card['workspace_id']
                and row['project_id'] == card['project_id']):
            match = re.fullmatch(r'https://github\.com/([\w-]+/[\w-][\w.-]*)',
                                 row['resource_ref']['url'].removesuffix('.git'), re.ASCII)
            if match:
                repos.append(match[1])
    require(repos, '项目没有可核实的仓库绑定')
    metadata = card.get('metadata', {})
    require(isinstance(metadata, dict), '原卡元数据不可核实')
    if 'git.release.authorization' not in metadata:
        links = read('issue', 'pull-requests', card['id'])['pull_requests']
        require(isinstance(links, list), '关联 PR 清单不可核实')
        if links:
            return linked_promotion(links, get, repos, card['workspace_id'])
        # 只有明确的空清单才能走这里。损坏的元数据、冲突或过期 PR 不得降级。
        require(len(bindings) == len(repos) == 1, '无关联 PR 且项目未唯一绑定 GitHub 仓库')
        return dict(repository=repos[0], release_environment='release-public', locator='project_workflow')
    release = metadata['git.release.authorization']
    if isinstance(release, str):
        release = json.loads(release)
    require(isinstance(release, dict) and release.get('schema') == 'release-tag-authorization.v1'
            and release.get('issue_id') == card['id']
            and re.fullmatch(r'[\w-]+/[\w-][\w.-]*', release.get('repository', ''), re.ASCII)
            and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,127}', release.get('tag', ''))
            and re.fullmatch('[0-9a-f]{40}', release.get('target_sha', ''))
            and isinstance(release.get('release_environment'), str) and release['release_environment'].strip(),
            '原卡发行定位字段不完整或不匹配')
    require(repos.count(release['repository']) == 1, '项目未唯一绑定对应仓库')
    return {k: release[k] for k in ('repository', 'tag', 'target_sha', 'release_environment')}


def linked_id(profile):
    # Multica 0.15.0 服务端从 OAuth 取得的数字 ID 和登录名派生。忽略可编辑的 git_email。
    login = profile.get('github_login')
    address = profile.get('github_noreply_email') or ''
    if isinstance(login, str) and re.fullmatch('[a-zA-Z0-9-]+', login):
        match = re.fullmatch(r'([1-9][0-9]*)\+' + re.escape(login) + r'@users\.noreply\.github\.com', address)
        if match:
            return int(match[1])
    return None


def github_user(get, profile, checks):
    checks['stage'] = 'identity'
    actor = get('/user')
    uid = actor['id']
    require(actor['type'] == 'User' and number(uid) and actor['login'], 'GitHub 当前用户不可核实')
    checks['same_user'] = uid == linked_id(profile) and actor['login'].casefold() == profile['github_login'].casefold()
    return uid


def tag_commit(get, base, tag):
    ref = get(base + '/git/ref/tags/' + tag)
    require(ref['ref'] == 'refs/tags/' + tag, '发行标签不匹配')
    obj = ref['object']
    if obj['type'] == 'tag':
        require(re.fullmatch('[0-9a-f]{40}', obj['sha']), '标签标识无效')
        annotated = get(base + '/git/tags/' + obj['sha'])
        require(annotated['sha'] == obj['sha'] and annotated['tag'] == tag, '附注标签已变化')
        obj = annotated['object']
    require(obj['type'] == 'commit' and re.fullmatch('[0-9a-f]{40}', obj['sha']), '发行标签未指向有效提交')
    return obj['sha']


def promotion(row, tag):
    # 同一工作流还可在 main 私建候选，正式晋升必须在版本标签上执行。
    return (isinstance(tag, str) and re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag)
            and row.get('path') == '.github/workflows/release.yml'
            and row.get('display_title') == '正式发行晋升 · ' + tag and number(row.get('workflow_id')))


def waiting_run(get, target, observe_attempt=None):
    repo, tag, sha = target['repository'], target['tag'], target['target_sha']
    base = '/repos/' + repo
    require(target['release_environment'] != 'release-internal', '私有准备或预检不属于正式发布')
    direct = target.get('locator') == 'project_workflow'
    if direct:
        repository = get(base)
        require(repository['full_name'] == repo and number(repository['id'])
                and repository.get('archived') is False and repository.get('disabled') is False,
                '无法核实当前项目的活动仓库')
        workflow = get(base + '/actions/workflows/release.yml')
        require(workflow['path'] == '.github/workflows/release.yml' and workflow['state'] == 'active'
                and number(workflow['id']), '无法核实当前正式发行工作流')
    else:
        require(tag_commit(get, base, tag) == sha, '发行标签与候选不符')
    events = ['push']
    if target['release_environment'] == 'release-public':
        events.append('workflow_dispatch')
    path = base + '/actions/runs'
    matches = []
    for event in events:
        rows = get(path + '?event=' + event + '&status=waiting&head_sha=' + sha + '&per_page=100')
        runs = rows['workflow_runs']
        require(isinstance(runs, list) and type(rows['total_count']) is int and rows['total_count'] == len(runs) <= 100,
                '待部署运行列表不完整')
        for row in runs:
            if row['event'] != event or row['head_sha'] != sha or row['head_branch'] != tag:
                continue
            if event == 'workflow_dispatch' and not promotion(row, row['head_branch']):
                if direct and (row.get('workflow_id') == workflow['id'] or row.get('path') == workflow['path']):
                    raise Unverified('当前工作流的正式晋升约定不匹配')
                continue
            matches.append(row)
    if not matches:
        raise Inactive('当前候选没有匹配的等待运行')
    require(len(matches) == 1, '发行没有唯一的当前等待运行')
    item, = matches
    if direct:
        require(item['event'] == 'workflow_dispatch' and item['workflow_id'] == workflow['id']
                and item['repository']['id'] == repository['id'], '运行未匹配项目仓库和正式工作流')
    if 'pull_request' in target:
        require(item['event'] == 'workflow_dispatch' and number(target['repository_id'])
                and item['repository']['id'] == target['repository_id'], '关联 PR 未匹配同仓库的手动晋升')
    require(number(item['id']) and number(item['run_attempt']) and item['status'] == 'waiting'
            and item['conclusion'] is None, '运行未处在审批等待阶段')

    def note_attempt(row):
        # 列表和详情是两次独立读取。只将同仓同运行的尝试号用于否决回退。
        require(number(row['id']) and row['id'] == item['id'] and number(row['run_attempt'])
                and number(item['repository']['id'])
                and all(number(row[k]['id']) and row[k]['id'] == item['repository']['id']
                        and row[k]['full_name'] == repo for k in ('repository', 'head_repository')),
                '仓库或运行尝试不符')
        if observe_attempt is not None:
            observe_attempt(row['repository']['id'], row['id'], row['run_attempt'])

    note_attempt(item)
    path += '/' + str(item['id'])
    run = get(path)
    note_attempt(run)
    if item['event'] == 'workflow_dispatch':
        require(promotion(run, run['head_branch']) and run['workflow_id'] == item['workflow_id'],
                '正式晋升工作流已变化')
    require(all(run[k] == item[k] for k in ('id', 'run_attempt', 'head_sha', 'head_branch', 'event',
                                             'status', 'conclusion'))
            and all(run.get(k) == item.get(k) for k in ('path', 'workflow_id'))
            and all('workflow_id' not in row or number(row['workflow_id']) for row in (item, run)),
            '仓库、候选或运行尝试已变化')
    return path, run


def pending(get, target, profile, checks, observe_attempt=None):
    uid = github_user(get, profile, checks)
    checks['stage'] = 'github'
    # 即使尚未关联两端身份，也可以独立核查已授权仓库，不输出动作链接。
    path, run = waiting_run(get, target, observe_attempt)
    checks['waiting_run'] = True
    deployments = get(path + '/pending_deployments')
    require(isinstance(deployments, list), '待部署响应不完整')
    matches = [d for d in deployments if d['environment']['name'] == target['release_environment']]
    if not matches:
        raise Inactive('待部署已撤回、已处理或当前无对应环境')
    require(len(matches) == 1 and number(matches[0]['environment']['id']), '待部署已撤回、已处理或环境不唯一')
    deployment, = matches
    require(type(deployment['current_user_can_approve']) is bool and isinstance(deployment['reviewers'], list),
            '待部署审核资格不可核实')
    checks['can_approve'] = deployment['current_user_can_approve'] is True
    checks['named_user'] = any(r['type'] == 'User' and number(r['reviewer']['id'])
                               and r['reviewer']['id'] == uid for r in deployment['reviewers'])
    require(checks['same_user'], '两端本人身份未核实')
    if not (checks['can_approve'] and checks['named_user']):
        raise Inactive('当前用户不是可操作的具名审核人')
    proof = dict(repository=target['repository'], repository_id=run['repository']['id'],
                 event=run['event'], tag=run['head_branch'], environment=target['release_environment'],
                 path=run.get('path'), display_title=run.get('display_title') if run['event'] == 'workflow_dispatch' else None,
                 pull_request=target.get('pull_request'),
                 id=run['id'], run_attempt=run['run_attempt'], environment_id=deployment['environment']['id'],
                 head_sha=run['head_sha'], status=run['status'], conclusion=run['conclusion'],
                 user_id=uid, reviewer_user_ids=[uid], current_user_can_approve=True)
    if 'workflow_id' in run:
        proof['workflow_id'] = run['workflow_id']
    return proof


def presentation(read, card):
    # 客户端仍会取回原文、核对作者和修订。只使用当前负责席的最新顶层待决摘要。
    rows = read('issue', 'comment', 'list', card['id'], '--roots-only', '--summary', '--compact')
    latest = max(rows, key=lambda row: (row['created_at'], row['id']), default={})
    heading = latest.get('content', '').strip().removeprefix('/note').strip().splitlines()
    require(card.get('assignee_type') == 'agent' and card.get('assignee_id')
            and latest.get('author_type') == 'agent' and latest['author_id'] == card['assignee_id']
            and not latest.get('reply_count') and heading and heading[0] == '### 待你决策',
            '缺少客户端要求的当前负责席待决摘要')
    return dict(author_id=latest['author_id'], comment_id=latest['id'], comment_revision=latest['revision'])


def verify(read, get, workspace, view_id, issue, client, checks, observe_attempt=None):
    checks.clear()
    checks['stage'] = 'scope'
    profile, projects = subject(read, view_id, workspace)
    checks['profile_link'] = linked_id(profile) is not None
    card = read('issue', 'get', issue)
    require(card['id'] == issue and card['workspace_id'] == workspace and card['project_id'] in projects,
            '卡片不属于私有视图项目范围')
    checks['blocked'] = card['status'] == 'blocked'
    require(isinstance(card['status'], str) and card['status'], '原卡状态不可核实')
    if not checks['blocked'] or re.match(r'^\[KIT-SYNTHETIC:[0-9a-f]{12}\] ', card.get('title') or ''):
        raise Inactive('原卡未处于 Blocked 或属于隔离试点')
    checks['stage'] = 'dependencies'
    dependencies = {}

    def lookup(dep):
        result = read('issue', 'get', dep)
        dependencies[dep] = result.get('revision')
        return result

    require(client.dependencies_satisfied(card, lookup,
                                          lambda: [p for p in read('project', 'list') if p['id'] in projects]),
            '前置仍未解除或无法核实成功结果')
    checks['dependencies'] = True
    checks['stage'] = 'locator'
    target = release_target(read, get, card)
    checks['project_repository'] = True
    checks['locator'] = target.get('locator', 'pull_request' if 'pull_request' in target else 'metadata')
    checked = datetime.now(timezone.utc)
    if target.get('locator') == 'project_workflow':
        candidate = client.public_candidate(card)
        checks['candidate_context'] = 'unresolved'
        require(candidate, '无关联 PR，首屏正式版本缺失或无法区分发行候选和历史提交')
        checks['candidate_context'] = 'history' if candidate.history else 'single_sha'
        target['tag'] = candidate.tag
        checks['stage'] = 'identity'
        require(checks['profile_link'], '两端本人身份未核实')
        checks['stage'] = 'github'
        sha = tag_commit(get, '/repos/' + target['repository'], target['tag'])
        checks['tag_matches'] = candidate.matches_tag_commit(sha)
        require(checks['tag_matches'], '首屏候选与正式标签冲突')
        target['target_sha'] = sha
    else:
        commits, tags = client.visible_release_refs(card)
        candidate = client.single_candidate(card, commits, tags, structured=True)
        require(candidate == target['target_sha'], '首屏发行候选不符或不唯一')
        if 'pull_request' in target:
            require(len(tags) == 1 and re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', next(iter(tags))),
                    '关联 PR 缺少本次发行标签或标签不唯一')
            target['tag'], = tags
        require(not tags or tags == {target['tag']}, '首屏发行标签不符或不唯一')
    try:
        run = pending(get, target, profile, checks, observe_attempt)
    except Exception:
        # 允许原系统独立诊断，但身份缺口不能被后续的空列表覆盖。
        if not checks['profile_link'] or checks.get('same_user') is False:
            checks['stage'] = 'identity'
            raise Unverified('两端本人身份未核实') from None
        raise
    checks['stage'] = 'consumer'
    source = f"{run['repository']}:{run['id']}:{run['run_attempt']}:{run['environment_id']}"
    entry = f"https://github.com/{run['repository']}/actions/runs/{run['id']}/attempts/{run['run_attempt']}"
    record = {k: card[k] for k in ('workspace_id', 'project_id', 'revision', 'description_revision',
                                    'last_activity_at')}
    if target.get('locator') == 'project_workflow':
        run['tag_commit'] = target['target_sha']
        record['presentation'] = 'project_workflow'
    else:
        record.update(presentation(read, card))
    expiry = checked + timedelta(seconds=client.MAX_EVIDENCE_AGE)
    require(time.time() < expiry.timestamp(), '本次核验证据已过期')
    record.update(issue_id=issue, request_id=source, source='live_protection_rule', source_ref=source,
                  dependency_revisions=dependencies,
                  decider_id=profile['id'], action='github_deployment', current_candidate=run['head_sha'],
                  candidate=target['target_sha'], entry=entry, checked_at=checked.isoformat(),
                  expires_at=expiry.isoformat(), state='pending', can_act=True, run=run, chat_id='preview-only')
    return card, record


def checked_preview(read, get, workspace, view_id, issue, scratch, checks, observe_attempt=None):
    spec = importlib.util.spec_from_file_location('preview_client', Path(__file__).with_name('task-notifications.py'))
    client = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(client)
    client.cli = lambda config, *args: (read(*args), '')
    card, record = verify(read, get, workspace, view_id, issue, client, checks, observe_attempt)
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
        fresh, proof = verify(read, get, workspace, view_id, issue, client, checks, observe_attempt)
        require(fresh == card and proof.keys() == record.keys()
                and all(v == proof[k] for k, v in record.items() if k not in ('checked_at', 'expires_at'))
                and client.eligible(config, issue, fresh, record, time.time())
                and f"[打开本次审批]({proof['entry']})" in message['rich_message']['markdown'],
                '预览前请求已变化')
        actions.append(proof['entry'])
        return len(actions)

    for _ in range(3):  # 建立隔离基线、投递到假通道、重复读取。
        client.tick(config, state, collect, capture)
    require(actions == [record['entry']], '客户端未确认唯一动作，请核对摘要、候选及当前版本')
    return {'preview': True, 'entry': actions[0], 'candidate': record['candidate'], 'count': 1}, record


def preview(read, get, workspace, view_id, issue, scratch, checks=None):
    result, _ = checked_preview(read, get, workspace, view_id, issue, scratch, {} if checks is None else checks)
    return result


def diagnostic(exc, checks, scope):
    inactive = isinstance(exc, Inactive)
    result = dict(preview=False, count=0, scope=scope, checks=checks,
                  state='inactive' if inactive else 'unverified',
                  reason=str(exc) if isinstance(exc, Unverified) else '原系统读取失败或返回结构不完整，未核验')
    if not inactive:
        result.update(owner='运维', recovery=RECOVERY[checks.get('stage', 'scope')])
        if checks.get('candidate_context') == 'unresolved' or checks.get('tag_matches') is False:
            result['recovery'] = ('请发行系统核对原卡与正式标签，提供 git.release.authorization 或唯一已合入的关联 PR，'
                                  '并在原卡首屏明确唯一当前提交。勿从历史、评论或链接猜配。')
    return result


def probe(read, get, workspace, view_id, issue, root, *, binding=None, observe_attempt=None):
    """单卡快照。确认无待办才删除，接入故障用无动作的标记替换旧项。"""
    checks = {}
    try:
        require(root and os.path.isabs(root) and workspace, '缺少项目隔离目录或工作区身份')
        with tempfile.TemporaryDirectory(dir=root) as directory:
            result, record = checked_preview(read, get, workspace, view_id, issue, Path(directory), checks,
                                             observe_attempt)
        if binding is None:
            return result, {}
        require(binding['workspace_id'] == workspace and binding['decision_owner_id'] == record['decider_id']
                and number(binding['github_user_id']) and binding['github_user_id'] == record['run']['user_id']
                and re.fullmatch('[1-9][0-9]*', binding['telegram_chat_id']), '受管接收人与当前请求不符')
        return result, {issue: dict(record, chat_id=binding['telegram_chat_id'])}
    except Exception as exc:
        result = diagnostic(exc, checks, issue)
        if binding is None or isinstance(exc, Inactive):
            return result, {}
        return result, {issue: dict(workspace_id=workspace, issue_id=issue, state='unverified',
                                    checked_at=datetime.now(timezone.utc).isoformat())}


def access(read, get):
    checks = {'stage': 'identity'}
    try:
        profile = read('user', 'profile', 'get')
        checks['profile_link'] = linked_id(profile) is not None
        require(checks['profile_link'], 'Multica 缺少可核实的 GitHub 身份绑定')
        github_user(get, profile, checks)
        require(checks['same_user'], '两端本人身份未核实')
        return dict(state='identity_verified', checks=checks)
    except Exception as exc:
        return diagnostic(exc, checks, '当前主体的全部 GitHub 审核')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-access', action='store_true', help='只核对两端本人身份，不查卡片或仓库')
    parser.add_argument('--view', type=UUID, help='本人的私有视图 UUID')
    parser.add_argument('--issue', type=UUID, help='要核对的原卡 UUID')
    args = parser.parse_args()
    if args.check_access and not (args.view or args.issue):
        result = access(multica, github)
    elif args.view and args.issue and not args.check_access:
        result, _ = probe(multica, github, os.environ.get('MULTICA_WORKSPACE_ID'),
                          str(args.view), str(args.issue), os.environ.get('FEIPI_TMP_ROOT'))
    else:
        parser.error('请单独使用 --check-access，或同时提供 --view 和 --issue')
    if 'checks' in result:
        result['checks']['isolated_github_input'] = bool(os.environ.get('FEIPI_GITHUB_PREVIEW_TOKEN'))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get('preview') or result.get('state') == 'identity_verified' else 2


if __name__ == '__main__':
    raise SystemExit(main())
