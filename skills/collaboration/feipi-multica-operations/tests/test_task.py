"""从三个包入口运行同一组受管身份，不访问本机 CLI 和个人配置。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from uuid import UUID

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
WS, PROJECT, CARD, OWNER, RUN = (str(UUID(int=i)) for i in range(1, 6))


class Task(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.log = self.root / 'calls'
        self.file = self.root / 'identity'
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('MULTICA_')}
        self.credentials = dict(MULTICA_TASK_ID=RUN, MULTICA_TOKEN='mat_synthetic')
        self.write(active=True, env=self.credentials)
        cli = self.root / 'official'
        self.env.update(MULTICA_CLI_PATH=str(cli), MULTICA_CLI_BIN=str(self.root / 'unused'),
                        MULTICA_WORKSPACE_ID=WS, MULTICA_AGENT_ID=OWNER,
                        MULTICA_SERVER_URL='https://example.invalid')
        cli.write_text("""#!/usr/bin/env python3
import json, sys
args = sys.argv[1:-2]
assert '--profile' not in args
while args[0].startswith('--'):
    args = args[2:]
with open('calls', 'a') as f:
    print(' '.join(args), file=f)
print(json.dumps(""" + repr({
            'workspace get': dict(id=WS),
            'project get': dict(id=PROJECT, workspace_id=WS),
            'issue get': dict(id=CARD, workspace_id=WS, identifier='DEMO-7', project_id=PROJECT,
                              assignee_type='agent', assignee_id=OWNER, blocked_count=0, status='blocked'),
            'issue runs': [dict(id=RUN, agent_id=OWNER, issue_id=CARD, workspace_id=WS, status='running')],
            'issue wakeup': [], 'issue metadata': {},
            'project workflow': dict(workflow=dict(workspace_id=WS, id='flow', is_default=False,
                                      steps=[dict(status_key='blocked', handler=dict(type='none'))])),
        }) + """[' '.join(args[:2])]))
""")
        cli.chmod(0o700)

    def write(self, **data):
        self.file.write_text(json.dumps(data))
        self.file.chmod(0o600)

    def check(self, env, valid):
        for command in [('project.py', 'handoff', CARD, '--project-id', PROJECT),
                        ('mentions.py', 'link', 'issue', 'DEMO-7'),
                        ('wait.py', 'resume', CARD, '--evidence', 'source', '--verified')]:
            with self.subTest(entry=command[0]):
                self.log.unlink(missing_ok=True)
                p = subprocess.run([sys.executable, SCRIPTS / command[0], *command[1:]],
                                   env=env, cwd=self.root, capture_output=True, text=True)
                self.assertNotIn('mat_', p.stderr + p.stdout)
                if not valid:
                    self.assertNotEqual(p.returncode, 0)
                    self.assertFalse(self.log.exists())
                elif command[0] == 'wait.py':
                    # 无登记的卡只允许查到原卡记录。
                    self.assertNotEqual(p.returncode, 0)
                    self.assertTrue(self.log.exists(), p.stderr)
                    self.assertIn('issue metadata list', self.log.read_text())
                else:
                    self.assertEqual(p.returncode, 0, p.stderr)
                    self.assertIn(RUN if command[0] == 'project.py' else CARD, p.stdout)

    def test_managed(self):
        self.check(dict(self.env, MULTICA_TASK_ENV_FILE=str(self.file)), True)

    def test_direct(self):
        self.check(dict(self.env, **self.credentials), True)

    def test_invalid(self):
        env = dict(self.env, MULTICA_TASK_ENV_FILE=str(self.file), **self.credentials)
        for key in (*self.credentials, 'MULTICA_AGENT_ID', 'MULTICA_WORKSPACE_ID', 'MULTICA_SERVER_URL'):
            self.write(active=True, env=dict(self.credentials, **{key: 'mat_foreign'}))
            self.check(env, False)
        self.write(active=False, env=self.credentials)
        self.check(env, False)
        self.write(active=True, env={})
        self.check(env, False)
        self.write(active=True, env=self.credentials)
        self.file.chmod(0o644)
        self.check(env, False)
        self.file.unlink()
        self.check(env, False)
        self.check(dict(self.env, MULTICA_TOKEN='wrong', MULTICA_TASK_ID=RUN), False)
