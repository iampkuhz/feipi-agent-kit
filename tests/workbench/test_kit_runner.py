"""只用合成事件验证所有者限制，私有文件与回环连接使用测试自己的临时资源。"""
import copy
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'scripts/kit_runner'))
sys.path.insert(0, str(ROOT/'scripts/harness'))
import isolated
import job
import kit_ci


class ParallelChecks(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.summary = self.root/'summary'
        env = patch.dict(os.environ, RUNNER_TEMP=workspace.name, GITHUB_ENV=str(self.root/'env'),
                         GITHUB_STEP_SUMMARY=str(self.summary))
        env.start()
        self.addCleanup(env.stop)

    def test_single_archive_for_selected_checks_and_mapping_fallback(self):
        harness = ROOT/'scripts/harness'
        for current in (True, False):
            def git(action, *args, output=None):
                if action == 'show':
                    return (harness/Path(args[0]).name).read_bytes() if current else b'changed'
                if action == 'diff':
                    return b'components/linux/README.md\0'
                self.assertEqual((action, args), ('archive', ('sha',)))
                output.write(b'content')
            with patch.object(job, 'HERE', harness), patch.object(job, 'git', side_effect=git) as calls:
                job.prepare('sha', ['base', 'head'])
            self.assertEqual(sum(call.args[0] == 'archive' for call in calls.call_args_list), 1)
            run = Path((self.root/'env').read_text().splitlines()[-1].split('=', 1)[1])
            self.assertEqual((run/'kit.tar').read_bytes(), b'content')
            plan = json.loads((run/'plan.json').read_text())
            self.assertEqual(plan['checks'], ['governance', 'linux'] if current else list(kit_ci.CHECKS))

    def test_only_selected_checks_run_once_and_share_the_archive(self):
        checks = ['governance', 'linux']
        with patch.object(isolated, 'check') as check:
            job.run_group(self.root, checks, ['mac'])
            job.run_group(self.root, checks, ['governance', 'gate'])
            job.run_group(self.root, checks, ['linux'])
            with self.assertRaises(FileExistsError):
                job.run_group(self.root, checks, ['linux'])
            self.assertEqual([c.args for c in check.call_args_list], [(self.root/'kit.tar', k) for k in checks])
        job.summarize(self.root, checks)
        self.assertEqual(self.summary.read_text().count('通过'), 2)

    def test_failure_does_not_hide_later_checks_or_allow_success(self):
        checks = ['governance', 'gate', 'multica-1']
        with patch.object(isolated, 'check', side_effect=[SystemExit('用例失败'), subprocess.TimeoutExpired('cmd', 1), None]):
            with self.assertRaisesRegex(ValueError, 'governance, gate'):
                job.run_group(self.root, checks, checks)
        with self.assertRaisesRegex(ValueError, 'governance, gate'):
            job.summarize(self.root, checks)
        self.assertIn('`multica-1` | 通过', self.summary.read_text())

    def test_empty_missing_or_interrupted_checks_block_merge(self):
        (self.root/'mac').touch()
        for checks in ([], ['linux'], ['mac']):
            with self.assertRaises(ValueError):
                job.summarize(self.root, checks)
        self.assertIn('缺少结果', self.summary.read_text())


class OwnerGuard(unittest.TestCase):
    def setUp(self):
        self.sha = 'a'*40
        self.env = dict(GITHUB_REPOSITORY=job.REPO, GITHUB_ACTOR=job.OWNER,
                        GITHUB_ACTOR_ID=str(job.USER_ID), GITHUB_TRIGGERING_ACTOR=job.OWNER,
                        GITHUB_EVENT_NAME='pull_request', GITHUB_SHA=self.sha,
                        GITHUB_WORKFLOW_SHA=self.sha)
        self.reference('refs/pull/2/merge')
        self.event = dict(repository=dict(id=job.REPO_ID, full_name=job.REPO, owner=dict(id=job.USER_ID)),
                          sender=dict(id=job.USER_ID), action='synchronize', number=2,
                          pull_request=dict(user=dict(id=job.USER_ID), head=dict(repo=dict(id=job.REPO_ID), sha='b'*40),
                                            base=dict(repo=dict(id=job.REPO_ID), ref='main', sha='c'*40)))

    def reference(self, ref):
        self.env.update(GITHUB_REF=ref, GITHUB_WORKFLOW_REF=f'{job.REPO}/{job.WORKFLOW}@{ref}')

    def test_original_and_rerun_must_both_be_owner(self):
        self.assertEqual(job.identity(self.env, self.event)[2], ['c'*40, 'b'*40])
        for key in self.env:
            with self.subTest(key=key), self.assertRaises(ValueError):
                job.identity(dict(self.env, **{key: 'other'}), self.event)
        for field in ('user', 'base', 'head'):
            event = copy.deepcopy(self.event)
            obj = event['pull_request'][field]
            obj.get('repo', obj)['id'] = 0
            with self.assertRaises(ValueError):
                job.identity(self.env, event)
        self.env['GITHUB_EVENT_NAME'] = 'workflow_dispatch'
        with self.assertRaises(ValueError):
            job.identity(self.env, self.event)
        self.reference('refs/heads/main')
        self.assertEqual(job.identity(self.env, self.event)[2], [])

    def test_workflow_or_parents_change_stops_before_execution(self):
        with tempfile.TemporaryDirectory() as d, patch.object(job, 'HERE', Path(d)):
            (Path(d)/Path(job.WORKFLOW).name).write_bytes(b'approved')
            for parents, workflow in [(b'wrong', b'approved'), (b'c'*40+b' '+b'b'*40, b'changed')]:
                with patch.object(job, 'git', side_effect=[self.sha.encode(), parents, workflow]):
                    with self.assertRaises(ValueError):
                        job.authorize(self.env, self.event, False)

    def test_only_enabled_system_loopback_proxy_is_used(self):
        settings = '  HTTPSEnable : 1\n  HTTPSPort : 8888\n  HTTPSProxy : 127.0.0.1\n'
        with patch.object(job.sys, 'platform', 'darwin'), patch.object(job.subprocess, 'check_output') as read:
            read.return_value = settings
            self.assertEqual(job.github_proxy(), 'http://127.0.0.1:8888')
            for invalid in ('', settings.replace('Enable : 1', 'Enable : 0'),
                            settings.replace('127.0.0.1', 'example.org'), settings.replace('8888', '65536'),
                            settings.replace('8888', 'invalid')):
                read.return_value = invalid
                self.assertIsNone(job.github_proxy())

    @patch.object(job, 'github_proxy', return_value='http://127.0.0.1:8888')
    def test_interrupted_fetch_retries_without_trusting_previous_reference(self, _proxy):
        failure = subprocess.CalledProcessError(128, 'git')
        with tempfile.TemporaryDirectory() as d, patch.object(job, 'HERE', Path(d)):
            (Path(d)/Path(job.WORKFLOW).name).write_bytes(b'approved')
            replies = [b'', failure, b'', self.sha.encode(), b'c'*40+b' '+b'b'*40, b'approved']
            with patch.object(job, 'git', side_effect=replies) as git:
                self.assertEqual(job.authorize(self.env, self.event, True)[0], self.sha)
                self.assertEqual([call.kwargs.get('proxy') for call in git.call_args_list],
                                 [None, _proxy.return_value, _proxy.return_value, None, None, None])
                for call in git.call_args_list[1:3]:
                    self.assertIn('--no-write-fetch-head', call.args)
                    self.assertIn('+refs/pull/2/merge:refs/kit/candidate', call.args)
            with patch.object(job, 'git', side_effect=[b'old', failure, failure]):
                with self.assertRaises(subprocess.CalledProcessError):
                    job.authorize(self.env, self.event, True)

    @unittest.skipUnless(sys.platform == 'darwin', '需要原生 macOS 沙箱')
    def test_private_file_and_network_are_unavailable(self):
        with tempfile.TemporaryDirectory(dir='/private/tmp') as outer, socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen()
            marker = Path(outer)/'outside'
            marker.write_text('fixture')
            scratch = Path(outer)/'inside'
            scratch.mkdir()
            probe = """import socket, sys
try:
    open(sys.argv[1]).read()
except PermissionError:
    pass
else:
    sys.exit('隔离目录外的文件可读')
with socket.socket() as connection:
    connection.settimeout(2)
    assert connection.connect_ex(('127.0.0.1', int(sys.argv[2]))) != 0
"""
            isolated.mac(scratch, 'python3 -IB -c "$1" "$2" "$3"', [probe, str(marker), str(listener.getsockname()[1])],
                         check=True, timeout=10)
