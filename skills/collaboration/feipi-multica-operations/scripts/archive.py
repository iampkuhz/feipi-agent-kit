"""只读核验原 GitHub Actions 封存 Run 及下载的原始制品。"""
from datetime import datetime
from hashlib import sha256
import re
from urllib.parse import quote

from delivery import CommandError, run_json


def source(value):
    match = re.fullmatch(r'actions:([A-Za-z0-9-]+/[A-Za-z0-9_.-]+)/([1-9][0-9]*)/'
                         r'([1-9][0-9]*)/([0-9a-f]{40})/([^/\s]+)', value)
    if not match or match[1].split('/')[1] in ('.', '..'):
        raise CommandError('封存来源须为 actions:仓库/工作流编号/Run编号/完整head/制品名')
    return match[1], int(match[2]), int(match[3]), match[4], match[5]


def instant(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def verify(value, args, now):
    repo, workflow, run_id, head, name = source(value)

    def get(path):
        return run_json(['gh', 'api', '--hostname', 'github.com', f'repos/{repo}/{path}'])

    path = f'actions/runs/{run_id}'
    run = get(path)
    if (run['id'] != run_id or run['workflow_id'] != workflow or run['head_sha'] != head
            or run['repository']['full_name'] != repo or run['head_repository']['full_name'] != repo):
        raise CommandError('封存 Run、来源仓库、工作流或候选不符')
    attempt = run['run_attempt']
    if (run['status'] != 'completed' or run['conclusion'] != 'success' or attempt != args.attempt
            or not args.archive or not args.artifact_id or args.artifact_id < 1):
        raise CommandError('原席核对最新 attempt 的成功结论、制品 ID 和原始 ZIP，禁止重新派发')
    item = get(f'actions/artifacts/{args.artifact_id}')
    origin = item['workflow_run']
    if (item['id'] != args.artifact_id or item['name'] != name or item['expired'] is not False
            or origin['id'] != run_id or origin['head_sha'] != head or item['size_in_bytes'] <= 0
            or not instant(run['run_started_at']) <= instant(item['created_at']) <= now < instant(item['expires_at'])):
        raise CommandError('封存制品来源、版本或有效期不符')
    # 同一个 Run 的旧制品仍能下载。用具体 attempt 的作业窗口排除旧包。
    jobs = get(f'{path}/attempts/{attempt}/jobs?per_page=100')['jobs']
    if not any(job['run_id'] == run_id and job['run_attempt'] == attempt and job['head_sha'] == head
               and job['conclusion'] == 'success' and instant(job['started_at']) <= instant(item['created_at'])
               <= instant(job['completed_at']) for job in jobs):
        raise CommandError('未证实制品在本次 attempt 的成功作业期间创建')
    digest = sha256()
    with args.archive.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
        if not stream.tell() or item['digest'] != 'sha256:' + digest.hexdigest():
            raise CommandError('原始制品与 GitHub 摘要不符')
    branch = run['head_branch']
    if not branch or get('git/ref/heads/' + quote(branch, safe='/'))['object']['sha'] != head:
        raise CommandError('源分支已换版或无法核实，保留等待')
    return dict(run=run_id, head=head, attempt=attempt, artifact=item['id'], digest=item['digest'],
                expires_at=item['expires_at'])
