"""用真实私有入口和独立 Git 副本验证并行边界。所有 CLI 回执都是合成数据。"""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import test_projects as fixture
from lib.local_project import prepare
from lib.project_run import group_alive


CLI = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
root = Path.cwd().parent
pid = root.name
issue = os.environ['ISSUE']
card = os.environ.get('CARD', issue)
a = dict(workspace_id='ws')
cmd = sys.argv[1:3]
if cmd == ['issue', 'get']:
    row = dict(a, id=card, project_id=pid, status='in_progress', assignee_type='agent', assignee_id='a',
               description_revision=int(os.environ.get('REVISION', '0')))
elif cmd == ['issue', 'runs']:
    row = [dict(a, id=os.environ.get('RUN', issue), agent_id='a', issue_id=card,
                status='running', work_dir=str(Path.cwd()))]
elif cmd == ['project', 'get']:
    row = dict(a, id=pid, title=pid, description='合成', visibility='private', lead_type='agent', lead_id='a')
elif cmd == ['project', 'resource']:
    row = [dict(a, id='resource', project_id=pid, resource_type='local_directory',
                resource_ref=dict(daemon_id='d', local_path=str(Path.cwd()), execution_mode='in_place'))]
else:
    sys.exit(1)
print(json.dumps(row))
"""

WRITE = """
import json, os, time
from pathlib import Path
issue = os.environ['ISSUE']
root = Path.cwd().parent
for name, key in [('data','FEIPI_DATA_DIR'), ('cache','FEIPI_CACHE_DIR'), ('tmp','FEIPI_TMP_ROOT')]:
    assert Path(os.environ[key]) == root / name
assert os.environ['FEIPI_PROJECT_KEY'] == root.name
start = time.time_ns()
# 同步信号放在临时目录，避免留下业务副本改动。
(root / 'tmp' / issue).touch()
until = time.monotonic() + 12
while not (root / 'go').exists():
    assert time.monotonic() < until
    time.sleep(0.02)
with (root / 'data' / 'writes').open('a') as stream:
    print(json.dumps([issue, start, time.time_ns()]), file=stream)
"""


class ProjectFixture(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.home = Path(temp).resolve()
        self.cli = self.home / 'cli'
        self.cli.write_text(CLI)
        self.cli.chmod(0o700)
        self.root = self.home / '.local/share/multica/projects'
        role = fixture.agent_configs('codex')[fixture.MAINTAINER]
        client = fixture.Workspace(self.home, role)
        self.client = client
        with patch.dict(os.environ, HOME=str(self.home)), patch('builtins.input', return_value='y'), \
                fixture.redirect_stdout(fixture.StringIO()):
            for key in client.projects:
                prepare(client, client.projects[key], client.resources[key], 'd')

    def git(self, *args, project='alpha'):
        return subprocess.check_output(['git', '-c', 'user.name=test', '-c', 'user.email=test@example.invalid',
                                        *args], cwd=self.root / project / 'repo',
                                       env=dict(HOME=str(self.home), PATH=os.environ['PATH']))

    def baseline(self, project='alpha'):
        self.git('add', '--', 'AGENTS.md', project=project)
        self.git('commit', '-qm', '基线', project=project)

    def launch(self, issue, script=WRITE, project='alpha', *, cwd=None, **extra):
        repo = cwd or self.root / project / 'repo'
        env = dict(PATH=os.environ['PATH'], HOME=str(self.home), ISSUE=issue, MULTICA_AGENT_ID='a',
                   MULTICA_CLI_PATH=str(self.cli), MULTICA_SERVER_URL='https://example.test',
                   MULTICA_TASK_ID=issue, MULTICA_WORKSPACE_ID='ws')
        command = script if isinstance(script, list) else [sys.executable, '-I', '-c', script]
        child = subprocess.Popen([sys.executable, '-I', '../project-run', issue, *command],
                                 cwd=repo, env={**env, **extra}, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.collect, child)
        return child

    @staticmethod
    def collect(child):
        if child.poll() is None:
            child.terminate()
        child.communicate(timeout=10)

    def until(self, condition):
        deadline = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)

    def finish(self, process, ok=True):
        error = process.communicate(timeout=15)[1]
        self.assertEqual(process.returncode == 0, ok, error)
        return error


class ProjectRun(ProjectFixture):
    def test_independent_and_contended(self):
        self.baseline()
        self.baseline('other')
        alpha, other = self.root / 'alpha', self.root / 'other'
        alias = self.home / 'alias'
        alias.symlink_to(alpha, target_is_directory=True)
        left, right = self.launch('one'), self.launch('two', project='other')
        self.until(lambda: (alpha / 'tmp/one').exists() and (other / 'tmp/two').exists())
        start = time.time_ns()
        self.assertIn('写入中', self.finish(self.launch('three', project=alias), False))
        end = time.time_ns()
        self.assertFalse((alpha / 'tmp/three').exists())
        for folder in (alpha, other):
            (folder / 'go').touch()
        for child in (left, right):
            self.finish(child)
        rows = [json.loads((f / 'data/writes').read_text()) for f in (alpha, other)]
        self.assertEqual([r[0] for r in rows], ['one', 'two'])
        self.assertLess(max(r[1] for r in rows), start)
        self.assertLess(end, min(r[2] for r in rows))
        print('隔离验收（任务、开始与结束 Unix 纳秒、写入次数）',
              [r + [1] for r in rows] + [['three', start, end, 0]])
        self.finish(self.launch('fresh'))
        self.assertEqual(len((alpha / 'data/writes').read_text().splitlines()), 2)

    def test_concurrent_start(self):
        self.baseline()
        root = self.root / 'alpha'
        tasks = [self.launch(name) for name in ('a', 'b')]
        self.until(lambda: sum(t.poll() is not None for t in tasks) == 1)
        (root / 'go').touch()
        errors = [t.communicate(timeout=10)[1] for t in tasks]
        self.assertEqual(sorted(t.returncode for t in tasks), [0, 1])
        self.assertIn('写入中', ''.join(errors))
        self.assertEqual(len((root / 'data/writes').read_text().splitlines()), 1)

    def test_lease_loss_and_wrong_identity(self):
        self.baseline()
        root = self.root / 'alpha'
        path = self.home / 'turn'
        path.write_text(json.dumps(dict(active=True, env=dict(MULTICA_TASK_ID='old'))))
        path.chmod(0o600)
        process = self.launch('old', MULTICA_TASK_ENV_FILE=str(path))
        self.until((root / 'tmp/old').exists)
        path.write_text('{"active":false}')
        self.assertIn('失效', self.finish(process, False))
        self.finish(self.launch('wrong', MULTICA_AGENT_ID='foreign'), False)
        self.assertFalse((root / 'tmp/wrong').exists())
        self.assertFalse((root / 'data/writes').exists())
        (root / 'go').touch()
        self.finish(self.launch('fresh'))

    def test_lease_loss_while_rechecking_slow_cli(self):
        self.baseline()
        root = self.root / 'alpha'
        entry = root / 'project-run'
        # 给正常 CLI 往返留出完整周期，仍短于 3 秒的合成慢查询。
        entry.write_text(entry.read_text().replace('RECHECK_INTERVAL = 15', 'RECHECK_INTERVAL = 1'))
        self.cli.write_text(CLI + """
