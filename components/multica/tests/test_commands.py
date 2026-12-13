"""从公开装配入口及 Skill 自带脚本验收 Multica 工程行为。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).with_name('fixtures') / 'native_cli.py'
DELIVERY = ROOT / 'skills/collaboration/feipi-multica-manage-tasks/scripts/delivery.py'
WORKSPACE = '00000000-0000-4000-8000-000000000001'
PROJECT = '00000000-0000-4000-8002-000000000001'
AGENT = '00000000-0000-4000-8000-000000000009'
HEAD, MERGE, TIP = ('1' * 40, '2' * 40, '3' * 40)


class MulticaCase(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix='kit-multica-test-')
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name).resolve()
        self.path = self.directory / 'platform.json'
        for name in ('multica', 'gh'):
            executable = self.directory / name
            shutil.copyfile(FIXTURE, executable)
            executable.chmod(0o700)
        profile = self.directory / '.multica/profiles/desktop'
        profile.mkdir(parents=True)
        (profile / 'config.json').write_text(
            json.dumps({'server_url': 'https://multica.invalid', 'token': 'test-admin'}), encoding='utf-8')
        self.env = {key: value for key, value in os.environ.items() if not key.startswith('MULTICA_')}
        self.env.update(HOME=str(self.directory), MULTICA_FIXTURE=str(self.path), MULTICA_FIXTURE_API='1',
                        PYTHONPATH=str(FIXTURE.parent), PATH=str(self.directory) + os.pathsep + os.environ['PATH'])
        self.save({'agents': {}, 'skills': {}, 'properties': {}, 'workflows': {}, 'writes': [],
                   'tip': TIP, 'comparison': 'ahead',
                   'runtime_skills': [{'provider': 'codex', 'root': 'provider', 'key': 'feitato-mode',
                                       'name': 'feitato-mode', 'can_disable': True}],
                   'pr': {'base': {'repo': {'full_name': 'owner/repo'}, 'ref': 'develop'},
                          'head': {'sha': HEAD}, 'state': 'open', 'merged': False, 'merge_commit_sha': MERGE},
                   'issue': {'id': 'issue-id', 'workspace_id': WORKSPACE, 'project_id': PROJECT,
                             'assignee_id': AGENT, 'status': 'in_review',
                             'properties': {'工程交付仓库': 'owner/repo', '工程交付分支': 'develop'}}})

    def save(self, data):
        self.path.write_text(json.dumps(data), encoding='utf-8')

    def state(self):
        return json.loads(self.path.read_text(encoding='utf-8'))

    def run_cli(self, *args, status=0):
        result = subprocess.run(args, cwd=self.directory, env=self.env, capture_output=True, text=True, timeout=40)
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def apply(self, *args, status=0):
        return self.run_cli(str(ROOT / 'workbench'), 'multica', *args, status=status)

    def gate(self, *args, status=0):
        return self.run_cli(sys.executable, str(DELIVERY), *args, '--issue', 'T-1', status=status)

    def test_apply_publishes_one_workspace_workflow_without_project_binding(self):
        self.apply('apply')
        first = self.state()
        self.assertEqual(len(first['skills']), 35)
        self.assertEqual(len(first['properties']), 3)
        agents = {agent['name']: agent for agent in first['agents'].values()}
        self.assertEqual(len(agents), 4)
        for agent in agents.values():
            instructions = agent['instructions']
            self.assertIn('工作区 Skill `$feipi-multica-manage-tasks`', instructions)
            self.assertIn('从该根显式读取 `AGENTS.md`', instructions)
            self.assertNotIn('<!-- kit-local:', instructions)
        self.assertEqual(len(agents['Kit Feitato Verifier']['disabled_runtime_skills']), 2)
        names = {skill['id']: skill['name'] for skill in first['skills'].values()}
        analyst = {names[row['id']] for row in agents['Kit Feitato Analyst']['skills']}
        verifier = {names[row['id']] for row in agents['Kit Feitato Verifier']['skills']}
        self.assertIn('feitato-teach-code', analyst)
        self.assertIn('feitato-verify-benchmarks', verifier)
        self.assertNotIn('feitato-teach-code', verifier)
        self.assertNotIn('feitato-review-code-comments', verifier)
        self.assertIn('principle-guard-the-context-window', analyst & verifier)
        workflow, = first['workflows'].values()
        self.assertNotIn('project_ids', workflow)
        task_skill = next(skill for skill in first['skills'].values()
                          if skill['name'] == 'feipi-multica-manage-tasks')
        for status, role in (('todo', 'analyst'), ('in_progress', 'implementer'),
                             ('in_review', 'verifier'), ('started_2', 'coordinator')):
            step = next(step for step in workflow['steps'] if step['status_key'] == status)
            template = f'templates/{role}-handoff.md'
            self.assertIn(template, {item['path'] for item in task_skill['files']})
            self.assertIn(template, step['instructions'])
            self.assertIn('$feipi-multica-manage-tasks', step['instructions'])
            self.assertIn('回复与发布材料', step['instructions'])
        review = next(step for step in workflow['steps'] if step['status_key'] == 'in_review')
        self.assertEqual(review['handler']['id'], agents['Kit Feitato Verifier']['id'])
        self.assertEqual(review['next_status_key'], 'started_2')
        self.apply('apply')
        self.assertEqual(self.state(), first)

        drifted = self.state()
        drifted['workflows'][workflow['id']]['description'] = '旧 Workflow 说明'
        self.save(drifted)
        self.apply('apply')
        self.assertEqual(self.state()['workflows'], first['workflows'])

    def test_preview_uses_local_mount_list_without_platform_writes(self):
        before = self.state()
        roles = json.loads(self.apply('apply', '--preview').stdout)
        allowed = {name for row in roles.values() for name in row['workspace_skills']}
        specialty = {name for row in roles.values() for name in row['specialty_skills']}
        self.assertEqual((len(allowed), len(specialty)), (35, 24))
        self.assertFalse(allowed & specialty)
        self.assertTrue(all(not role['inherit_runtime_skills'] for role in roles.values()))
        self.assertEqual(self.state(), before)

    def test_apply_updates_field_description_without_recreating_the_field(self):
        state = self.state()
        state['properties']['工程交付分支'] = {
            'id': 'existing-field', 'name': '工程交付分支', 'type': 'text',
            'description': '旧字段说明',
        }
        self.save(state)
        self.apply('apply')
        field = self.state()['properties']['工程交付分支']
        self.assertEqual(field['id'], 'existing-field')
        self.assertEqual(field['description'], '工单确认的实际 PR 目标分支')

    def test_apply_requires_an_admin_terminal_and_running_daemon(self):
        initial = self.state()
        initial['stopped'] = True
        self.save(initial)
        self.apply('apply', status=1)
        self.assertEqual(self.state(), initial)
        self.env['MULTICA_TASK_ENV_FILE'] = str(self.directory / 'task-env')
        self.assertIn('管理员终端', self.apply('apply', status=1).stderr)
        self.assertEqual(self.state(), initial)

    def test_apply_stops_before_writes_when_skill_inventory_fails(self):
        initial = self.state()
        initial['fail_inventory'] = True
        self.save(initial)
        self.apply('apply', status=1)
        self.assertEqual(self.state(), initial)

    def test_gate_refuses_wrong_branch_or_role_and_open_candidate_cannot_close(self):
        self.env.update(MULTICA_TASK_ENV_FILE=str(self.directory / 'task-env'),
                        MULTICA_WORKSPACE_ID=WORKSPACE, MULTICA_AGENT_ID=AGENT)
        review = ('review', '--pr', '9', '--head', HEAD)
        state = self.state()
        state['pr']['base']['ref'] = 'main'
        self.save(state)
        self.assertIn('PR 目标不匹配', self.gate(*review, status=1).stderr)
        self.assertEqual(self.state(), state)
        state['pr']['base']['ref'] = 'develop'
        state['issue']['assignee_id'] = 'different-agent'
        self.save(state)
        self.assertIn('其他角色', self.gate(*review, status=1).stderr)
        state['issue']['assignee_id'] = AGENT
        self.save(state)
        self.assertEqual(json.loads(self.gate(*review).stdout)['status'], 'started_2')
        state = self.state()
        self.assertIn('尚无实际合入', self.gate('close', status=1).stderr)
        self.assertEqual(self.state(), state)
        state['pr']['merged'] = True
        state['comparison'] = 'diverged'
        self.save(state)
        self.assertIn('无法到达合入提交', self.gate('close', status=1).stderr)
        state['comparison'] = 'ahead'
        self.save(state)
        self.assertEqual(json.loads(self.gate('close').stdout)['status'], 'done')
        self.assertEqual(self.state()['issue']['status'], 'done')
