"""从三个包入口运行同一组受管身份，不访问本机 CLI 和个人配置。"""
import json
import os
from pathlib import Path
import shlex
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
response = """ + repr({
            'workspace get': dict(id=WS),
            'project get': dict(id=PROJECT, workspace_id=WS),
            'issue get': dict(id=CARD, workspace_id=WS, identifier='DEMO-7', project_id=PROJECT,
                              assignee_type='agent', assignee_id=OWNER, blocked_count=0, status='blocked'),
            'issue runs': [dict(id=RUN, agent_id=OWNER, issue_id=CARD, workspace_id=WS, status='running')],
            'issue wakeup': [], 'issue metadata': {},
            'project workflow': dict(workflow=dict(workspace_id=WS, id='flow', is_default=False,
                                      steps=[dict(status_key='blocked', handler=dict(type='none'))])),
        }) + """[' '.join(args[:2])]
if os.path.isfile('wait.json'):
    with open('wait.json') as f:
        wait = json.load(f)
    if args[:2] == ['issue', 'get']:
        response.update(wait['item'])
    if args[:2] == ['issue', 'wakeup']:
        response = wait['rules']
print(json.dumps(response))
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

    def test_handoff_wait_routes_are_read_only(self):
        # General 负责人和 Engineering 接收席沿工作流指向的同一入口执行。
        config = SCRIPTS.parents[3] / 'components/multica/runtime/config/workflows'
        waits = (SCRIPTS.parent / 'references/engineering-waits.md').read_text()
        general = (SCRIPTS.parent / 'references/general.md').read_text()

        def instructions(flow, status):
            steps = json.loads((config / (flow + '.json')).read_text())['steps']
            return next(s['instructions'] for s in steps
                        if s.get('status_key', s.get('new_status', {}).get('key')) == status)

        self.assertIn('references/general.md', instructions('general', 'todo'))
        self.assertIn('references/engineering-waits.md', general)
        self.assertIn('核对等待条件', general)
        coordinator = instructions('engineering', 'delivery')
        self.assertIn('references/engineering-waits.md', coordinator)
        self.assertIn('scripts/project.py handoff', coordinator)
        examples = [shlex.split(line) for line in waits.splitlines()
                    if line.startswith('python3 scripts/project.py handoff') and '--expect-' in line]
        upstream, other = str(UUID(int=6)), str(UUID(int=7))
        rule = dict(id=str(UUID(int=8)), workspace_id=WS, issue_id=CARD, agent_id=OWNER,
                    enabled=True, kind='event', mode='once', fire_count=0, max_fires=None,
                    interval_seconds=None, cron_expression=None, expires_at='2099-01-01T00:00:00Z',
                    on_timeout='wake', instruction='private', payload={'private': True})
        issue = dict(type='other_issue', issue_id=upstream, state='done')
        done = dict(rule, condition=issue)
        expected = ['--expect-issue', upstream, 'done']
        values = {'$issue': CARD, '$project_id': PROJECT, '$upstream_uuid': upstream}
        commands = [[values.get(arg, arg) for arg in example] for example in examples]
        base = ['python3', 'scripts/project.py', 'handoff', CARD, '--project-id', PROJECT]
        self.assertIn(base + expected, commands)
        self.assertIn(base + ['--expect-pr', 'checks'], commands)

        def query(args, rules, *, blockers=(), count=None, status='in_progress'):
            self.log.unlink(missing_ok=True)
            (self.root / 'wait.json').write_text(json.dumps(dict(
                rules=rules, item=dict(blocked_by=blockers, status=status,
                                       blocked_count=len(blockers) if count is None else count))))
            run = subprocess.run([sys.executable, SCRIPTS / 'project.py', 'handoff', CARD,
                                  '--project-id', PROJECT, *args], env=self.env, cwd=self.root,
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertNotIn('private', run.stdout + run.stderr)
            self.assertEqual(self.log.read_text().splitlines(), [
                'project get ' + PROJECT, 'issue get ' + CARD, 'issue runs ' + CARD + ' --active',
                'issue wakeup list ' + CARD])
            return json.loads(run.stdout)

        # 两个流程都从同一查询入口核对已触发次数，不能用默认值恢复耗尽的规则。
        checks = dict(rule, condition=dict(type='pull_request', event='checks_finished'))
        repeating = dict(checks, mode='continuous', max_fires=2, fire_count=1)
        missing = dict(repeating)
        del missing['fire_count']
        for status in ('in_progress', 'delivery'):
            for candidate, validity in (
                    (repeating, 'current'), (dict(repeating, fire_count=2), 'invalid'),
                    (missing, 'unknown'), (dict(checks, max_fires=2), 'invalid'),
                    (dict(checks, interval_seconds=30), 'invalid')):
                with self.subTest(status=status, candidate=candidate):
                    result = query(['--expect-pr', 'checks'], [candidate], status=status)
                    self.assertEqual(result['wakeups'][0]['validity'], validity)
                    self.assertEqual(result['wait_route'], 'condition' if validity == 'current' else 'mismatch')
            with self.subTest(status=status, target='malformed'):
                invalid = dict(done, condition=dict(issue, issue_id='synthetic_marker'))
                result = query(expected, [invalid], status=status)
                self.assertNotIn('synthetic_marker', json.dumps(result))
                self.assertIsNone(result['wakeups'][0]['condition']['issue_id'])
                self.assertEqual(result['wakeups'][0]['validity'], 'invalid')
                self.assertEqual(result['wait_route'], 'mismatch')

        for event in ('checks', 'checks_finished', 'merged', 'conflicts'):
            pr = dict(rule, condition=dict(type='pull_request', event=event))
            for wanted in ('checks', 'merged', 'conflicts'):
                result = query(['--expect-pr', wanted], [pr], status='delivery')
                same = event == wanted or (event == 'checks_finished' and wanted == 'checks')
                self.assertEqual(result['wait_route'], 'condition' if same else 'mismatch')
            # 另一条关联 PR 冲突，也不能证明上游工单完成。
            self.assertEqual(query(expected, [pr])['wait_route'], 'mismatch')
        self.assertEqual(query(['--expect-pr', 'merged'], [done])['wait_route'], 'mismatch')
        first = query(expected, [done])
        self.assertEqual(first['wait_route'], 'condition')
        self.assertEqual(query(expected, [done]), first)
        for change in (dict(issue_id=other), dict(state='ended'), dict(state='blocked'),
                       dict(state='in_review')):
            wrong = dict(done, condition=dict(issue, **change))
            self.assertEqual(query(expected, [wrong])['wait_route'], 'mismatch')
        redirected = dict(done, agent_id=other)
        self.assertEqual(query(expected, [redirected])['wait_route'], 'mismatch')
        self.assertEqual(query(expected + ['--expect-agent', other], [redirected])['wait_route'], 'condition')
        self.assertEqual(query(expected, [done, dict(done, id=other)])['wait_route'], 'ambiguous')
        for via in ('manual', 'stage'):
            deps = [dict(id=upstream, via=via, closed=False)]
            for rules in ([], [done]):
                native = query(expected, rules, blockers=deps)
                self.assertEqual(native['wait_route'], 'native')
                self.assertIn('不叠加', ''.join(native['checks']))
            self.assertEqual(query(expected, [], blockers=deps, status='backlog')['wait_route'], 'mismatch')
            self.assertEqual(query(['--expect-issue', upstream, 'blocked'], [], blockers=deps)['wait_route'],
                             'mismatch')
        self.assertEqual(query(expected, [done], count=1)['wait_route'], 'unknown')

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
