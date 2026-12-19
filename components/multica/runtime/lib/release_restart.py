"""只在全量验收后从新版待办入口接回旧卡。"""
import subprocess
from time import monotonic, sleep

from lib.bindings import digest, require
from lib.cli import CommandError
from lib.maintenance_recovery import ACTIVE, WAIT_HISTORY
from lib.workflow import last_description_line

KEY = WAIT_HISTORY['KEY']
ARCHIVE = 'kit_upgrade_restart.'


def restart_candidate(card, flow, state, pending, runs):
    key, record = pending
    uid = card['id']
    require(key == KEY and not any(state) and not record.get('at')
            and card['status'] == 'blocked' and not card['blocked_count']
            and card['assignee_type'] == 'agent' and card['assignee_id'] == record['owner']
            and not flow.get('is_default') and card['project_id'] in flow['project_ids']
            and last_description_line(flow) in ('[workbench workflow key: kit-engineering]',
                                                '[workbench workflow key: kit-general]'),
            '等待仍有依赖、定时器、执行或归属不明确，保留原卡')
    WAIT_HISTORY['original_run'](card, runs, record['owner'], record['run'])
    require(all(r['status'] in ('completed', 'succeeded', 'cancelled', 'failed') for r in runs),
            '有未结束的执行，无法重新派发')
    require(not any(k.startswith(('kit_wait.', KEY + '.')) for k in card['metadata']),
            '存在其他等待或已消费记录，请核对原卡')
    require(ARCHIVE + digest([uid, card['metadata'][KEY]])[:20] not in card['metadata'],
            '已留存同一等待登记，请查上次升级记录，勿重复启动')
    return ('restart', key, card.get('identifier') or uid, sorted(r['id'] for r in runs))


def restart_one(job, uid, proof):
    from lib.release_state import active
    c = job.client
    row = job.before.cards[uid]
    pid = row['project_id']
    flow = job.flows[job.projects[pid]['workflow_id']]
    binding = c('project', 'workflow', 'get', pid)
    require(binding['project_id'] == pid and not binding['uses_default'] and binding['workflow'] == flow,
            '升级后项目绑定变化，未派发')
    todo, = [s for s in flow['steps'] if s['status_key'] == 'todo']
    handler = todo.get('handler') or {}
    owner = handler.get('id') if handler.get('type') == 'agent' else None
    if handler.get('type') == 'project_lead' and job.projects[pid]['lead_type'] == 'agent':
        owner = job.projects[pid]['lead_id']
    require(owner and owner in job.live_agents, '新版待办缺少可用接手人')
    raw = row['metadata'][KEY]
    archive = ARCHIVE + digest([uid, raw])[:20]
    expected = dict(row['metadata'])

    def current():
        card = c('issue', 'get', uid)
        require(card['metadata'] == expected and not card['blocked_count'] and all(
            card[k] == v for k, v in row.items() if k not in ('metadata', 'revision')),
            '原卡或等待记录变化，请重新盘点')
        require(not any(active(c, uid)) and sorted(r['id'] for r in c('issue', 'runs', uid)) == proof[3],
                '原卡已出现执行或唤醒，不重复派发')
        return card

    card = current()
    require(card['revision'] == row['revision'] and archive not in expected, '原卡已有处理记录，请核对上次结果')
    job.journal.add('restart-' + digest(uid), dict(issue=uid, original=row, owner=owner))
    # 先在同一卡留存原始登记并读回。失去回执时不重发任何写请求。
    c('issue', 'metadata', 'set', uid, '--key', archive, '--type', 'string', '--value', raw, output=False)
    expected[archive] = raw
    archived = current()
    require(archived['revision'] == card['revision'] + 1, '留存登记时原卡有并发修改，未清理等待')
    c('issue', 'metadata', 'delete', uid, '--key', KEY, output=False)
    del expected[KEY]
    require(current()['revision'] == archived['revision'] + 1, '清理等待时原卡有并发修改，未重新启动')
    try:
        c('issue', 'status', uid, 'todo', output=False)
    except (CommandError, OSError, subprocess.TimeoutExpired):
        # 网络错误不能证明命令未执行，只用新的 Run 判断结果。
        pass
    deadline = monotonic() + 10
    while True:
        saved = c('issue', 'get', uid)
        runs = [r for r in c('issue', 'runs', uid) if r['id'] not in proof[3]]
        if runs:
            require(len(runs) == 1 and runs[0]['issue_id'] == uid and runs[0]['workspace_id'] == c.workspace
                    and runs[0]['agent_id'] == owner and runs[0]['status'] in ACTIVE | {'completed', 'succeeded'}
                    and saved['metadata'].get(archive) == raw and KEY not in saved['metadata'],
                    '新版派发结果与预期不符，请查原卡，不重复启动')
            job.journal.add('started-' + digest(uid), dict(issue=uid, run=runs[0]['id']))
            return
        if monotonic() >= deadline:
            raise CommandError('未收到新版执行记录，请核对原卡运行列表，不重复启动')
        sleep(1)


def restart_tasks(job):
    failed = []
    for uid, proof in job.before.waits.items():
        if proof[0] != 'restart':
            continue
        try:
            restart_one(job, uid, proof)
            print(f'已按新版流程启动 · {proof[2]}')
        except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
            failed.append(f'{uid} · {error}')
    require(not failed, '配置已升级，以下原卡需核对派发结果，勿重复启动\n' + '\n'.join(failed))
