"""仅由原机管理终端归档旧版未发送的 switch。没有平台写入路径。"""
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from uuid import UUID

from lib import maintenance_delivery as delivery
from lib.agents import agent_identity
from lib.bindings import OPERATOR, require
from lib.cli import CommandError, in_task_context
from lib.maintenance_recovery import fingerprint
from lib.maintenance_release import verify_checkout
from lib.switch_evidence import evidence, private_bytes


AUDIT = 'switch_retirements'
RETIRED = 'retired_unsent'
RESTORED = 'restored_pending'
TABLES = {
    'jobs': 'CREATE TABLE jobs (id TEXT PRIMARY KEY, expected TEXT, result TEXT)',
    'unsent': ('CREATE TABLE unsent (operation TEXT, attempt TEXT PRIMARY KEY, expected TEXT, '
               'action TEXT, reason TEXT, recorded_at TEXT DEFAULT CURRENT_TIMESTAMP)'),
    AUDIT: ('CREATE TABLE switch_retirements (state TEXT PRIMARY KEY, token TEXT, original TEXT, '
            'evidence TEXT, review TEXT, recorded_at TEXT DEFAULT CURRENT_TIMESTAMP)'),
}


def identity(path):
    info = path.stat()
    require(path.resolve() == path and info.st_nlink == 1 and info.st_uid == os.getuid()
            and not info.st_mode & 0o077, '原机账本位置或权限变化')
    return [info.st_dev, info.st_ino]


def checked_schema(db):
    """只认受管入口创建的原表和主键索引。首次预览也必须拒绝未知发送字段和约束。"""
    objects = db.execute('SELECT type,name,tbl_name,sql FROM sqlite_master').fetchall()
    schema = {name: sql for kind, name, _, sql in objects if kind == 'table'}
    require('jobs' in schema and schema.keys() <= TABLES.keys(), '未知账本表')
    allowed = {('table', name, name, TABLES[name]) for name in schema}
    allowed.update(('index', f'sqlite_autoindex_{name}_1', name, None) for name in schema)
    require(len(objects) == len(allowed) and set(objects) == allowed, '账本表结构或索引不符')
    require('unsent' not in schema or not db.execute('SELECT 1 FROM unsent').fetchone(),
            '存在其他撤销记录')
    return schema


def actor_uuid(value):
    """只接受平台回读的规范 UUID，禁止把同一身份的别名当成独立复核人。"""
    require(isinstance(value, str), '执行者或复核人须使用平台 UUID')
    try:
        actor = UUID(value)
    except ValueError:
        raise CommandError('执行者或复核人 UUID 无效') from None
    require(str(actor) == value and actor.version in range(1, 9), '执行者或复核人 UUID 不规范')
    return actor


def independent(review, operator):
    require(isinstance(review, dict) and actor_uuid(review.get('reviewer')) != actor_uuid(operator),
            '缺少独立复核人或执行者自审')


def review_digest(review, token, operator, *, action='apply'):
    independent(review, operator)
    # 原归档契约允许省略 action。单独的回退凭据必须显式指定 rollback。
    require(review.get('action', 'apply') == action, '复核动作与本次处置不符')
    require(review.get('expected') == token
            and review.get('passed') is True and review.get('side_effects_checked') is True
            and isinstance(review.get('evidence'), str) and review['evidence'].strip(),
            '缺少对应预览的独立复核或副作用核实记录')
    return fingerprint(review)


def rollback_digest(review, rollback_review, token, operator):
    # 原复核明确覆盖回退时复用该依据。单独的回退复核不替代原归档凭据。
    if rollback_review is None:
        require(isinstance(review.get('rollback_evidence'), str) and review['rollback_evidence'].strip(),
                '未核实回退依据')
        return review_digest(review, token, operator)
    return review_digest(rollback_review, token, operator, action='rollback')


def snapshot(db, proof, binding, review, rollback_review):
    """只接收原始发布与紧随其后的观察意图。额外操作须另查，不能批量消除未决。"""
    schema = checked_schema(db)
    rows = db.execute('SELECT rowid,id,expected,result FROM jobs ORDER BY rowid').fetchall()
    key, expected = proof['operation'], proof['expected']
    published, preview, receipt = proof['publication']
    require(len(rows) == 2 and rows[0][1:] == (published, preview, receipt)
            and rows[1][1:3] == (key, expected), '原发布回执、未决操作或账本范围不符')
    # 绑定原始三元组、文件身份、同机同版和所有原件。回退只撤销本工具写入的非成功标记。
    original = [key, expected, None]
    token = fingerprint([binding, proof, original, rows[0], rows[1][0],
                         {k: v for k, v in schema.items() if k != AUDIT}])
    marker = f'{RETIRED}:{token}:{fingerprint(review)}'
    events = []
    if AUDIT in schema:
        events = db.execute('SELECT state, token, original, evidence, review '
                            'FROM switch_retirements ORDER BY rowid').fetchall()
        require([r[0] for r in events] in ([RETIRED], [RETIRED, RESTORED])
                and all(r[1:4] == (token, json.dumps(original), fingerprint(proof)) for r in events),
                '恢复凭据或审计顺序不符')
        require(events[0][4] == review_digest(review, token, binding['operator']), '原归档复核摘要不符')
        if len(events) == 2:
            require(events[1][4] == rollback_digest(review, rollback_review, token, binding['operator']),
                    '回退复核摘要不符')
    status = events[-1][0] if events else 'pending'
    require(rows[1][3] == (marker if status == RETIRED else None), '账本结果已变化，停止处置')
    return dict(operation=key, preview=expected, expected=token, status=status, marker=marker)


