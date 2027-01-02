"""生产发布的只读边界。仅迁移时盘点受影响项目的原卡、执行和唤醒。"""
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from dataclasses import dataclass
from datetime import datetime, timezone
from json import JSONDecodeError
import subprocess
import sys
from time import sleep
from pathlib import Path

from lib.bindings import digest, require
from lib.cli import CommandError
from lib.maintenance_recovery import SKILL, WAIT_HISTORY, LEGACY_REGISTRATION
from lib.maintenance_release import index
from lib.release_restart import ARCHIVE, restart_candidate
from lib.release_reads import batch, first_reads, parallel, stage
from lib.release_verify import effective_flow, project_identity
from lib.workflow import last_description_line, workflow_version, visible_projects

# 仅装载 Kit 内受管脚本。业务判断和生产核对调用相同的函数。
sys.path.insert(0, str(SKILL / 'scripts'))
try:
    import general_wait
    import release
    from wait import thread_proof
finally:
    sys.path.pop(0)


class ReleaseClient:
    """短暂断线只重读明确列出的查询。任何写操作只提交一次。"""
    def __init__(self, client, progress=None):
        self.client, self.progress = client, progress

    def __copy__(self):
        return ReleaseClient(copy(self.client), self.progress)

    def __getattr__(self, key):
        return getattr(self.client, key)

    def __call__(self, *args, **kwargs):
        rows = self.request(*args, **kwargs)
        if args[:2] != ('agent', 'list') or not rows:
            return rows

        def complete(row):
            # CLI 的列表可能省略指令。只补缺失字段，不用详情覆盖列表快照。
            if row.get('archived_at') or 'instructions' in row:
                return row
            detail = self('agent', 'get', row['id'])
            require(all(row[k] == detail[k] for k in ('id', 'workspace_id', 'updated_at'))
                    and isinstance(detail.get('instructions'), str), '角色详情缺失或读取期间发生变化')
            return dict(row, instructions=detail['instructions'])
        return parallel(complete, rows)

    def request(self, *args, **kwargs):
        read = args[:2] in {
            ('agent', 'get'), ('agent', 'tasks'), ('agent', 'list'), ('autopilot', 'list'),
            ('project', 'get'), ('project', 'list'), ('workflow', 'list'), ('workflow', 'get'),
            ('issue', 'list'), ('issue', 'get'), ('issue', 'runs'), ('issue', 'timeline'),
            ('issue-status', 'list'), ('skill', 'list'), ('skill', 'get'), ('runtime', 'list'),
            ('squad', 'list'), ('daemon', 'status')
        } or args[:3] in {
            ('issue', 'wakeup', 'list'), ('issue', 'comment', 'list'), ('project', 'resource', 'list'),
            ('project', 'workflow', 'get'), ('squad', 'member', 'list')
        }

        def count():
            self.progress.count('cli')
            if args[0] == 'issue' or args[:2] == ('agent', 'tasks'):
                self.progress.count('issues' if args[0] == 'issue' else 'tasks')

        if self.progress:
            count()
        if read:
            for delay in (1, 3):
                try:
                    return self.client(*args, **kwargs)
                except (CommandError, subprocess.TimeoutExpired):
                    if self.progress:
                        self.progress.count('retries')
                        count()
                    sleep(delay)
        return self.client(*args, **kwargs)


class ComponentPreview(ReleaseClient):
    def __init__(self, client):
        super().__init__(client)
        self.packages = {}

    def __call__(self, *args, **kwargs):
        # 组件菜单只需列表；进入整批发布后再建立含指令的快照。
        result = self.request(*args, **kwargs)
        if args[:2] == ('skill', 'get') and args[3:] == ('--with-content',):
            self.packages[args[2]] = result
        return result


def inventory(client, project):
    seen, total = {}, None
    while True:
        page = client('issue', 'list', '--project', project, '--include-closed', '--limit', '100',
                      '--offset', str(len(seen)),
                      '--fields', 'id,workspace_id,project_id,revision,status,assignee_id,parent_issue_id,metadata')
        if total is None:
            total = page['total']
        batch = index(client, page['issues'] or [])
        require(all(r['project_id'] == project for r in batch.values()), '迁移清单包含其他项目工单')
        require(total == page['total'] and page['offset'] == len(seen) and not seen.keys() & batch.keys(),
                '工单分页有变化')
        seen.update(batch)
        if not page['has_more']:
            require(len(seen) == total, '工单清单不完整')
            return seen
        require(batch and len(seen) < total, '工单分页异常')


def wake_signature(rule):
    item = dict(rule)
    if item.get('kind') == 'event' and (item.get('condition') or {}).get('type') == 'other_issue':
        # 依赖事件的下次探测时间由服务端滚动更新。定时任务的唤醒时间始终逐字核对。
        item.pop('next_fire_at', None)
        item.pop('updated_at', None)
    return item


