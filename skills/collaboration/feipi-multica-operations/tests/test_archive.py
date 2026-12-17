"""沿 wait.py 命令行重放一次性唤醒。隔离平台与 GitHub 网络边界。"""
from contextlib import redirect_stdout
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_wait
import wait

HEAD = 'a' * 40
SOURCE = f'actions:demo/repo/7/15/{HEAD}/package'


class Archive(unittest.TestCase):
    call = test_wait.Wait.call
    inject = test_wait.Wait.inject

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.archive = root / 'package.zip'
        self.archive.write_bytes(b'synthetic')
        self.enterContext(patch.dict(os.environ, dict(MULTICA_AGENT_ID='owner', MULTICA_WORKSPACE_ID='ws',
                          MULTICA_TOKEN='mat_synthetic', MULTICA_TASK_ID='first', MULTICA_CLI_PATH='synthetic',
                          MULTICA_SERVER_URL='https://example.invalid'), clear=True))
        self.enterContext(patch.object(wait, 'client', side_effect=self.call))
        self.clock = self.enterContext(patch.object(wait, 'datetime', wraps=datetime))
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.clock.now.return_value = self.now
        self.run, self.stage, self.owner, self.general = 'first', 'in_progress', 'owner', False
        self.title, self.description, self.revision, self.blockers = '封存', '合成输入', 1, 0
        self.value, self.trigger, self.faults, self.active, self.rules, self.writes = {}, {}, {}, [], [], []
        self.events = [dict(id='start', action='created')]
        self.fired, self.triggers = self.stamp(10), ['time.due']
        repo = dict(full_name='demo/repo')
        self.action = dict(id=15, workflow_id=7, run_attempt=3, head_sha=HEAD, head_branch='candidate',
                           repository=repo, head_repository=repo, status='completed', conclusion='success',
                           run_started_at=self.stamp(3))
        self.artifact = dict(id=12, name='package', expired=False, created_at=self.stamp(5),
                             expires_at=self.stamp(100), workflow_run=dict(id=15, head_sha=HEAD),
                             size_in_bytes=9, digest='sha256:' + sha256(b'synthetic').hexdigest())
        self.job = dict(run_attempt=3, run_id=15, head_sha=HEAD, started_at=self.stamp(4),
                        completed_at=self.stamp(6), conclusion='success')
        self.ref = dict(sha=HEAD)
        self.github = self.enterContext(patch.object(wait.archive, 'run_json', side_effect=self.gh))

    def gh(self, command):
        self.assertEqual(command[:4], ['gh', 'api', '--hostname', 'github.com'])
        return {'actions/runs/15': self.action, 'actions/artifacts/12': self.artifact,
                'actions/runs/15/attempts/3/jobs?per_page=100': dict(jobs=[self.job]),
                'git/ref/heads/candidate': dict(object=self.ref)}[command[-1].removeprefix('repos/demo/repo/')]

    def stamp(self, seconds):
        return (self.now + timedelta(seconds=seconds)).isoformat()

    def invoke(self, *args):
        with patch.object(sys, 'argv', ['wait.py', *args]), redirect_stdout(StringIO()) as out:
            wait.main()
        return json.loads(out.getvalue())

    def register(self):
        result = self.invoke('block', 'issue', '--at', self.fired, '--until', self.stamp(40),
                             '--source', SOURCE, '--reason', '等待项目封存')
        self.assertEqual(result, dict(status='blocked', resume='in_progress', via='at'))
        self.assertEqual(len(self.rules), 1)
        self.assertEqual(self.rules[0]['agent_id'], 'owner')
        self.rules[0].update(enabled=False, fire_count=1, next_fire_at=None)
        self.clock.now.return_value = self.now + timedelta(seconds=11)
        self.run = os.environ['MULTICA_TASK_ID'] = 'second'

    def resume(self):
        return self.invoke('resume', 'issue', '--evidence', SOURCE, '--verified', '--attempt', '3',
                           '--artifact-id', '12', '--archive', str(self.archive))

    def test_attempts_and_replay(self):
        self.register()
        for attempt in (1, 2):
            self.action.update(run_attempt=attempt, conclusion='failure')
            with self.assertRaises(wait.CommandError):
                self.resume()
            self.assertEqual(self.writes, ['register', 'blocked'])
        self.action.update(run_attempt=3, conclusion='success')
        result = self.resume()
        self.assertEqual((result['status'], result['read_only']), ('in_progress', False))
        self.assertEqual((result['archive']['attempt'], result['archive']['artifact']), (3, 12))
        self.assertTrue(self.resume()['read_only'])
        self.assertEqual(self.writes, ['register', 'blocked', 'consume', 'dispatch', 'seal', 'in_progress'])
        self.assertEqual(len(self.rules), 1)

    def test_conflicting_proofs(self):
        self.register()
        for row, changes in [
            (self.action, dict(head_sha='old')), (self.action, dict(workflow_id=9)),
            (self.action, dict(head_repository=dict(full_name='other/repo'))),
            (self.action, dict(run_attempt=4)), (self.ref, dict(sha='new')),
            (self.artifact, dict(workflow_run=dict(id=99, head_sha=HEAD))),
            (self.artifact, dict(expired=True)), (self.artifact, dict(created_at=self.stamp(2))),
            (self.artifact, dict(digest='sha256:wrong')), (self.job, dict(run_attempt=2)),
            (self.rules[0], dict(source_agent_id='other')), (self.rules[0], dict(revision=2)),
            (self.rules[0], dict(last_error='未接通')), (self.trigger, dict(wakeup_id='other'))]:
            with self.subTest(changes=changes), patch.dict(row, changes), self.assertRaises(wait.CommandError):
                self.resume()
        self.assertEqual(self.writes, ['register', 'blocked'])
        self.assertEqual(self.stage, 'blocked')

    def test_changed_head_before_send(self):
        self.register()
        def change(command):
            result = self.gh(command)
            if self.writes[-1] == 'seal':
                self.ref['sha'] = 'changed'
            return result
        self.github.side_effect = change
        with self.assertRaises(wait.CommandError):
            self.resume()
        self.assertEqual(self.stage, 'blocked')
        self.assertNotIn('in_progress', self.writes)
        self.ref['sha'] = HEAD
        with self.assertRaises(wait.CommandError):
            self.resume()
        self.assertNotIn('in_progress', self.writes)

    def test_timeout_or_competition(self):
        self.active.append(dict(id='other'))
        with self.assertRaises(wait.CommandError):
            self.register()
        self.active.clear()
        self.rules.append(dict(enabled=True))
        with self.assertRaises(wait.CommandError):
            self.register()
        self.rules.clear()
        self.register()
        self.active.append(dict(id='other'))
        with self.assertRaises(wait.CommandError):
            self.resume()
        self.active.clear()
        self.clock.now.return_value = self.now + timedelta(seconds=41)
        with self.assertRaises(wait.CommandError):
            self.resume()
        self.assertEqual(self.writes, ['register', 'blocked'])
        self.github.assert_not_called()
