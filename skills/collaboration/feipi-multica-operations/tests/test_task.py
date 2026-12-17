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
        self.env.update(MULTICA_CLI_PATH=str(cli),
                        MULTICA_WORKSPACE_ID=WS, MULTICA_AGENT_ID=OWNER,
                        MULTICA_SERVER_URL='https://example.invalid')
        cli.write_text("""#!/usr/bin/env python3
import json, os, sys
if os.environ.get('EXPECT_INHERITED'):
    assert os.environ.get('MULTICA_TOKEN') == 'opaque'
if os.environ.get('SIMULATE_CLI_REJECTION'):
    sys.exit('agent execution context requires MULTICA_TOKEN (mat_secret)')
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

    def check(self, env, valid, *, wait_valid=None):
        for command in [('project.py', 'handoff', CARD, '--project-id', PROJECT),
                        ('mentions.py', 'link', 'issue', 'DEMO-7'),
                        ('wait.py', 'resume', CARD, '--evidence', 'source', '--verified')]:
            with self.subTest(entry=command[0]):
                self.log.unlink(missing_ok=True)
                p = subprocess.run([sys.executable, SCRIPTS / command[0], *command[1:]],
                                   env=env, cwd=self.root, capture_output=True, text=True)
                self.assertNotIn('mat_', p.stderr + p.stdout)
                allowed = wait_valid if command[0] == 'wait.py' and wait_valid is not None else valid
                if not allowed:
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

    def test_task_calls_delegate_authentication(self):
        # 入包的 CLI 脚本不自行认证、解析凭据或复制令牌轮换逻辑。
        for script in SCRIPTS.glob('*.py'):
            with self.subTest(script=script.name):
                source = script.read_text()
                self.assertNotIn('MULTICA_TOKEN', source)
                self.assertNotIn('MULTICA_CLI_BIN', source)
                self.assertNotRegex(source, r'''["']mat_''')

    def test_managed(self):
        self.check(dict(self.env, MULTICA_TASK_ENV_FILE=str(self.file)), True)

    def test_turn_replaces_stale_run_and_cli_receives_original_environment(self):
        self.check(dict(self.env, MULTICA_TASK_ENV_FILE=str(self.file), MULTICA_TASK_ID='stale',
                        MULTICA_TOKEN='opaque', EXPECT_INHERITED='1'), True)

    def test_direct(self):
        self.check(dict(self.env, **self.credentials), True)

    def test_queries_need_neither_token_nor_run(self):
        env = self.env.copy()
        env.pop('MULTICA_SERVER_URL')
        self.check(env, True, wait_valid=False)
        self.check(dict(env, MULTICA_TASK_ID=RUN), True)
        # 任务凭据形式由 CLI 决定，脚本不应假定格式。
        self.check(dict(env, MULTICA_TOKEN='opaque', MULTICA_TASK_ID=RUN), True)

    def test_use_native_path_when_cli_path_is_not_exported(self):
        env = dict(self.env, MULTICA_TASK_ID=RUN)
        (self.root / 'multica').symlink_to(env.pop('MULTICA_CLI_PATH'))
        env['PATH'] = str(self.root) + os.pathsep + env['PATH']
        self.check(env, True)

    def test_cli_rejection_does_not_fall_back_or_print_secrets(self):
        self.check(dict(self.env, MULTICA_TASK_ID=RUN, SIMULATE_CLI_REJECTION='1'), False)

    def test_reject_unanchored_overlay(self):
        env = dict(self.env, MULTICA_TASK_ENV_FILE=str(self.file), MULTICA_TASK_ID=RUN)
        env.pop('MULTICA_AGENT_ID')
        self.check(env, False)

    def test_only_run_bound_actions_read_run_id(self):
        # 查询替身不读任务文件。正式 CLI 另行验证文件失效和登录隔离。
        env = dict(self.env, MULTICA_TASK_ENV_FILE=str(self.file), **self.credentials)
        self.write(active=True, env=dict(MULTICA_TASK_ID=RUN))
        self.check(env, True)
        self.write(active=True, env=dict(self.credentials, MULTICA_TASK_ID='different'))
        p = subprocess.run([sys.executable, SCRIPTS / 'wait.py', 'resume', CARD,
                            '--evidence', 'source', '--verified'], env=env, cwd=self.root,
                           capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('身份或唯一运行不符', p.stderr)
        self.write(active=False, env=self.credentials)
        self.check(env, True, wait_valid=False)
        self.write(active=True, env={})
        self.check(env, True, wait_valid=False)
        self.write(active=True, env=self.credentials)
        self.file.chmod(0o644)
        self.check(env, True, wait_valid=False)
        self.file.unlink()
        self.check(env, True, wait_valid=False)
