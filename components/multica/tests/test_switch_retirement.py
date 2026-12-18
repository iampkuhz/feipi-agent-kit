"""合成旧发布归档和本机账本。禁止读取个人配置和真实项目。"""
from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_maintenance as fixtures
from test_maintenance import Cloud, uid
from lib import maintenance_delivery as delivery
from lib import switch_evidence as source
from lib import switch_retirement as recovery
from lib.cli import CommandError, Multica
from lib.maintenance import _run
from lib.maintenance_recovery import fingerprint


def save(path, data):
    path.write_text(json.dumps(data))
    path.chmod(0o600)


class History:
    def __init__(self, archive):
        cloud = Cloud()
        self.workspace = w = cloud.workspace
        self.runtime = dict(cloud('runtime', 'list')[0], runtime_mode='local')
        self.daemon = dict(daemon_id=cloud.daemon, status='running')
        actor, project, member, card, run, owner = [uid() for _ in range(6)]
        self.operator = dict(cloud.role, id=actor, max_concurrent_tasks=3,
                             description=f'[workbench agent key: multica-operator-{project} version: 2]')
        projects = [uid() for _ in range(6)]
        pid = projects[0]
        self.card = dict(id=card, creator_type='member', creator_id=member, workspace_id=w,
                         assignee_type='agent', assignee_id=actor, description=pid,
                         project_id=project, revision=5, status='done')
        self.runs = [dict(id=run, issue_id=card, workspace_id=w, status='completed', agent_id=actor,
                          runtime_id=self.runtime['id'], started_at='2026-01-01T01:00:00Z',
                          completed_at='2026-01-01T01:02:00Z')]
        self.wakes = []
        self.flow = dict(id=uid(), description='[workbench workflow key: kit-general]',
                         project_ids=[pid], workspace_id=w)
        self.flows = [self.flow]
        self.request = dict(archive=str(archive), publication=uid(), attachment=uid(),
                            replacement=uid(), closure=uid(), operator=actor, main='merge', candidate='head')
        self.posts = {}
        for i, name in enumerate(('publication', 'replacement', 'closure'), 1):
            ref = self.request[name]
            self.posts[ref] = dict(id=ref, issue_id=card, revision=1, author_id=member,
                                   author_type='member', content=name, created_at=f'2026-01-01T0{i}:01:00Z')
        post = self.posts[self.request['publication']]
        post.update(author_id=actor, author_type='agent', source_task_id=run, attachments=[
            dict(id=self.request['attachment'], comment_id=post['id'], issue_id=card,
                 workspace_id=w, uploader_type='agent', uploader_id=actor, filename='report.md')])
        grant = dict(issue=card, revision=2, project=project, description=fingerprint(pid), run=run)
        v1 = uid()
        state = dict(workspace=w, project=pid, owner=owner, owners=dict.fromkeys(projects, owner),
                     spec=source.SPEC, switched=[], source=v1, v1=v1, v2=None, pin=None)
        after = dict(state, v2=uid(), pin=fingerprint([w, pid, projects, source.HEAD, source.LEGACY, source.SPEC]))
        for action, before in (('publish', state), ('switch', after)):
            preview = fingerprint([action, before])
            plan = dict(action=action, before=before, expected=preview)
            ci = dict(passed=True, evidence='合成检查', head=source.HEAD)
            review = dict(ci, reviewer=uid(), expected=preview, issue=card, description=grant['description'],
                          main=source.LEGACY, projects=projects)
            request = dict(action=action, project=pid, plan=plan, expected=preview, review=review, ci=ci,
                           grant=grant, workspace=w, operator=actor, projects=projects, pilot=pid,
                           main=source.LEGACY, candidate=source.HEAD)
            save(archive / f'{action}-request.json', request)
            if action == 'publish':
                operation = fingerprint([w, source.KEY, 'publish', None])
                result = dict(status='verified', operation=operation, receipt=dict(plan, after=after))
                published = preview
            else:
                result = dict(status='await_platform_link', action=action, project=pid, expected=preview)
            save(archive / f'{action}-result.json', result)
        self.report = f'{source.LEGACY} {source.HEAD} {published}\n{preview} `await_platform_link`'
        (archive / 'report.md').write_text(self.report)
        (archive / 'report.md').chmod(0o600)

    def __call__(self, *args):
        if args[:2] == ('attachment', 'download'):
            (Path(args[-1]) / 'report.md').write_text(self.report)
            return
        if args[:3] == ('issue', 'comment', 'list'):
            return [self.posts[args[5]]]
        card = self.card['id']
        return {('issue', 'get', card): self.card, ('issue', 'runs', card): self.runs,
                ('issue', 'runs', card, '--active'): [], ('issue', 'wakeup', 'list', card): self.wakes,
                ('workflow', 'list'): self.flows, ('agent', 'list'): [self.operator],
                ('project', 'workflow', 'get', self.card['description']):
                    dict(workflow=self.flow, project_id=self.card['description'], uses_default=False),
                ('runtime', 'list'): [self.runtime], ('daemon', 'status'): self.daemon}[args]