def transition(db, proof, binding, mode, expected, review, rollback_review=None):
    record = snapshot(db, proof, binding, review, rollback_review)
    token, status = record['expected'], record['status']
    if mode == 'plan':
        require(expected is None, '只读预览不接受写入参数')
    else:
        require(expected == token, '设备、原件、版本或账本与预览不符')
    if mode == 'verify':
        require(status in (RETIRED, RESTORED), '尚未归档')
    if mode in ('apply', 'rollback'):
        digest = review_digest(review, token, binding['operator'])
        target = RETIRED if mode == 'apply' else RESTORED
        if status != target:
            require(status == ('pending' if mode == 'apply' else RETIRED),
                    '不能重放已撤销的处置或回退未归档的记录')
            key, preview = record['operation'], record['preview']
            if mode == 'apply':
                db.execute(TABLES[AUDIT])
            else:
                digest = rollback_digest(review, rollback_review, token, binding['operator'])
            saved = db.execute('INSERT INTO switch_retirements (state,token,original,evidence,review) '
                               'VALUES (?,?,?,?,?)', (target, token, json.dumps([key, preview, None]),
                                                      fingerprint(proof), digest))
            # 保留原键以防旧入口重发。非摘要值永远不能匹配成功回执的 SHA-256。
            old, new = None, record['marker']
            if mode == 'rollback':
                old, new = new, old
            changed = db.execute('UPDATE jobs SET result=? WHERE id=? AND expected=? AND result IS ?',
                                 (new, key, preview, old))
            require(saved.rowcount == changed.rowcount == 1, '归档未完整写入')
            record = snapshot(db, proof, binding, review, rollback_review)
            require(record['status'] == target, '归档读回失败')
    return dict(operation=record['operation'], preview=record['preview'], expected=token,
                status=record['status'], evidence=fingerprint(proof), report=proof['report'])


def recover(client, path, mode, expected):
    require(not in_task_context(), '旧意图处置仅限原机管理终端')
    require(mode in ('plan', 'apply', 'verify', 'rollback'), '操作无效')
    require(hasattr(delivery, 'publication') and hasattr(delivery, 'admin_publication'),
            '须先交付管理端与任务端共用的原机发布互斥')
    path = path.absolute()
    raw = private_bytes(path)
    request = json.loads(raw)
    if 'recheck' in request:
        independent(request['recheck'], request.get('operator'))
    archive = Path(request['archive'])
    ledger = delivery.operator_ledger(client.workspace)
    require(archive.is_relative_to(ledger.parent) and archive.resolve() == archive
            and archive.is_dir() and archive.stat().st_uid == os.getuid()
            and not archive.stat().st_mode & 0o077, '不能定位原机私有发布归档')
    verify_checkout(request)
    try:
        ledger_id = identity(ledger)
        with delivery.publication(client.workspace, ledger) as db:
            operator = delivery.sole_operator(client)
            daemon = delivery.writer_device(client, operator)
            proof = evidence(client, operator, request, archive)
            require(agent_identity(operator)[0] == f"{OPERATOR}-{proof['grant']['project']}"
                    and request['operator'] == operator['id'], '原运维项目或执行者不符')
            binding = dict(operator=operator['id'], workspace=client.workspace, daemon=daemon['daemon_id'],
                           runtime=operator['runtime_id'], ledger=ledger_id, main=request['main'],
                           candidate=request['candidate'], archive=str(archive))
            write = mode in ('apply', 'rollback')
            if write:
                verify_checkout(request)
                current = delivery.sole_operator(client)
                require(current['id'] == operator['id'] and current['runtime_id'] == operator['runtime_id']
                        and delivery.writer_device(client, current)['daemon_id'] == binding['daemon'],
                        '执行机已变化')
            else:
                db.execute('PRAGMA query_only=ON')
            with db:
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                require(identity(ledger) == ledger_id and private_bytes(path) == raw
                        and all(sha256(private_bytes(archive / (name + '.json'))).hexdigest() == digest
                                for name, digest in proof['files'].items())
                        and sha256(private_bytes(archive / proof['filename'])).hexdigest() == proof['report'],
                        '原账本、请求或归档已替换')
                result = transition(db, proof, binding, mode, expected, request.get('review'),
                                    request.get('rollback_review'))
                require(identity(ledger) == ledger_id, '原账本已替换')
        if mode == 'verify' and result['status'] == RETIRED:
            # 释放目录锁后从真正的管理端重新进入。竞争者若抢先获得锁，通行验证失败。
            with delivery.admin_publication(client):
                require(identity(ledger) == ledger_id, '通行检查期间账本已替换')
                result['admin_check'] = 'passed'
        return result
    except sqlite3.Error as exc:
        raise CommandError('未确认本地归档，先用只读预览核查原账本') from exc