def active(client, uid, known=None):
    runs = client('issue', 'runs', uid, '--active')
    fields = ('workspace_id', 'id', 'issue_id', 'agent_id', 'runtime_id', 'status', 'started_at',
              'kind', 'trigger_comment_id', 'delivered_comment_ids', 'wakeup_id')
    running = {r['id']: {k: r.get(k) for k in fields} for r in runs}
    require(len(running) == len(runs) and all(r['issue_id'] == uid and r['workspace_id'] == client.workspace
                                             for r in runs), '原卡执行身份异常')
    rules = client('issue', 'wakeup', 'list', uid)
    if known is not None:
        known['issue', 'runs', uid, '--active'] = runs
        known['issue', 'wakeup', 'list', uid] = rules
    enabled = [r for r in rules if r.get('enabled') is not False or r.get('paused_reason')]
    require(all(r['issue_id'] == uid for r in enabled), '原卡唤醒归属不符')
    return running, {r['id']: wake_signature(r) for r in enabled}


def general_reads(client, card, record, pool, known=None):
    """只为这张已确认等待的卡并发获取第一组原件。每项只取一次，复读直达 CLI。"""
    uid = card['id']
    queries = [
        ('issue', 'runs', uid),
        ('issue', 'timeline', uid, '--action', 'created,status_changed,assignee_changed,project_changed',
         '--tail', '4000'),
        ('project', 'get', card['project_id']),
        ('issue', 'runs', uid, '--active'),
        ('issue', 'wakeup', 'list', uid),
        ('issue', 'timeline', uid, '--action', 'created,status_changed,assignee_changed', '--tail', '3'),
        ('issue', 'comment', 'list', uid, '--thread', record['source'], '--full'),
    ]
    known = known or {}
    first = {args: pool.submit(client, *args) for args in queries if args not in known}

    def read(*args):
        future = first.pop(args, None)
        return future.result() if future else client(*args)
    return first_reads(client, known, read)


def waiting_proof(client, row, flow, state, pool=None, known=None):
    uid = row['id']
    card = client('issue', 'get', uid)
    require(all(card[k] == row[k] for k in row), '原卡在盘点中有变化')
    known = known or {}

    def remember(*args):
        value = client(*args)
        # pending 校验已被替代的历史登记时也会读取旧帖。只交接给同卡首次预演，
        # 当前等待原帖的前后两次读取仍独立。
        if args[:2] in (('issue', 'runs'), ('issue', 'timeline'), ('issue', 'comment')):
            known[args] = value
        return value

    runs = remember('issue', 'runs', uid)
    pending = WAIT_HISTORY['pending'](remember, card, runs)
    if not pending:
        return None
    key, _ = pending
    require(flow and row['project_id'] in visible_projects(flow), '等待没有明确的项目流程')
    try:
        return resume_proof(client, card, flow, state, pool, known, runs, pending)
    except (CommandError, JSONDecodeError, UnicodeError):
        raise
    except ValueError:
        if key != WAIT_HISTORY['KEY']:
            raise
        return restart_candidate(card, flow, state, pending, runs)


def resume_proof(client, card, flow, state, pool, known, runs, pending):
    key, record = pending
    if last_description_line(flow) == '[workbench workflow key: kit-general]':
        current = WAIT_HISTORY['context_digests'](card, flow)[0]
        if (workflow_version(flow) != 1 and key != WAIT_HISTORY['KEY']
                and record['digest'] == WAIT_HISTORY['wait_digest'](current, record)):
            return ('current', record['digest'])
        read = general_reads(client, card, record, pool, known) if pool else client
        proof = general_wait.preview(read, card, flow, thread_proof)
        require(not proof['dispatch'] and proof['installed'] == (workflow_version(flow) == 2),
                'General 接管凭据不符')
        return ('general', proof['marker'])
    require(not any(state) and last_description_line(flow) == '[workbench workflow key: kit-engineering]',
            '有未核实的在途等待')
    proof = WAIT_HISTORY['transfer_plan'](client, card, flow, flow['steps'], pending, runs,
                                         datetime.now(timezone.utc), LEGACY_REGISTRATION)
    require(not proof['dispatch'] and (not proof.get('checkpoint') or
            (proof['installed'] and proof['checkpoint'] in flow['description'].splitlines())),
            '工程原帖检查点或接管指纹不符')
    return ('engineering', proof['original'], proof['marker'])


@dataclass
class Window:
    cards: dict
    states: dict
    waits: dict
    schedules: str

    def markers(self, flow):
        pids = visible_projects(flow)
        return sorted(p[1] for uid, p in self.waits.items()
                      if self.cards[uid]['project_id'] in pids and p[0] == 'general')

    def running(self, pids):
        return {rid for uid, (active_runs, _) in self.states.items() if self.cards[uid]['project_id'] in pids
                for rid in active_runs}

    def recheck(self, client, *, include_idle=False):
        def confirm(uid):
            state = self.states[uid]
            if any(state):
                card = client('issue', 'get', uid)
                require(all(card[k] == v for k, v in self.cards[uid].items()) and active(client, uid) == state,
                        '原卡、执行或唤醒有变化')
            elif include_idle:
                require(active(client, uid) == state, '原卡出现新增执行或唤醒')
        parallel(confirm, self.states)


