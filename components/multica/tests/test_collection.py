"""合成工单、真实子进程与终态通知。"""
from argparse import Namespace
from datetime import datetime, timezone
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import time
import unittest
from unittest.mock import patch
from uuid import uuid4

SOURCE = Path(__file__).resolve().parents[1] / 'runtime/lib/collect.py'
SPEC = importlib.util.spec_from_file_location('collect', SOURCE)
c = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(c)


class TestCollection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ('queue', 'jobs'):
            (self.root / name).mkdir()
        self.job = j = {key: str(uuid4()) for key in
                        ('issue', 'run', 'rule', 'agent', 'workspace', 'project', 'owner', 'parent')}
        j.update(stage='in_review', deadline=int(time()) + 60)
        self.config = dict(workspace=j['workspace'], owner=j['owner'], cli=['observer'])
        c.save(self.root / 'binding.json', self.config)
        self.folder = self.root / 'jobs' / j['run']
        self.folder.mkdir()
        c.save(self.folder / 'job.json', j)
        self.card = dict(id=j['issue'], project_id=j['project'], workspace_id=j['workspace'],
                         assignee_type='agent', assignee_id=j['agent'], status=j['stage'], status_category='in_review')
        self.run = dict(id=j['run'], agent_id=j['agent'], status='completed')
        self.rule = dict(id=j['rule'], workspace_id=j['workspace'], source_task_id=j['run'],
                         issue_id=j['issue'], agent_id=j['agent'], source_agent_id=j['agent'],
                         created_by=j['owner'], created_by_agent=True, kind='at', mode='once', enabled=True,
                         fire_count=0, revision=1, parent_comment_id=j['parent'], instruction=c.instruction(j['run']),
                         next_fire_at=datetime.fromtimestamp(j['deadline'] + c.GRACE, timezone.utc).isoformat())
        self.sent = 0
        self.active = []
        self.rules = [self.rule]
        for obj in (patch.object(c, 'ROOT', self.root), patch.object(c, 'launch'),
                    patch.object(c, 'call', self.call), patch.dict(os.environ, {}, clear=True)):
            obj.start()
            self.addCleanup(obj.stop)

    def call(self, cli, *args):
        self.assertEqual(cli, self.config['cli'])
        if args[0] == 'get':
            return self.card
        if args[0] == 'runs':
            return self.active if '--active' in args else [self.run]
        if args[1] == 'list':
            return self.rules
        self.assertEqual(args[2:4], (self.job['issue'], self.job['rule']))
        if args[1] == 'trigger':
            self.sent += 1
            self.rule.update(enabled=False, fire_count=1, last_task_id=str(uuid4()))
            raise subprocess.TimeoutExpired('已发送但回执丢失', 1)
        self.assertEqual(args[1], 'get')
        return self.rule

    def execute(self, code):
        with patch.dict(os.environ, {'MULTICA_TOKEN': 'sentinel', 'OTHER': 'not-for-child'}):
            c.worker(self.job['run'], str(self.root), [sys.executable, '-c', code])
        result = c.read(self.folder / 'result.json')
        self.assertFalse((self.folder / 'delivery.json').exists())
        c.relay()
        return result['state']

    def test_finish_and_replay(self):
        self.assertEqual(self.execute('import os; assert "MULTICA_TOKEN" not in os.environ and "OTHER" not in os.environ'),
                         '正常退出')
        self.assertEqual(c.read(self.folder / 'delivery.json')['state'], '已接回')
        (self.root / 'queue' / self.job['run']).touch()
        c.relay()
        self.assertEqual(self.sent, 1)

    def test_nonzero(self):
        self.assertEqual(self.execute('raise SystemExit(7)'), '异常退出')
        self.assertEqual(self.sent, 1)

    def test_timeout(self):
        data = c.read(self.folder / 'job.json')
        data['deadline'] = round(time() + .5, 3)
        (self.folder / 'job.json').write_text(c.json.dumps(data))
        self.rule['next_fire_at'] = datetime.fromtimestamp(data['deadline'] + c.GRACE, timezone.utc).isoformat()
        self.assertEqual(self.execute('import time; time.sleep(45)'), '超时')
        self.assertEqual(self.sent, 1)

    def test_reject_changed_rule(self):
        for k, v in [('enabled', False), ('agent_id', str(uuid4())), ('revision', 2), ('fire_count', 1),
                     ('source_task_id', str(uuid4())), ('parent_comment_id', None), ('mode', 'continuous'),
                     ('instruction', '其他任务'), ('workspace_id', str(uuid4())), ('created_by', str(uuid4()))]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                c.check_rule([dict(self.rule, **{k:v})], self.job)
        with self.assertRaises(ValueError):
            c.check_rule([self.rule, self.rule], self.job)
        self.assertEqual(self.sent, 0)

    def test_changed_owner(self):
        self.card['assignee_id'] = str(uuid4())
        self.execute('pass')
        self.assertEqual(self.sent, 0)

    def test_competing_run(self):
        self.active = [dict(id=str(uuid4()))]
        self.execute('pass')
        self.assertEqual(self.sent, 0)

    def test_failure_before_handoff(self):
        self.active = [dict(self.run, status='running')]
        waits = []

        def handoff(delay):
            waits.append(delay)
            self.assertEqual(self.sent, 0)
            self.assertTrue((self.root / 'queue' / self.job['run']).exists())
            self.assertFalse((self.folder / 'delivery.json').exists())
            if sum(waits) >= 30:
                self.active = []

        with patch.object(c, 'sleep', side_effect=handoff):
            self.assertEqual(self.execute('raise SystemExit(7)'), '异常退出')
        self.assertEqual(waits, [10, 20])
        self.assertEqual(self.sent, 1)

    def test_unknown_delivery(self):
        (self.folder / 'sending').touch()
        self.execute('pass')
        self.assertEqual(self.sent, 0)

    def test_never_launch_if_rule_exists(self):
        j = self.job
        args = Namespace(timeout=60, command=[sys.executable], workdir=str(self.root), issue=j['issue'])
        (self.folder / 'job.json').unlink()
        self.active = [dict(self.run, status='running')]
        with patch.object(c.sys, 'platform', 'darwin'), patch.dict(os.environ, dict(
                MULTICA_WORKSPACE_ID=j['workspace'], MULTICA_AGENT_ID=j['agent'],
                MULTICA_TASK_ID=j['run'], MULTICA_CLI_PATH='observer')), self.assertRaisesRegex(ValueError, '已有'):
            c.start(args)
        self.assertEqual(self.sent, 0)
