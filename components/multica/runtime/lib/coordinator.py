"""独立 Coordinator 由平台保存，只按明确指定的 ID 维护 Codex 系统代理。"""
from copy import copy
from subprocess import TimeoutExpired
from typing import Callable, NamedTuple
from uuid import UUID

from lib.agents import agent_identity, encoded
from lib.bindings import require
from lib.cli import CommandError, select
from lib.config import check_config
from lib.engineering_check import READ_ERRORS, local_devices, runtime_problem
from lib.plan import read_selection

PROXY_ARGS = ['-c', 'features.respect_system_proxy=true']


def read_coordinator(client, uid):
    row = client('agent', 'get', uid)
    require(row['workspace_id'] == client.workspace and row['id'] == uid and row['name'] == 'Coordinator'
            and not agent_identity(row)[0] and not row.get('archived_at') and row.get('enabled', True)
            and row['status'] in ('idle', 'working', 'busy') and row['permission_mode'] == row['visibility'] == 'private'
            and not row.get('invocation_targets'), '目标须为当前工作区已启用的独立私有 Coordinator')
    return row


def check_runtime(client, row):
    rid = row['runtime_id']
    require(rid, 'Coordinator 未绑定执行机')
    runtime = select(client('runtime', 'list'), rid, ['id'], 'Coordinator 执行机')
    require(runtime['workspace_id'] == client.workspace, '执行机工作区不符')
    problem = runtime_problem(row, {rid: runtime}, local_devices(client), '', set())
    require(not problem, f'Coordinator 执行机异常，{problem}')


def preview(publisher, uid):
    # 私有 Agent 在不同 profile 的可见性不同。只在预览前尝试同工作区的其他连接。
    failure = None
    for connection in publisher.connections:
        client = publisher
        try:
            if len(publisher.connections) > 1:
                client = copy(publisher)
                client.use_connection(connection)
                client.connections = [connection]
                if not any(row['id'] == uid and row['workspace_id'] == publisher.workspace
                           and row.get('runtime_id') in connection.runtime_ids for row in client('agent', 'list')):
                    continue
            before = read_coordinator(client, uid)
            check_runtime(client, before)
            return client, before
        except READ_ERRORS as error:
            failure = error
    if failure:
        raise failure
    raise CommandError('未找到可见且绑定 Coordinator 的本机连接')


class ProxyUpdate(NamedTuple):
    recheck: Callable[[], None]
    update: Callable[[], None]


def prepare_proxy(publisher, snapshot):
    uid = read_selection('输入通用 Coordinator 的完整 Agent ID，回车取消：')
    require(uid and uid != 'q', '已取消，未写入')
    try:
        uid = str(UUID(uid))
    except ValueError:
        raise CommandError('请提供完整的 Agent UUID') from None
    client, before = preview(publisher, uid)
    print(f"工作区 {client.workspace} · CLI profile {client.connections[0].profile} · "
          f"私有 Coordinator {uid} · Codex Runtime {before['runtime_id']}")
    if before['custom_args'] == PROXY_ARGS:
        print('系统代理参数已就绪，无需写入。')
        return
    # CLI 替换整个数组。遇到其他参数不猜测覆盖顺序，也不把现场值传回命令行。
    require(before['custom_args'] == [], 'Coordinator 已有其他 custom_args，保留原参数，请先核对')
    print(f'仅更新 custom_args：[] → {encoded(PROXY_ARGS)}')
    print('CLI 会整体替换参数，无法锁定其他终端或网页的编辑。请确保本次独占修改。')

    def recheck():
        check_runtime(client, before)
        check_config(snapshot)
        require(read_coordinator(client, uid) == before, '确认期间 Coordinator 已变化，请重新盘点')

    def update():
        recheck()
        try:
            client('agent', 'update', uid, '--custom-args', encoded(PROXY_ARGS), output=False)
        except (CommandError, TimeoutExpired, KeyboardInterrupt):
            print('更新回执不明，查回同一 Agent，不重发。')
        saved = read_coordinator(client, uid)
        expected = dict(before, custom_args=PROXY_ARGS, updated_at=saved['updated_at'], status=saved['status'])
        require(saved == expected, 'Coordinator 回读与预期不符，请核对原对象，勿重复写入')
        print('已回读 Coordinator，系统代理参数已保存，其他配置与预览一致。')

    return ProxyUpdate(recheck, update)