def window(client, flows, bar=None):
    table = {}
    for flow in flows.values():
        for pid in visible_projects(flow):
            require(pid not in table, '项目同时引用多个流程')
            table[pid] = flow

    cards = {}
    for pid in table:
        rows = inventory(client, pid)
        require(not cards.keys() & rows.keys(), '迁移项目的工单清单重叠')
        cards.update(rows)
    opened = [r for r in cards.values() if r['status'] not in ('done', 'cancelled')]
    # 优先处理有等待登记的卡片。
    if bar:
        bar.total = len(opened)

    def registered(row):
        return any(k == 'kit_external_wait' or k.startswith(('kit_external_wait.', 'kit_wait.'))
                   for k in row['metadata'])

    def inspect(row):
        known = {} if registered(row) else None
        if row['status'] == 'blocked' and known is None and any(k.startswith(ARCHIVE) for k in row['metadata']):
            raise CommandError(f"工单 {row['id']} 已留存旧等待但仍在阻塞列，请核对上次派发记录")
        state = active(client, row['id'], known)
        proof = None
        if known is not None:
            try:
                proof = waiting_proof(client, row, table.get(row['project_id']), state, pool, known)
            except ValueError as error:
                raise CommandError(f"工单 {row['id']} · {error}") from error
        if bar:
            bar.advance()
        return row['id'], state, proof

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = parallel(inspect, sorted(opened, key=registered, reverse=True), limit=12)
    states = {uid: state for uid, state, _ in results}
    waits = {uid: proof for uid, _, proof in results if proof}
    pilots = client('autopilot', 'list')
    require(len(pilots['autopilots']) == pilots['total'], '调度清单不完整')
    return Window(cards, states, waits, digest(index(client, pilots['autopilots'])))


def check_scope(client, projects, flows):
    current, observed = parallel(lambda kind: index(client, client(kind, 'list')), ['project', 'workflow'])
    require(project_identity(current) == project_identity(projects)
            and observed == flows, '项目范围或流程配置已变化')


def functional(client, projects, flows, seat_ids, routes=None):
    """逐项目走发布入口。写卡、发布回填和幂等性只在隔离用例运行。"""
    def verify(pid):
        project = projects[pid]
        read = first_reads(client, routes[pid]) if routes is not None else client
        flow = flows.get(project['workflow_id'])
        if not flow or flow.get('is_default'):
            binding = read('project', 'workflow', 'get', pid)
            effective_flow(project, binding, flows)
            require(binding['uses_default'], '默认流程关联已变化')
            return 0
        marker = last_description_line(flow)
        if marker == '[workbench workflow key: kit-general]':
            try:
                release.route(read, client.workspace, pid)
            except release.CommandError as error:
                require('只允许在当前项目绑定的受管工程流程' in str(error), '普通项目归版拒绝原因不符')
            else:
                raise CommandError('普通项目错误启用了 Release 父卡')
        else:
            fid, seats, stage = release.route(read, client.workspace, pid)
            require(fid == flow['id'] and stage == 'delivery' and (marker != '[workbench workflow key: kit-engineering]'
                    or seats == seat_ids), '工程 Release 路由与声明不符')
            return 1
        return 0

    allowed = sum(batch(client, '核对 Release 路由', projects, verify))
    print(f'线上只读检查通过，{allowed} 个工程项目可归版，{len(projects)-allowed} 个普通项目拒绝归版。', flush=True)
    with stage(client, '隔离回放父卡与等待'):
        isolated_tests()
    print('隔离回放通过，覆盖父卡关联、回填关闭、Delivery、原帖与嵌套等待和重复事件。', flush=True)


def isolated_tests():
    # 与通过全量哈希检查的原件同源。拒绝缺失或未实际执行的验收。
    cases = SKILL / 'tests/test_release.py'
    require(cases.is_file(), '缺少归版验收用例')
    result = subprocess.run([sys.executable, '-I', '-B', '-m', 'unittest', 'discover', '-v', '-s',
                             str(cases.parent), '-p', cases.name], check=True, capture_output=True,
                            text=True, timeout=60)
    for name in ('test_attach_and_replay', 'test_close_and_replay', 'test_engineering_only', 'test_delivery_path'):
        require(any(line.startswith(name + ' ') and line.endswith(' ... ok') for line in result.stderr.splitlines()),
                f'缺少成功的隔离验收 {name}')
    tests = Path(__file__).resolve().parents[2] / 'tests'
    waits = subprocess.run([sys.executable, '-I', '-B', '-m', 'unittest', 'discover', '-v', '-s',
                            str(tests), '-p', 'test_release_verify.py'], check=True, capture_output=True,
                           text=True, timeout=60)
    for name in ('test_nested_reply_and_replay', 'test_direct_reply_and_duplicate_marker'):
        require(any(line.startswith(name + ' ') and line.endswith(' ... ok') for line in waits.stderr.splitlines()),
                f'缺少成功的等待接续验收 {name}')
