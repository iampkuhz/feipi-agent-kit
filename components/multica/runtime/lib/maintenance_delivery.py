"""运维任务受管入口。每次仅允许已独立复核的创建、单个零迁移切换或原路回退。"""
from contextlib import closing, contextmanager
from fcntl import LOCK_EX, LOCK_NB, flock
import json
import os
from pathlib import Path
import pwd
import sqlite3
import subprocess
from uuid import UUID

from lib.agents import agent_identity
from lib.bindings import OPERATOR, SKILL, declarations, identity, operator_limits, require
from lib.cli import CommandError, in_task_context
from lib.config import concurrency_problem
from lib.project_run import current_task
from lib.maintenance_recovery import fingerprint
from lib.maintenance_release import (definition, gate, manifest, observe, pinned, preview,
                                     receipt, verify_checkout)
from lib.workflow import apply_workflow, workflow_marker


def operator_data():
    # 不随各 Run 的 HOME、临时目录、profile 或 checkout 派生另一份发布账本。
    return Path(pwd.getpwuid(os.getuid()).pw_dir) / '.local/share/multica/projects/multica-ops/data'


def operator_ledger(workspace):
    require(str(UUID(workspace)) == workspace, '工作区标识无效')
    root = operator_data()
    require(Path(os.environ.get('FEIPI_DATA_DIR') or root) == root and root.is_absolute()
            and root.resolve() == root and root.is_dir() and root.stat().st_uid == os.getuid()
            and not root.stat().st_mode & 0o077, '无法证明使用原运维目录，禁止分账本发布')
    return root / f'maintenance-{workspace}.sqlite3'