class Retirement(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.archive = self.root / 'archive'
        self.archive.mkdir(mode=0o700)
        self.c = History(self.archive)
        self.request = self.root / 'request.json'
        save(self.request, self.c.request)
        self.proof = self.read()
        self.file = self.root / f'maintenance-{self.c.workspace}.sqlite3'
        self.file.touch(mode=0o600)
        self.db = self.enterContext(closing(sqlite3.connect(self.file)))
        self.db.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, expected TEXT, result TEXT)')
        self.db.executemany('INSERT INTO jobs VALUES(?,?,?)', [
            self.proof['publication'], (self.proof['operation'], self.proof['expected'], None)])
        self.db.commit()
        self.binding = dict(operator=self.c.operator['id'], ledger=recovery.identity(self.file))
        self.review = None
        self.token = self.change('plan')['expected']
        self.review = dict(expected=self.token, reviewer=uid(), evidence='独立复核', passed=True,
                           side_effects_checked=True, rollback_evidence='原复核也覆盖恢复等待')

    def read(self):
        return source.evidence(self.c, self.c.operator, self.c.request, self.archive)

    def change(self, mode, rollback_review=None):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            return recovery.transition(self.db, self.proof, self.binding, mode,
                                       None if mode == 'plan' else self.token,
                                       self.review, rollback_review)

    def test_download_uses_real_command_contract(self):
        class Reader:
            workspace = self.c.workspace
            command = ['synthetic-cli', '--workspace-id', workspace]
            __call__ = Multica.__call__

        client = Reader()
        post = self.c.posts[self.c.request['publication']]
        attachment = self.c.request['attachment']
        def download(command, **kwargs):
            self.assertEqual(command[:-1], [*client.command, 'attachment', 'download', attachment, '--output-dir'])
            if scenario != 'missing':
                (Path(command[-1]) / 'report.md').write_text('changed' if scenario == 'different' else self.c.report)
            return SimpleNamespace(returncode=int(scenario == 'failure'), stdout='非 JSON')

        for scenario in ('ok', 'failure', 'missing', 'different'):
            with self.subTest(scenario=scenario), patch('subprocess.run', side_effect=download):
                args = (client, self.archive, self.proof, post, attachment)
                if scenario == 'ok':
                    self.assertEqual(source.original_report(*args)[1], self.proof['report'])
                else:
                    with self.assertRaises(CommandError):
                        source.original_report(*args)
        with patch('subprocess.run', return_value=SimpleNamespace(returncode=0, stdout='[]')) as run:
            self.assertEqual(client('workflow', 'list'), [])
            self.assertEqual(run.call_args.args[0], [*client.command, 'workflow', 'list', '--output', 'json'])

    def assert_stopped(self):
        before = self.file.read_bytes()
        for mode in ('plan', 'apply', 'verify', 'rollback'):
            with self.subTest(mode=mode), self.assertRaises(CommandError):
                self.change(mode)
        self.assertEqual(self.file.read_bytes(), before)

    def test_incompatible_ledger_before_first_preview(self):
        for sql in ('ALTER TABLE jobs ADD COLUMN sent_at TEXT',
                    'CREATE UNIQUE INDEX only_one_preview ON jobs(expected)',
                    'CREATE TABLE unsent (attempt TEXT PRIMARY KEY)',
                    'CREATE VIEW unknown AS SELECT * FROM jobs'):
            with self.subTest(sql=sql), closing(sqlite3.connect(':memory:')) as db:
                self.db.backup(db)
                db.execute(sql)
                if 'sent_at' in sql:
                    db.execute("UPDATE jobs SET sent_at='sent' WHERE result IS NULL")
                db.commit()
                with self.assertRaisesRegex(CommandError, '结构'):
                    recovery.transition(db, self.proof, self.binding, 'plan', None, None)
        self.db.execute('ALTER TABLE jobs ADD COLUMN sent_at TEXT')
        self.db.execute("UPDATE jobs SET sent_at='sent' WHERE result IS NULL")
        self.db.commit()
        self.assert_stopped()

    def test_schema_constraints_and_supported_empty_unsent(self):
        self.db.execute('CREATE TABLE IF NOT EXISTS unsent (operation TEXT, attempt TEXT PRIMARY KEY, '
                        'expected TEXT, action TEXT, reason TEXT, recorded_at TEXT DEFAULT CURRENT_TIMESTAMP)')
        self.token = self.change('plan')['expected']
        self.review.update(expected=self.token)
        self.assertEqual(self.change('apply')['status'], 'retired_unsent')
        self.db.execute('ALTER TABLE switch_retirements ADD COLUMN extra TEXT')
        self.assert_stopped()
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, expected TEXT, result TEXT CHECK(result IS NULL))')
            with self.assertRaisesRegex(CommandError, '结构'):
                recovery.checked_schema(db)

    def test_missing_or_replaced_original_review(self):
        self.change('apply')
        original = self.review
        other = dict(original, reviewer=uid())
        for review in (None, other):
            with patch.object(self, 'review', review):
                self.assert_stopped()
        for digest in (None, '', fingerprint(other)):
            self.db.execute('UPDATE switch_retirements SET review=?', (digest,))
            self.db.commit()
            self.assert_stopped()
        with patch.object(self, 'review', other):
            self.assert_stopped()

    def test_review_action_matches_use(self):
        before = self.file.read_bytes()
        for action in ('rollback', 'switch', 'apply ', '', None, False, ['apply']):
            with self.subTest(action=action), patch.dict(self.review, action=action):
                with self.assertRaises(CommandError):
                    self.change('apply')
                self.assertEqual(self.file.read_bytes(), before)
        self.review['action'] = 'apply'
        self.assertEqual(self.change('apply')['status'], 'retired_unsent')
        self.assertEqual(self.change('verify'), self.change('apply'))
        self.assertEqual(self.change('rollback')['status'], 'restored_pending')
        self.assertEqual(self.change('verify'), self.change('rollback'))

    def test_independent_uuid_for_both_actions(self):
        actor = self.binding['operator']
        invalid = (actor, actor.upper(), actor + ' ', ' ' + actor, actor.replace('-', ''),
                   '{' + actor + '}', 'urn:uuid:' + actor, '00000000-0000-0000-0000-000000000000',
                   'ffffffff-ffff-ffff-ffff-ffffffffffff', uid() + ' ', '复核人', None, 1, [])
        del self.review['rollback_evidence']
        before = self.file.read_bytes()
        for reviewer in invalid:
            with self.subTest(mode='apply', reviewer=reviewer), patch.dict(self.review, reviewer=reviewer):
                with self.assertRaises(CommandError):
                    self.change('apply')
                self.assertEqual(self.file.read_bytes(), before)
        self.change('apply')
        before = self.file.read_bytes()
        for reviewer in invalid:
            with self.subTest(mode='rollback', reviewer=reviewer):
                with self.assertRaises(CommandError):
                    self.change('rollback', dict(self.review, action='rollback', reviewer=reviewer))
                self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(self.change('verify')['status'], 'retired_unsent')

    def test_operator_uuid_must_also_be_canonical(self):
        for actor in (self.binding['operator'] + ' ', '运维', None):
            with self.subTest(actor=actor), patch.dict(self.binding, operator=actor):
                token = self.change('plan')['expected']
                before = self.file.read_bytes()
                with patch.object(self, 'token', token), patch.dict(self.review, expected=token):
                    with self.assertRaises(CommandError):
                        self.change('apply')
                self.assertEqual(self.file.read_bytes(), before)

    def test_audit_digest_alone_cannot_validate_bad_review(self):
        self.change('apply')
        # 模拟旧版可能已经保存的错误复核，连同标记和摘要一起重建。
        for bad in (dict(self.review, action='rollback'),
                    dict(self.review, reviewer=self.binding['operator'] + ' ')):
            digest = fingerprint(bad)
            with self.db:
                self.db.execute('UPDATE switch_retirements SET review=?', (digest,))
                self.db.execute('UPDATE jobs SET result=? WHERE id=?',
                                (f'{recovery.RETIRED}:{self.token}:{digest}', self.proof['operation']))
            with patch.object(self, 'review', bad):
                self.assert_stopped()

    def test_rollback_review_is_separate(self):
        del self.review['rollback_evidence']
        self.change('apply')
        rollback = dict(self.review, action='rollback', reviewer=uid(), evidence='复核原件后允许回退')
        for invalid in (None, {}, self.review, dict(rollback, passed=False), dict(rollback, expected='other')):
            with self.assertRaises(CommandError):
                self.change('rollback', invalid)
        self.assertEqual(self.change('rollback', rollback)['status'], 'restored_pending')
        self.assertEqual(self.change('verify', rollback)['status'], 'restored_pending')
        self.assertEqual(self.db.execute('SELECT review FROM switch_retirements ORDER BY rowid').fetchall(),
                         [(fingerprint(self.review),), (fingerprint(rollback),)])
        with self.assertRaises(CommandError):
            self.change('verify', self.review)
        bad = dict(rollback, reviewer=self.binding['operator'] + ' ')
        self.db.execute('UPDATE switch_retirements SET review=? WHERE state=?',
                        (fingerprint(bad), recovery.RESTORED))
        self.db.commit()
        before = self.file.read_bytes()
        for mode in ('plan', 'verify', 'rollback'):
            with self.assertRaises(CommandError):
                self.change(mode, bad)
        self.assertEqual(self.file.read_bytes(), before)
        self.db.execute('UPDATE switch_retirements SET review=NULL WHERE state=?', (recovery.RESTORED,))
        self.db.commit()
        with self.assertRaises(CommandError):
            self.change('rollback', rollback)

    def test_originals_and_scope(self):
        for name, path, value in [
            ('switch-request', 'main', 'f'*40), ('switch-request', 'plan.before.spec', 'unknown'),
            ('switch-request', 'action', 'rollback'), ('switch-request', 'grant.run', uid()),
            ('switch-request', 'grant.revision', 3), ('switch-request', 'review.passed', False),
            ('switch-request', 'review.action', 'rollback'),
            ('switch-request', 'review.reviewer', self.binding['operator'] + ' '),
            ('publish-request', 'review.reviewer', self.binding['operator'].upper()),
            ('publish-request', 'review.reviewer', self.proof['state']['owner'].replace('-', '')),
            ('switch-request', 'expected', 'bad'), ('publish-request', 'operator', uid()),
            ('publish-result', 'receipt.after.owner', uid()), ('switch-result', 'status', 'verified'),
            ('switch-result', 'project', uid())]:
            with self.subTest(path=path):
                file = self.archive / (name + '.json')
                original = json.loads(file.read_bytes())
                data = deepcopy(original)
                keys = path.split('.')
                obj = data
                for key in keys[:-1]:
                    obj = obj[key]
                obj[keys[-1]] = value
                save(file, data)
                with self.assertRaises(CommandError):
                    self.read()
                save(file, original)
        (self.archive / 'publish-result.json').unlink()
        with self.assertRaises(CommandError):
            self.read()

    def test_source_and_supersession(self):
        c = self.c
        for row, key, value in [(c.card, 'status', 'in_progress'), (c.runs[0], 'runtime_id', uid()),
                                (c.runs[0], 'status', 'running'), (c.flow, 'description', 'General'),
                                (c.posts[c.request['replacement']], 'author_id', uid()),
                                (c.posts[c.request['publication']], 'source_task_id', uid())]:
            with self.subTest(key=key), patch.dict(row, {key: value}), self.assertRaises(CommandError):
                self.read()
        c.wakes.append(dict(enabled=True))
        with self.assertRaises(CommandError):
            self.read()
        c.wakes.clear()
        c.flows.append(dict(c.flow, id=self.proof['state']['v2']))
        with self.assertRaises(CommandError):
            self.read()
        c.flows.pop()
        for end in ('2026-01-01T01:01:30Z', '2026-02-01T01:00:00Z'):
            c.runs.append(dict(c.runs[0], id=uid(), completed_at=end))
            with self.assertRaises(CommandError):
                self.read()
            c.runs.pop()
        c.report += '改写'
        with self.assertRaises(CommandError):
            self.read()

    def test_rollback_and_retry(self):
        before = self.db.execute('SELECT * FROM jobs ORDER BY id').fetchall()
        done = self.change('apply')
        self.assertEqual(done['status'], 'retired_unsent')
        count = self.db.total_changes
        self.assertEqual(self.change('apply'), done)
        self.assertEqual(self.change('verify'), done)
        self.assertEqual(self.db.total_changes, count)
        self.assertEqual(self.db.execute('SELECT original FROM switch_retirements').fetchone(),
                         (json.dumps([done['operation'], done['preview'], None]),))
        self.assertEqual(self.change('rollback')['status'], 'restored_pending')
        self.change('rollback')
        self.assertEqual(self.db.execute('SELECT * FROM jobs ORDER BY id').fetchall(), before)
        self.assertEqual(self.db.execute('SELECT count(*) FROM switch_retirements').fetchone(), (2,))
        with self.assertRaises(CommandError):
            self.change('apply')

    def test_failure_before_commit(self):
        def fail(sql):
            return sqlite3.SQLITE_DENY if sql == sqlite3.SQLITE_UPDATE else sqlite3.SQLITE_OK
        self.db.set_authorizer(lambda action, *args: fail(action))
        with self.assertRaises(sqlite3.Error):
            self.change('apply')
        self.db.set_authorizer(None)
        self.assertEqual(self.change('plan')['status'], 'pending')
        self.assertEqual(self.change('apply')['status'], 'retired_unsent')

    def test_process_exit_before_commit_and_lost_response(self):
        # 子进程只打开本用例合成库。在相同位置退出，分别模拟未提交与已提交丢回执。
        program = """
import json, os, sqlite3, sys
sys.path.insert(0, sys.argv[1])
from lib.switch_retirement import transition
db = sqlite3.connect(sys.argv[2])
db.execute('BEGIN IMMEDIATE')
transition(db, *json.load(sys.stdin))
if sys.argv[3] == 'commit':
    db.commit()
os._exit(17)
"""
        data = json.dumps([self.proof, self.binding, 'apply', self.token, self.review])
        runtime = Path(recovery.__file__).parents[1]
        for mode, status in [('abort', 'pending'), ('commit', 'retired_unsent')]:
            child = subprocess.run([sys.executable, '-I', '-B', '-c', program, runtime, self.file, mode],
                                   text=True, input=data, timeout=15)
            self.assertEqual(child.returncode, 17)
            self.assertEqual(self.change('plan')['status'], status)
        before = self.file.read_bytes()
        self.change('apply')
        self.assertEqual(before, self.file.read_bytes())

    def test_drift_or_competitor(self):
        for review in (None, dict(self.review, reviewer=self.binding['operator']),
                       dict(self.review, side_effects_checked=False)):
            with patch.object(self, 'review', review), self.assertRaises(CommandError):
                self.change('apply')
        for obj, key in ((self.binding, 'ledger'), (self.proof, 'history')):
            with patch.dict(obj, {key: 'changed'}), self.assertRaises(CommandError):
                self.change('apply')
        self.db.execute("UPDATE jobs SET result='unknown' WHERE result IS NULL")
        self.db.commit()
        with self.assertRaises(CommandError):
            self.change('apply')

    def test_same_operation_cannot_be_signed_as_verified(self):
        result = self.change('apply')
        digest = fingerprint(dict(action='switch', after=self.c.flow))
        # 旧入口的同键重试只允许 NULL 或完全相同的真实回执摘要。
        updated = self.db.execute('UPDATE jobs SET result=? WHERE id=? AND (result IS NULL OR result=?)',
                                  (digest, result['operation'], digest))
        self.assertEqual(updated.rowcount, 0)
        self.db.commit()
        self.assertEqual(self.change('verify'), result)

    def test_extra_intent_never_released(self):
        self.db.execute('INSERT INTO jobs VALUES(?,?,NULL)', (uid(), self.proof['expected']))
        self.db.commit()
        with self.assertRaises(CommandError):
            self.change('apply')
        self.assertEqual(self.db.execute('SELECT count(*) FROM jobs WHERE result IS NULL').fetchone(), (2,))

    def test_task_denied_before_admin_client(self):
        with patch.dict(os.environ, MULTICA_AGENT_ID=uid()), patch('lib.maintenance.Multica') as client:
            with self.assertRaisesRegex(CommandError, '管理终端'):
                _run(SimpleNamespace(operation='retire-switch', mode='apply', request=self.request))
            client.assert_not_called()

    def test_publication_interlock(self):
        self.db.close()
        self.enterContext(patch('lib.switch_retirement.in_task_context', return_value=False))
        self.enterContext(patch('lib.switch_retirement.verify_checkout'))
        self.enterContext(patch.dict(os.environ, FEIPI_DATA_DIR=str(self.root)))
        def recover(mode='plan', token=None):
            return recovery.recover(self.c, self.request, mode, token)
        if not hasattr(delivery, 'publication'):
            with self.assertRaisesRegex(CommandError, '互斥'):
                recover()
            return
        self.enterContext(patch.object(delivery, 'operator_data', return_value=self.root))
        with self.assertRaisesRegex(CommandError, '未确认'), delivery.admin_publication(self.c):
            self.fail('历史意图必须拦截发布')
        before = self.file.read_bytes()
        token = recover()['expected']
        self.assertEqual(self.file.read_bytes(), before)
        save(self.request, dict(self.c.request, review=dict(self.review, expected=token)))
        with patch.dict(self.c.flow, updated_at='changed'), self.assertRaisesRegex(CommandError, '预览'):
            recover('apply', token)
        with delivery.publication(self.c.workspace, self.file), self.assertRaises(CommandError):
            recover('apply', token)
        with patch.dict(self.c.daemon, daemon_id=uid()), self.assertRaises(CommandError):
            recover('apply', token)
        data = json.loads(self.request.read_bytes())
        save(self.request, dict(data, recheck=dict(reviewer=self.binding['operator'] + ' ')))
        with self.assertRaises(CommandError):
            recover('apply', token)
        self.assertEqual(self.file.read_bytes(), before)
        save(self.request, data)
        self.assertEqual(recover('apply', token)['status'], 'retired_unsent')
        after = self.file.read_bytes()
        recover('apply', token)
        self.assertEqual(recover('verify', token)['admin_check'], 'passed')
        self.assertEqual(self.file.read_bytes(), after)
        with delivery.admin_publication(self.c), self.assertRaises(CommandError):
            recover('rollback', token)
        self.assertEqual(recover('rollback', token)['status'], 'restored_pending')
        with self.assertRaises(CommandError), delivery.admin_publication(self.c):
            self.fail('回退后仍应拦截')

    def test_competing_delivery(self):
        if not hasattr(delivery, 'publication'):
            with self.assertRaisesRegex(CommandError, '互斥'), patch('lib.switch_retirement.in_task_context',
                                                                  return_value=False):
                recovery.recover(self.c, self.request, 'plan', None)
            return
        self.db.close()
        self.enterContext(patch('lib.switch_retirement.in_task_context', return_value=False))
        self.enterContext(patch('lib.switch_retirement.verify_checkout'))
        self.enterContext(patch.dict(os.environ, FEIPI_DATA_DIR=str(self.root)))
        self.enterContext(patch.object(delivery, 'operator_data', return_value=self.root))
        self.enterContext(patch.object(delivery, 'verify_checkout'))
        self.enterContext(patch.object(delivery, 'check_operator'))
        helper = fixtures.Release()
        cloud = helper.cloud = Cloud()
        cloud.workspace = self.c.workspace
        for row in cloud.projects + cloud.flows + cloud.resources + [cloud.role]:
            row['workspace_id'] = self.c.workspace
        plan = fixtures.preview(cloud, cloud.pid)
        request = helper.approval(plan)
        request['review'].update(expected=plan['expected'], issue='card', description='scope',
                                 projects=request['projects'], main='merge')
        request.update(plan=plan, grant=dict(issue='card', description='scope'))
        with self.assertRaisesRegex(CommandError, '未确认'):
            delivery.deliver(cloud, request, self.file)
        token = recovery.recover(self.c, self.request, 'plan', None)['expected']
        save(self.request, dict(self.c.request, review=dict(self.review, expected=token)))
        def compete(*args):
            with self.assertRaisesRegex(CommandError, '未确认'):
                delivery.deliver(cloud, request, self.file)
            return source.evidence(*args)
        with patch.object(recovery, 'evidence', side_effect=compete):
            recovery.recover(self.c, self.request, 'apply', token)
        def interrupted(*args):
            with self.assertRaisesRegex(CommandError, '未确认'):
                recovery.recover(self.c, self.request, 'rollback', token)
            raise SystemExit()
        with self.assertRaises(SystemExit):
            delivery.deliver(cloud, request, self.file, writer=interrupted)
        self.assertEqual(cloud.writes, [])
        with closing(sqlite3.connect(self.file)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM jobs WHERE result IS NULL').fetchone(), (1,))
        with self.assertRaises(CommandError):
            recovery.recover(self.c, self.request, 'rollback', token)
        with self.assertRaises(CommandError), delivery.admin_publication(self.c):
            self.fail('真正未知意图必须继续拦截')
