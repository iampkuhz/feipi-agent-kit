"""从默认 apply 入口验收常规发布。只替换云端传输和交互输入，使用临时回执目录。"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import fcntl
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import UUID

from test_skill_publication import Cloud
import main
from lib import skills
from lib.agents import description_with_release
from lib.workflow import workflow_description, workflow_steps


def uid(value):
    return str(UUID(int=value))


class Workspace(Cloud):
    workspace_label = '隔离发布'
    connections = [SimpleNamespace(daemon_id='d', runtime_ids={'rt'})]

    def __init__(self, root, packages, roles):
        super().__init__(root)
        self.events = []
        self.corrupt = False
        for name, files in packages.items():
            self.store(name, files)
        self.ids = {key: uid(i) for i, key in enumerate(roles, 100)}
        self.actors = {}
        for key, role in roles.items():
            actor = dict(role, workspace_id=self.workspace, id=self.ids[key], updated_at='before',
                         description=description_with_release(role, {}, key, role['version']),
                         permission_mode='private', visibility='private', runtime_id='rt',
                         runtime_mode='local', runtime_bound=True, status='busy',
                         skills=[dict(id=n, name=n, enabled=True) for n in role['workspace_skills']])
            if 'conversation_starters' in role:
                actor['conversation_starters'] = [dict(s, prompt=s['prompt'].rstrip('\n'))
                                                  for s in role['conversation_starters']]
            self.actors[actor['id']] = actor

        self.projects = {}
        for i, spec in enumerate((main.workflow_config(roles), main.declarations()[1]), 1):
            pid = uid(i + 10)
            steps = workflow_steps(spec, self.ids)
            for step in steps:
                if 'new_status' in step:
                    step['status_key'] = step.pop('new_status')['key']
                step.setdefault('handler', dict(type='none'))
            self.workflows.append(dict(id=uid(i), name=spec['name'], description=workflow_description(spec),
                                       workspace_id=self.workspace, steps=steps, is_default=False, project_ids=[pid]))
            self.projects[pid] = dict(id=pid, workspace_id=self.workspace, workflow_id=uid(i), title=spec['name'],
                                      status='in_progress', visibility='workspace', resource_count=0, archived_at=None,
                                      lead_type='agent', lead_id=self.ids['general-task-executor'])
        squad = main.squad_config(roles)
        self.team = dict(squad, id=uid(30), workspace_id=self.workspace, leader_id=self.ids[squad['leader']],
                         description=f"[workbench squad key: {squad['key']}]\n[workbench squad version: {squad['version']}]")
        self.members = [dict(squad_id=uid(30), member_type='agent', member_id=self.ids[key], role=value)
                        for key, value in squad['members'].items()]

    def use_connection(self, connection):
        assert connection.daemon_id == 'd'

    def runtime_skills(self, rid):
        assert rid == 'rt'
        return []

    def __call__(self, *args, **kwargs):
        op = args[:2]
        if op == ('agent', 'update'):
            assert args[3] == '--instructions' and len(args) == 5
            self.events.append(('update', args[2]))
            self.actors[args[2]].update(instructions=args[4], updated_at='after')
            return
        if op == ('agent', 'get'):
            row = deepcopy(self.actors[args[2]])
            if row['updated_at'] == 'after':
                self.events.append(('read', args[2]))
                if self.corrupt:
                    row['instructions'] = '错误回读'
            return row
        if op == ('agent', 'list'):
            return deepcopy(list(self.actors.values()))
        if op == ('skill', 'get') and len(args) == 3:
            self.events.append(('verify', args[2]))
            row = deepcopy(self.packages[args[2]])
            for item in [row, *row['files']]:
                item['content_hash'] = sha256(item.pop('content').encode()).hexdigest()
            return row
        if op == ('skill', 'import'):
            self.events.append(('import', Path(args[3]).stem))
        if op in (('skill', 'get'), ('skill', 'import'), ('skill', 'list'), ('workflow', 'list'), ('workflow', 'get')):
            return super().__call__(*args, **kwargs)
        if args[:3] == ('project', 'workflow', 'get'):
            project = self.projects[args[3]]
            flow = next(f for f in self.workflows if f['id'] == project['workflow_id'])
            return dict(project_id=project['id'], uses_default=False, workflow=deepcopy(flow))
        if args[:3] == ('project', 'resource', 'list'):
            assert args[3] in self.projects
            return []
        if op == ('project', 'get'):
            return deepcopy(self.projects[args[2]])
        if op == ('issue-status', 'list'):
            keys = 'backlog todo in_progress in_review delivery blocked done cancelled'.split()
            return [dict(id=uid(i), key=k, name='Delivery' if k == 'delivery' else k,
                         category='started' if k == 'delivery' else k) for i, k in enumerate(keys, 40)]
        rows = {
            ('project', 'list'): list(self.projects.values()), ('project', 'list', '--archived'): [],
            ('squad', 'list'): [self.team], ('squad', 'member', 'list', uid(30)): self.members,
            ('daemon', 'status'): dict(status='running', server_url=self.server, daemon_id='d',
                                       workspaces=[dict(id=self.workspace, runtimes=['rt'])]),
            ('runtime', 'list'): [dict(id='rt', workspace_id=self.workspace, status='online', provider='codex',
                                       runtime_mode='local', daemon_id='d')]}
        if args not in rows:
            raise AssertionError(f'常规发布有意外调用 {op}')
        return deepcopy(rows[args])


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roles = main.agent_configs('codex')
        sources = main.workspace_skill_sources(cls.roles)
        with TemporaryDirectory() as temp:
            cls.packages = {name: skills.stage_skill(source, Path(temp) / name) for name, source in sources.items()}

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, HOME=str(self.root)))
        self.cloud = Workspace(self.root, self.packages, self.roles)
        self.lead = self.cloud.ids['general-task-executor']
        self.actor = self.cloud.actors[self.lead]

    def publish(self, changes, *, failure='', confirm=None):
        prompts = []

        def answer(prompt):
            self.assertFalse(self.cloud.events)
            prompts.append(prompt)
            if len(prompts) == 1:
                self.assertIn('选择发布范围', prompt)
                return ''
            self.assertIn('确认发布', prompt)
            return confirm() if confirm else 'y'

        out = StringIO()
        mask = os.umask(0o077)
        self.addCleanup(os.umask, mask)
        with patch.object(main, 'Multica', return_value=self.cloud), patch('builtins.input', side_effect=answer), \
                patch.object(sys, 'argv', ['main.py', 'apply']), redirect_stdout(out), redirect_stderr(out):
            code = main.main()
        text = out.getvalue()
        self.assertEqual(code, int(bool(failure)), text[-1000:])
        self.assertEqual(len(prompts), 1 + bool(changes))
        if failure:
            self.assertIn(failure, text)
        history = self.root / '.local/state/feipi-workbench'
        plan, result = (json.loads(next((history / name).glob('record-*.json')).read_text())
                        for name in ('multica-plan', 'multica-apply'))
        self.assertEqual(plan['changes'], changes)
        self.assertEqual(result['success'], not failure)
        for key in ('issues', 'tasks'):
            self.assertEqual(result['counts'].get(key, 0), 0)
        if changes and not failure:
            self.assertEqual({k for op, k in self.cloud.events if op == 'verify'}, self.packages.keys())
        return text

    def test_no_change_stops_after_plan(self):
        self.assertIn('盘点无差异', self.publish(0))
        self.assertFalse(self.cloud.events)

    def test_busy_lead_upgrades_and_verifies_both_routes(self):
        self.actor['instructions'] = '原说明'
        # 发起回放的 Agent 正在交接。子进程的合成工单不能争用它的目录锁。
        task = self.root / 'task'
        task.mkdir()
        lock = os.open(task, os.O_RDONLY)
        self.addCleanup(os.close, lock)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with patch.dict(os.environ, MULTICA_TASK_ENV_FILE=str(task / 'env')):
            text = self.publish(1)
        self.assertEqual(self.cloud.events[:2], [('update', self.lead), ('read', self.lead)])
        self.assertEqual(self.actor['instructions'], self.roles['general-task-executor']['instructions'])
        self.assertIn('1 个工程项目可归版，1 个普通项目拒绝归版', text)
        self.assertIn('隔离回放通过', text)

    def previous_package(self):
        name = 'feipi-drawio-generate-diagram'
        files = self.packages[name].copy()
        version = skills.skill_version(files[skills.VERSION_PATH])
        self.assertGreater(version, 1)
        files[skills.VERSION_PATH] = skills.VERSION_PATTERN.sub(f'version: {version - 1}', files[skills.VERSION_PATH])
        self.cloud.store(name, files)
        return name

    def test_ordinary_package_verifies_without_functional_replay(self):
        name = self.previous_package()
        text = self.publish(1)
        self.assertEqual(self.cloud.events[0], ('import', name))
        self.assertNotIn('隔离回放通过', text)

    def test_package_and_role_in_one_release(self):
        name = self.previous_package()
        self.actor['instructions'] = '原说明'
        text = self.publish(2)
        writes = [event for event in self.cloud.events if event[0] != 'verify']
        self.assertEqual(writes, [('import', name), ('update', self.lead), ('read', self.lead)])
        self.assertIn('隔离回放通过', text)

    def test_cancel_before_write(self):
        self.actor['instructions'] = '原说明'
        self.publish(1, failure='取消发布', confirm=lambda: 'n')
        self.assertFalse(self.cloud.events)

    def test_concurrent_edit_before_write(self):
        self.actor['instructions'] = '原说明'

        def edit():
            self.actor['instructions'] = '外部更新'
            return 'y'

        self.publish(1, failure='盘点期间角色发生变化', confirm=edit)
        self.assertFalse(self.cloud.events)
        self.assertEqual(self.actor['instructions'], '外部更新')

    def test_corrupt_readback_stops_release(self):
        self.actor['instructions'] = '原说明'
        self.cloud.corrupt = True
        self.assertIn('发布回读不符', self.publish(1, failure='未完成发布验收'))