if cmd == ['issue', 'get'] and issue == 'old' and (root / 'running').exists():
    import time
    (root / 'waiting').touch()
    time.sleep(3)
""")
        turn = self.home / 'turn'
        turn.write_text(json.dumps(dict(active=True, env=dict(MULTICA_TASK_ID='old'))))
        turn.chmod(0o600)
        script = """
from pathlib import Path
import time
root = Path.cwd().parent
(root / 'running').touch()
while not (root / 'waiting').exists():
    time.sleep(0.02)
time.sleep(1.2)
(root / 'data/writes').touch()
"""
        child = self.launch('old', script, MULTICA_TASK_ENV_FILE=str(turn))
        self.until((root / 'waiting').exists)
        turn.write_text('{"active":false}')
        self.assertIn('失效', self.finish(child, False))
        self.assertFalse((root / 'data/writes').exists())
        self.finish(self.launch('fresh', 'pass'))

    def test_unverified_process_group_remains_protected(self):
        with patch('os.killpg', side_effect=[PermissionError(), ProcessLookupError()]):
            self.assertTrue(group_alive(123))
            self.assertFalse(group_alive(123))

    def test_supervisor_lost_and_directory_reused(self):
        self.baseline()
        root = self.root / 'alpha'
        process = self.launch('original')
        self.until((root / 'tmp/original').exists)
        group = int((root / '.project-run.pgid').read_text())
        process.kill()
        process.wait(timeout=5)
        try:
            self.assertIn('残留', self.finish(self.launch('next', 'pass'), False))
        finally:
            (root / 'go').touch()
        self.until(lambda: not group_alive(group))
        self.finish(self.launch('next', 'pass'))

    def test_replaced_directory_fails_closed(self):
        self.baseline()
        root = self.root / 'alpha'
        child = self.launch('one')
        self.until((root / 'tmp/one').exists)
        (root / 'cache').rename(root / 'old-cache')
        (root / 'cache').mkdir(mode=0o700)
        self.finish(child, False)
        self.assertFalse((root / 'data/writes').exists())

    def test_orphan_without_inherited_fds(self):
        self.baseline()
        # 退出的主命令不持有任何锁，孙进程也已关闭文件描述符。
        root = self.root / 'alpha'
        orphan = """import subprocess, sys
subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(1.5)'],
                 close_fds=True, stderr=subprocess.DEVNULL)
"""
        self.assertIn('残留', self.finish(self.launch('one', orphan), False))
        group = int((root / '.project-run.pgid').read_text())
        self.assertIn('残留', self.finish(self.launch('two', 'pass'), False))
        self.until(lambda: not group_alive(group))
        self.finish(self.launch('three', 'pass'))
        self.assertFalse((root / '.project-run.pgid').exists())
