"""日常和资讯的切入、回退与剩余步骤，和原发布意图共用 SQLite 事务。"""
import json

from lib.bindings import require
from lib.maintenance_delivery import ledger_snapshot
from lib.maintenance_recovery import fingerprint


def pending_owner(db, state):
    """丢失关联的负责人设置不能被重新解释为项目原有负责人。"""
    cycles = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='route_cycles'").fetchone():
        cycles = dict(db.execute('SELECT start, entry FROM route_cycles WHERE project=?', (state['project'],)))
    pending = [start for start, entry in cycles.items() if entry is None]
    require(len(pending) <= 1, '无法确认唯一的负责人设置步骤')
    initial = dict(state, owner=None)
    expected = route_expected(initial, False)
    for key, digest in db.execute('SELECT id, result FROM jobs WHERE expected=? AND result IS NOT NULL', (expected,)):
        if key not in cycles:
            result = dict(before=initial, after=state)
            require(digest not in (fingerprint(result), fingerprint(dict(result, operation=key))),
                    '负责人设置缺少完整切入记录，保留现场')
    return pending[0] if pending else None


def owner_step(client, before, journal):
    if journal and journal.saved:
        return journal.saved.get('owner_step')
    if before['owner'] and before['current'] == before['source']:
        if journal:
            return pending_owner(journal.db, before)
        # 续做预览也要绑定到原机的设置步骤。预览不创建任何表或记录。
        with ledger_snapshot(client.workspace) as db:
            return pending_owner(db, before)


def route_expected(before, rollback, receipt=None, setup=None):
    target = before['source' if rollback else 'target']
    fields = [before, target, rollback]
    if rollback and before['kind'] in ('daily', 'news'):
        require(receipt, '回退预览缺少原成功回执')
        fields.append(receipt)
    if setup:
        fields.append(setup)
    return fingerprint(fields)


def read_legacy(journal, before, actual):
    """旧回执没有切入编号，只允许按原请求读回已经确认的结果。"""
    result = dict(before=before, after=actual)
    row = journal.db.execute('SELECT result FROM jobs WHERE id=?', (journal.key,)).fetchone()
    require(row == (fingerprint(result),) and journal.saved['wanted'] == fingerprint(actual),
            '旧版路由结果无法核实，保留原记录')
    return result