@contextmanager
def publication(workspace, ledger):
    """只打开原账本。目录锁跨越远端调用，进程退出后仍由未决意图拦截。"""
    require(ledger == operator_ledger(workspace), '发布须沿用原运维账本')
    directory = os.open(ledger.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            flock(directory, LOCK_EX | LOCK_NB)
        except BlockingIOError as exc:
            raise CommandError('同一工作区仍有未确认的发布，原写入者尚未退出') from exc
        require(ledger.is_file() and not ledger.is_symlink() and ledger.stat().st_nlink == 1
                and ledger.stat().st_uid == os.getuid() and not ledger.stat().st_mode & 0o077,
                '原运维账本缺失或不安全，须核实历史未决操作，禁止另建')
        with closing(sqlite3.connect(ledger.as_uri() + '?mode=rw', uri=True, timeout=10)) as db:
            require(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone(),
                    '无法核实原运维账本，禁止以空库发布')
            yield db
    finally:
        os.close(directory)


def sole_operator(client):
    operators = [row for row in client('agent', 'list')
                 if (agent_identity(row)[0] or '').startswith(OPERATOR + '-')]
    require(len(operators) == 1, '无法确定唯一运维写入设备')
    return operators[0]


def writer_device(client, agent):
    """只有 Cloud 当前绑定的本机 daemon 能进入同一写域。"""
    runtime = [r for r in client('runtime', 'list') if r['id'] == agent['runtime_id']]
    daemon = client('daemon', 'status')
    role = declarations()[0][OPERATOR]
    require(agent_identity(agent)[1] == role['version'] and not agent.get('archived_at')
            and not concurrency_problem(agent, operator_limits(role)[0])
            and agent['runtime_bound'] is True and agent['visibility'] == agent['permission_mode'] == 'private'
            and len(runtime) == 1 and runtime[0]['workspace_id'] == agent['workspace_id'] == client.workspace
            and runtime[0]['provider'] == 'codex' and runtime[0]['runtime_mode'] == 'local'
            and runtime[0]['status'] == 'online' and daemon['status'] == 'running'
            and daemon['daemon_id'] and daemon['daemon_id'] == runtime[0]['daemon_id'],
            '当前设备不是运维角色绑定的执行机，禁止跨设备发布')
    return daemon


@contextmanager
def admin_publication(client):
    """管理终端的 General 写入也须避开运维任务及崩溃遗留的意图。"""
    with publication(client.workspace, operator_ledger(client.workspace)) as db:
        writer_device(client, sole_operator(client))
        require(not db.execute('SELECT 1 FROM jobs WHERE result IS NULL LIMIT 1').fetchone(),
                '仍有未确认的发布，先在原运维账本查回')
        yield


def check_operator(client, request):
    """只用 CLI 已认证的当前任务。不得以请求文件指定其他调用者、执行机或工作区。"""
    grant = request['grant']
    require(in_task_context() and grant['run'] == current_task(), '提交者必须为当前注入任务')
    actor = os.environ['MULTICA_AGENT_ID']
    workspace = client.workspace
    issue = client('issue', 'get', grant['issue'])
    pid = issue['project_id']
    project = client('project', 'get', pid)
    agent = client('agent', 'get', actor)
    resources = client('project', 'resource', 'list', pid)
    roles, _ = declarations()
    identity(project, agent, resources, roles[OPERATOR])
    require(request['operator'] == agent['id'] == actor
            and agent_identity(agent) == (f'{OPERATOR}-{pid}', roles[OPERATOR]['version'])
            and [s['name'] for s in agent['skills']] == [SKILL]
            and resources[0]['resource_ref']['url'].rstrip('/') == 'https://github.com/iampkuhz/feipi-agent-kit'
            and agent['workspace_id'] == project['workspace_id'] == workspace == issue['workspace_id']
            and issue['id'] == grant['issue'] and pid == grant['project'] == project['id']
            and issue['assignee_type'] == 'agent' and issue['assignee_id'] == actor
            and issue['status'] == 'in_progress' and issue['blocked_count'] == 0
            and issue['revision'] == grant['revision']
            and fingerprint(issue['description']) == grant['description']
            and request['pilot'] in issue['description']
            and pid not in request['projects'], '原卡、发布范围或运维身份发生变化')
    active = client('issue', 'runs', issue['id'], '--active')
    current = sole_operator(client)
    require(current['id'] == actor and current['runtime_id'] == agent['runtime_id']
            and agent_identity(current) == agent_identity(agent), '运维执行机或身份发生变化')
    daemon = writer_device(client, current)
    require(len(active) == 1 and active[0]['id'] == grant['run']
            and active[0]['runtime_id'] == agent['runtime_id'] and active[0]['workspace_id'] == workspace
            and any(row['task_id'] == grant['run'] and row['issue_id'] == issue['id']
                    and row['phase'] == 'running' for row in daemon['active_tasks'])
            and active[0]['agent_id'] == actor and active[0]['status'] == 'running'
            and active[0]['issue_id'] == issue['id'], '运维执行者或在途任务不符')


class DefinitionWriter:
    """拒绝通用写命令。写前核对完整参数、原始复核对象与刚读回的运维身份。"""
    def __init__(self, reader, request, spec):
        self.reader = reader
        self.workspace = reader.workspace
        self.request = request
        self.spec = spec
        self.attempted = False

    def _send(self, args):
        verify_checkout(self.request)
        check_operator(self.reader, self.request)
        require(getattr(self.reader, 'cli', None), '缺少受管发布 CLI')
        command = [self.reader.cli, *args, '--output', 'json']
        require(not self.attempted, '禁止重复提交同一发布请求')
        # 一旦进入 CLI，超时、非零退出或解析失败都不能证明平台未执行。
        self.attempted = True
        return subprocess.run(command, text=True, capture_output=True, timeout=90)

    def __call__(self, *args):
        if args[:3] == ('project', 'workflow', 'set'):
            plan = self.request['plan']
            before, action = plan['before'], plan['action']
            target = before['previous_flow' if action == 'rollback' else 'target_flow']
            require(action in ('switch', 'rollback') and args[3:] == (before['project'], target)
                    and plan == preview(self.reader, before['project'], action == 'rollback'),
                    '只能关联本次预览中零迁移的项目')
            result = self._send(args)
            require(result.returncode == 0, '任务未获关联回执，核对实际状态，禁止切换凭据')
            return json.loads(result.stdout)
        if args[:2] != ('workflow', 'create'):
            return self.reader(*args)
        spec = self.spec
        description = (f'{spec["description"]}\n\n[workbench workflow version: {spec["version"]}]\n'
                       f'{workflow_marker(spec)}')
        require(len(args) == 8 and args[:-1] == (
            'workflow', 'create', '--name', spec['name'], '--description', description, '--steps-file')
            and json.loads(Path(args[-1]).read_text(encoding='utf-8')) == spec['steps'],
            '只能创建已复核的未绑定定义')
        result = self._send(args)
        if result.returncode:
            message = result.stderr.lower()
            if any(word in message for word in ('forbidden', '403', 'permission denied', 'not authorized')):
                raise CommandError('平台拒绝当前任务创建未绑定定义，保留原请求，不切换个人凭据')
            raise CommandError('定义发布未取得回执，核对平台结果后再处理')
        return json.loads(result.stdout)


def record_rejection(db, key, attempt, plan, error):
    """仅转存当前进程确认从未发出的意图。审计失败或结果已变化时不释放。"""
    db.execute('BEGIN IMMEDIATE')
    saved = db.execute('INSERT INTO unsent (operation, attempt, expected, action, reason) VALUES (?,?,?,?,?)',
                       (key, attempt, plan['expected'], plan['action'], type(error).__name__))
    require(saved.rowcount == 1, '撤销记录未保存，保留未决意图')
    removed = db.execute('DELETE FROM jobs WHERE id=? AND expected=? AND result IS NULL',
                         (key, plan['expected']))
    require(removed.rowcount == 1, '发布记录已变化，保留原账本核查')
    db.commit()


def deliver(client, request, ledger, *, writer=DefinitionWriter):
    """按已批准的单个差异执行。重复调用只查原操作。提交意图后绝不靠超时重发。"""
    plan = request['plan']
    state, action = plan['before'], plan['action']
    require(action in ('publish', 'switch', 'rollback') and state['workspace'] == client.workspace
            and state['spec'] == fingerprint(definition()) and state['owner'] != request['operator'],
            '工作区、声明或操作不符')
    gate(plan, request)
    require(request['review']['expected'] == plan['expected']
            and request['review']['issue'] == request['grant']['issue']
            and request['review']['description'] == request['grant']['description']
            and request['review']['projects'] == request['projects']
            and request['review']['main'] == request['main']
            and request['review']['reviewer'] != state['owner'], '独立复核未覆盖本次动作')
    verify_checkout(request)
    check_operator(client, request)
    pid = state['project']
    pin = manifest(request, state)
    # 同版重复发布不能因重启、Run 或预览时间不同变成新操作。
    prior_action = request.get('previous_operation')
    intent = [client.workspace, definition()['key'], action, pin if action == 'publish' else plan['expected']]
    if prior_action:
        require(action in ('switch', 'rollback') and prior_action['status'] == 'verified'
                and prior_action['receipt']['action'] == ('rollback' if action == 'switch' else 'switch')
                and prior_action['receipt']['after'] == state
                and request['review']['previous_operation'] == prior_action['operation'],
                '已验前序操作与本次状态不符')
        intent.append(prior_action['operation'])
    key = fingerprint(intent)
    attempt = fingerprint([key, plan['expected'], request['grant'], request['review']])
    with publication(client.workspace, ledger) as db:
        db.execute('CREATE TABLE IF NOT EXISTS unsent (operation TEXT, attempt TEXT PRIMARY KEY, '
                   'expected TEXT, action TEXT, reason TEXT, recorded_at TEXT DEFAULT CURRENT_TIMESTAMP)')
        db.execute('BEGIN IMMEDIATE')
        require(not db.execute('SELECT 1 FROM unsent WHERE attempt=?', (attempt,)).fetchone(),
                '原请求已在发送前撤销，请重新核对授权、预览和独立复核')
        if prior_action:
            saved = db.execute('SELECT result FROM jobs WHERE id=?', (prior_action['operation'],)).fetchone()
            require(saved == (fingerprint(prior_action['receipt']),), '前序操作未在本账本核实')
        prior = db.execute('SELECT expected, result FROM jobs WHERE id=?', (key,)).fetchone()
        if prior:
            require(prior[0] == plan['expected'], '已有另一发布意图，先核实原始结果')
            db.commit()
            after = observe(client, pid)
        else:
            # 提交意图后必须释放 SQLite 事务才能调用平台。用同一账本的未决记录
            # 覆盖此后的调用、读回和进程中断窗口，仅原操作可回查。
            require(db.execute('SELECT 1 FROM jobs WHERE result IS NULL LIMIT 1').fetchone() is None,
                    '同一工作区仍有未确认的发布，须先用原请求核对结果')
            require(preview(client, pid, action == 'rollback') == plan, '发布前态变化，未执行')
            spec = pinned(definition(), pin) if action == 'publish' else definition()
            db.execute('INSERT INTO jobs VALUES(?,?,NULL)', (key, plan['expected']))
            db.commit()
            sender = None
            try:
                sender = writer(client, request, spec)
                if action == 'publish':
                    apply_workflow(sender, {}, spec, None)
                else:
                    target = state['previous_flow' if action == 'rollback' else 'target_flow']
                    sender('project', 'workflow', 'set', pid, target)
            except (ValueError, OSError, subprocess.SubprocessError, KeyError, TypeError) as error:
                if type(sender) is DefinitionWriter and not sender.attempted:
                    record_rejection(db, key, attempt, plan, error)
                    raise CommandError(f'发送前已拒绝并记录撤销。{error}') from error
                # 丢回执亦要在本轮主动查回，结果不明保留意图。
                after = observe(client, pid)
                if action == 'publish' and not after['target_flow']:
                    raise CommandError(f'未查到定义，停止重发。{error}') from None
            else:
                after = observe(client, pid)
        if after == state and action != 'publish' and not (prior and prior[1]):
            return dict(action=action, project=pid, status='await_platform_link', expected=plan['expected'])
        result = receipt(plan, request, after)
        digest = fingerprint(result)
        db.execute('UPDATE jobs SET result=? WHERE id=? AND (result IS NULL OR result=?)',
                   (digest, key, digest))
        require(db.execute('SELECT result FROM jobs WHERE id=?', (key,)).fetchone()[0] == digest,
                '同一操作的读回发生变化，停止推广')
        db.commit()
        return dict(status='verified', receipt=result, operation=key)