class RouteHistory:
    """每个项目最多一轮未完成回退。历史请求只读回自身结果。"""

    def __init__(self, journal, before, request, rollback, setup):
        self.journal, self.db = journal, journal.db
        self.before, self.project = before, before['project']
        self.receipt = request['receipt'] if rollback else None
        self.setup, self.partial = setup, None
        self.evidence = fingerprint(request['review']['evidence'])
        if rollback:
            self.entry = self.receipt.get('operation')
            review = request['review']
            require(self.entry and review.get('expected', journal.expected) == journal.expected
                    and review.get('operation', self.entry) == self.entry,
                    '原账本切入标识或回退复核与预览不符')
            self.confirmed(self.entry, self.receipt, rollback=False)
            require(self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='route_cycles'").fetchone(),
                    '原账本缺少路由切入记录')

    def confirmed(self, operation, result, *, rollback):
        setup = result.get('owner_step')
        before = result['before']
        if setup:
            require(not rollback and before['owner'] is None, '切入回执的负责人归属不符')
            before = dict(before, owner=before['agent'])
            self.confirm_owner(setup, before)
        return self.check_result(operation, result, before, rollback, setup)

    def check_result(self, operation, result, before, rollback, setup=None):
        expected = route_expected(before, rollback, self.receipt, setup)
        require(self.journal.has_intents, '缺少原路由登记')
        rows = self.db.execute(
            'SELECT j.id, a.checkpoint FROM jobs j JOIN admin_intents a ON a.operation=j.id '
            'WHERE a.binding=j.id AND j.expected=? AND j.result=?',
            (expected, fingerprint(result))).fetchall()
        require(len(rows) == 1 and rows[0][0] == operation, '原账本无法唯一确认本轮路由回执')
        checkpoint = json.loads(rows[0][1])
        require(checkpoint.get('route_version') == 1 and checkpoint.get('owner_step') == setup
                and checkpoint['before'] == before
                and checkpoint['wanted'] == fingerprint(result['after']),
                '原路由登记与回执不符')
        return checkpoint

    def confirm_owner(self, step, state):
        require(state['current'] == state['source'] and state['owner'] == state['agent'] and state['owner'],
                '负责人设置后的现场不符，保留原记录')
        result = dict(before=dict(state, owner=None), after=state, operation=step)
        return self.check_result(step, result, result['before'], False)

    def resume(self, before):
        row = self.db.execute('SELECT partial FROM route_cycles WHERE project=? AND entry=?',
                              (self.project, self.entry)).fetchone()
        require(row and row[0], '原账本缺少本轮已确认的流程回退')
        self.partial = row[0]
        result = dict(before=self.receipt['after'], after=before)
        step = self.confirmed(self.partial, result, rollback=True)
        self.check_review(step.get('review'), self.partial, route_expected(result['before'], True, self.receipt))
        require(step.get('receipt') == fingerprint(self.receipt) and step.get('review')
                and step['review'] != self.evidence, '须保留原成功回执，重新预览并独立复核剩余的负责人变更')
        return fingerprint(['clear-route-owner', self.partial])

    def reserve(self):
        """首个远端写入前，在登记未决的同一写事务内核对当前切入并绑定复核。"""
        db = self.db
        db.execute('CREATE TABLE IF NOT EXISTS route_cycles '
                   '(start TEXT PRIMARY KEY, project TEXT NOT NULL, entry TEXT UNIQUE, '
                   'partial TEXT UNIQUE, closed TEXT UNIQUE)')
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS active_route ON route_cycles(project) WHERE closed IS NULL')
        active = db.execute('SELECT start, entry, partial FROM route_cycles WHERE project=? AND closed IS NULL',
                            (self.project,)).fetchall()
        if self.setup:
            require(active == [(self.setup, None, None)], '原账本无法核实本次新增的负责人')
            step = self.confirm_owner(self.setup, self.before)
            require(step.get('review') and step['review'] != self.evidence,
                    '须重新预览并独立复核剩余的流程切换')
            return
        if not self.receipt:
            require(not active, '本项目已有未回退的切入，禁止覆盖')
            return
        start = self.receipt.get('owner_step', self.entry)
        require(active == [(start, self.entry, self.partial)], '原账本无法证明本轮切入仍有效，禁止回退')
        self.confirmed(self.entry, self.receipt, rollback=False)
        db.execute('CREATE TABLE IF NOT EXISTS route_reviews '
                   '(project TEXT, evidence TEXT, entry TEXT, expected TEXT, operation TEXT UNIQUE, '
                   'PRIMARY KEY(project, evidence))')
        require(not db.execute('SELECT 1 FROM route_reviews WHERE project=? AND evidence=?',
                               (self.project, self.evidence)).fetchone(), '回退复核已使用，须独立复核本轮预览')
        db.execute('INSERT INTO route_reviews VALUES(?,?,?,?,?)',
                   (self.project, self.evidence, self.entry, self.journal.expected, self.journal.key))

    def check_review(self, evidence, operation, expected):
        row = self.db.execute('SELECT entry, expected, operation FROM route_reviews WHERE project=? AND evidence=?',
                              (self.project, evidence)).fetchone()
        require(row == (self.entry, expected, operation), '本轮回退复核记录发生变化，保留未决')

    def confirm(self, result):
        """与 jobs 的首次确认一同提交。部分回退只能走本轮剩余步骤。"""
        key, after = self.journal.key, result['after']
        if not self.receipt:
            if self.setup:
                self.confirm_owner(self.setup, self.before)
                require(after == dict(self.before, current=after['target']), '续做切入的回读不符')
                updated = self.db.execute('UPDATE route_cycles SET entry=? WHERE project=? AND start=? '
                                          'AND entry IS NULL AND closed IS NULL', (key, self.project, self.setup))
                require(updated.rowcount == 1, '负责人设置记录发生变化，保留未决')
            elif self.before['current'] != self.before['target']:
                entry = key if after['current'] == after['target'] else None
                if not entry:
                    require(self.before['owner'] is None and after == dict(self.before, owner=after['agent']),
                            '未核实本次新增的负责人')
                self.db.execute('INSERT INTO route_cycles(start, project, entry) VALUES(?,?,?)',
                                (key, self.project, entry))
            return
        self.check_review(self.evidence, key, self.journal.expected)
        if after == self.receipt['before']:
            change = 'UPDATE route_cycles SET closed=?'
        else:
            require(not self.partial and self.receipt['before']['owner'] is None
                    and after == dict(self.receipt['after'], current=after['source']), '回退结果偏离本轮回执')
            change = 'UPDATE route_cycles SET partial=?'
        updated = self.db.execute(change + ' WHERE project=? AND entry=? AND partial IS ? AND closed IS NULL',
                                  (key, self.project, self.entry, self.partial))
        require(updated.rowcount == 1, '本轮切入记录发生变化，保留未决')
