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
        self.need_delivery = False
        self.next_id = 900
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

    def load_runtimes(self):
        self.runtime_candidates = {'rt': self.connections[0]}
        self.runtime_lookup_error = None

    def use_connection(self, connection):
        assert connection.daemon_id == 'd'

    def runtime_skills(self, rid):
        assert rid == 'rt'
        return []

    def __call__(self, *args, **kwargs):
        op = args[:2]

        def options(start):
            return {k[2:].replace('-', '_'): v for k, v in zip(args[start::2], args[start + 1::2], strict=True)}

        if op == ('agent', 'create'):
            row = options(2)
            row.update(id=uid(self.next_id), workspace_id=self.workspace, runtime_bound=True, runtime_mode='local',
                       visibility='private', permission_mode='private', status='idle', skills=[], updated_at='new')
            self.next_id += 1
            for key in ('max_concurrent_tasks', 'custom_args', 'conversation_starters'):
                if key in row:
                    row[key] = json.loads(row[key])
            for starter in row.get('conversation_starters', []):
                starter['prompt'] = starter['prompt'].rstrip('\n')
            self.actors[row['id']] = row
            self.events.append(('create', row['id']))
            return deepcopy(row)
        if args[:3] == ('agent', 'skills', 'list'):
            return deepcopy(self.actors[args[3]]['skills'])
        if args[:3] == ('agent', 'skills', 'set'):
            names = args[4].split('=')[1].split(',')
            self.actors[args[3]]['skills'] = [dict(id=n, name=n, enabled=True) for n in names]
            self.events.append(('bind', args[3]))
            return
        if op == ('agent', 'update'):
            if args[3] == '--description':
                self.actors[args[2]]['description'] = args[4]
                return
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
            rows = deepcopy(list(self.actors.values()))
            if uid(900) in self.actors:
                self.events.append(('list', uid(900)))
                if self.corrupt:
                    rows[-1]['skills'][0]['enabled'] = False
            return rows
        if op == ('workflow', 'create'):
            row = options(2)
            row.update(id=uid(self.next_id), workspace_id=self.workspace, project_ids=[], is_default=False,
                       steps=json.loads(Path(row.pop('steps_file')).read_text()))
            self.next_id += 1
            self.workflows.append(row)
            self.events.append(('workflow', row['id']))
            return deepcopy(row)
        if op == ('property', 'list'):
            return list(self.fields.values())
        if op == ('property', 'create'):
            row = options(2)
            self.fields[row['name']] = row
            return deepcopy(row)
        if op == ('squad', 'create'):
            row = options(2)
            self.team = dict(row, id=uid(30), workspace_id=self.workspace, leader_id=row['leader'])
            self.events.append(('squad', self.team['id']))
            return deepcopy(self.team)
        if op == ('squad', 'update'):
            self.team.update(options(3))
            return
        if op == ('squad', 'get'):
            return deepcopy(self.team)
        if args[:3] == ('squad', 'member', 'add'):
            row = options(4)
            self.members.append(dict(squad_id=args[3], member_type=row['type'], member_id=row['member_id'],
                                     role=row['role']))
            return
        if op == ('skill', 'list') and getattr(self, 'show_revision', False):
            return [dict(row, revision=self.packages[row['id']]['revision']) for row in super().__call__(*args)]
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
            flow = next(f for f in self.workflows if f['id'] == project['workflow_id'] or
                        (project['workflow_id'] is None and f['is_default']))
            return dict(project_id=project['id'], uses_default=flow['is_default'], workflow=deepcopy(flow))
        if args[:3] == ('project', 'resource', 'list'):
            assert args[3] in self.projects
            return []
        if op == ('project', 'get'):
            return deepcopy(self.projects[args[2]])
        if op == ('issue-status', 'create'):
            self.events.append(('status', options(2)['key']))
            self.need_delivery = False
            return options(2)
        if op == ('issue-status', 'list'):
            keys = 'backlog todo in_progress in_review delivery blocked done cancelled'.split()
            return [dict(id=uid(i), key=k, name='Delivery' if k == 'delivery' else k,
                         category='started' if k == 'delivery' else k) for i, k in enumerate(keys, 40)
                    if k != 'delivery' or not self.need_delivery]
        rows = {
            ('project', 'list'): list(self.projects.values()), ('project', 'list', '--archived'): [],
            ('squad', 'list'): [self.team] if self.team else [], ('squad', 'member', 'list', uid(30)): self.members,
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
            self.assertFalse([op for op, _ in self.cloud.events if op != 'list'])
            self.assertNotIn('选择发布范围', prompt)
            if '确认发布' not in prompt:
                self.assertIn('选择', prompt)
                return ''
            prompts.append(prompt)
            return confirm() if confirm else 'y'

        out = StringIO()
        mask = os.umask(0o077)
        self.addCleanup(os.umask, mask)
        with patch.object(main, 'Multica', return_value=self.cloud), patch('builtins.input', side_effect=answer), \
                patch.object(sys, 'argv', ['main.py', 'apply']), redirect_stdout(out), redirect_stderr(out):
            code = main.main()
        text = out.getvalue()
        self.assertEqual(code, int(bool(failure)), text[-1000:])
        self.assertEqual(len(prompts), int(bool(changes)))
        if failure:
            self.assertIn(failure, text)
        if changes is None:
            self.assertFalse(self.cloud.events)
            self.assertNotIn('NoneType', text)
            print(json.dumps(dict(case=self.id(), exit_code=code, changes=None, failure=failure,
                                  phases=[], events=[], readbacks=[]), ensure_ascii=False))
            return text
        history = self.root / '.local/state/feipi-workbench'
        plan, result = (json.loads(max((history / name).glob('record-*.json')).read_text())
                        for name in ('multica-plan', 'multica-apply'))
        self.assertEqual(plan['changes'], changes)
        self.assertEqual(result['success'], not failure)
        for key in ('issues', 'tasks'):
            self.assertEqual(result['counts'].get(key, 0), 0)
        verified = {k for op, k in self.cloud.events if op == 'verify'}
        phases = [(p['name'], p['done']) for p in result['phases']]
        readbacks = [line for line in text.splitlines() if line.startswith('已回读 · ')]
        if changes and not failure:
            self.assertEqual(verified, self.packages.keys())
            self.assertEqual(phases, [('Plan', True), ('Apply', True), ('Verify', True)])
            self.assertEqual(len(readbacks), changes)
            self.assertIn(f'本次完成 {changes} 批。', text)
        elif not changes:
            self.assertEqual(phases, [('Plan', True)])
        elif not self.cloud.events:
            self.assertEqual(phases[-1], ('Apply', False))
            self.assertFalse(readbacks)
        else:
            self.assertEqual(phases[-1], ('Verify', False))
        print(json.dumps(dict(case=self.id(), exit_code=code, commit=result['commit'], phases=phases, changes=changes,
                              success=result['success'], verified_skills=len(verified), readbacks=readbacks,
                              events=[op for op, _ in self.cloud.events if op != 'verify'],
                              functional='隔离回放通过' in text, failure=failure), ensure_ascii=False))
        return text

    def test_declarations_change_during_component_selection(self):
        from lib import config
        snapshot = config.config_snapshot()
        with patch.object(config, 'config_snapshot', side_effect=[snapshot, {}]):
            self.publish(None, failure='本轮本地发布配置发生变化')

    def test_without_revision_rereads_after_selection(self):
        self.publish(0)
        self.assertEqual(self.cloud.calls['skill', 'get'], 2 * len(self.packages))

    def test_no_change_stops_after_plan(self):
        self.cloud.show_revision = True
        self.assertIn('盘点无差异', self.publish(0))
        self.assertEqual(self.cloud.calls['skill', 'get'], len(self.packages))
        self.assertFalse(self.cloud.events)

    def test_regular_release_preserves_independent_coordinator(self):
        coordinator = dict(self.actor, id=uid(600), name='Coordinator', description='独立协调',
                           custom_args=['-c', 'features.respect_system_proxy=true'])
        self.cloud.actors[coordinator['id']] = deepcopy(coordinator)
        self.actor['instructions'] = '原说明'
        self.publish(1)
        self.assertEqual(self.cloud.actors[coordinator['id']], coordinator)

    def missing_engineering(self):
        self.cloud.workflows.pop(0)
        self.cloud.projects.pop(uid(11))
        self.cloud.team, self.cloud.members, self.cloud.fields = None, [], {}
        self.cloud.actors.pop(self.cloud.ids['feitato-analyst'])
        self.cloud.packages.pop('feitato-mode-analyst')

    def test_default_upgrade_uses_trusted_same_version_dependency(self):
        self.missing_engineering()
        name = skills.PLATFORM
        package = self.cloud.packages[name]
        package['content'] += '旧的同版说明'
        path, state = skills.skill_receipts(self.cloud)
        state['skills'][name], _ = skills.read_package(self.cloud, package)
        skills.save_skill_receipts(self.cloud, path, state)
        text = self.publish(5)
        choices = text.split('工作区 Skill\n', 1)[1].split('Squad\n', 1)[0]
        line, = (line for line in choices.splitlines() if name in line)
        self.assertIn('同版更新', line)
        self.assertIn('发布回执匹配', line)
        self.assertIn('仅随全量升级', line)
        self.assertNotIn('受阻', line)
        self.assertNotIn('所需工作区 Skill 受阻', text)
        self.assertIn('隔离回放通过', text)
        self.assertEqual(self.cloud.events[0], ('import', name))

    def test_default_upgrade_replaces_legacy_skill_in_place_once(self):
        name = 'feitato-control-cli'
        self.cloud.show_revision = True
        package = self.cloud.packages[name]
        notice = next(item for item in package['files'] if item['path'] == 'THIRD-PARTY-NOTICES')
        notice['content'] = '旧版声明'
        before, _ = skills.read_package(self.cloud, package)
        legacy = {k: before[k] for k in ('id', 'updated_at', 'version')}
        path, _ = skills.skill_receipts(self.cloud)
        path.write_text(json.dumps(dict(server=self.cloud.server, skills={name: legacy})))
        agents = deepcopy(self.cloud.actors)

        text = self.publish(1)
        self.assertRegex(text, rf'同版更新 +{name} .*旧版安装记录匹配.*仅随全量升级')
        self.assertEqual([e for e in self.cloud.events if e[0] != 'verify'], [('import', name)])
        self.assertEqual(self.cloud.actors, agents)
        saved = skills.skill_receipts(self.cloud)[1]['skills'][name]
        self.assertEqual(saved['id'], before['id'])
        self.assertEqual(saved['manifest'], skills.manifest(self.packages[name]))
        self.assertEqual(saved['revision'], before['revision'] + 1)
        self.cloud.events.clear()
        self.assertIn('盘点无差异', self.publish(0))

    def test_new_agent_resolved_before_squad_and_workflow(self):
        self.missing_engineering()
        self.cloud.need_delivery = True
        projects = deepcopy(self.cloud.projects)
        self.assertIn('隔离回放通过', self.publish(4))
        events = [op for op, _ in self.cloud.events]
        self.assertLess(events.index('import'), events.index('create'))
        self.assertLess(events.index('bind'), events.index('list'))
        self.assertLess(events.index('status'), events.index('workflow'))
        for op in ('squad', 'workflow'):
            self.assertLess(events.index('list'), events.index(op))
        self.assertEqual(self.cloud.workflows[-1]['steps'][1]['handler']['id'], uid(900))
        self.assertIn(uid(900), {m['member_id'] for m in self.cloud.members})
        self.assertEqual(self.cloud.projects, projects)
        self.assertEqual(len(self.cloud.fields), 3)
        self.cloud.events.clear()
        self.assertIn('盘点无差异', self.publish(0))

    def test_new_agent_bad_readback_keeps_consumers_unpublished(self):
        self.missing_engineering()
        self.cloud.corrupt = True
        self.assertIn('Agent 发布读回', self.publish(4, failure='未完成发布验收'))
        self.assertFalse(self.cloud.team)
        self.assertEqual(len(self.cloud.workflows), 1)

    def test_install_with_manual_default_keeps_project_binding(self):
        self.missing_engineering()
        self.cloud.actors.clear()
        self.cloud.packages.pop(skills.PLATFORM)
        project, = self.cloud.projects.values()
        project.update(workflow_id=None, lead_id=None, lead_type=None)
        default, = self.cloud.workflows
        default.update(name='手动', is_default=True, description='', steps=[dict(status_key='todo')])
        self.publish(2 + len(self.roles) + 3)
        self.assertIsNone(project['workflow_id'])
        self.assertEqual(len(self.cloud.workflows), 3)
        self.assertEqual(len(self.cloud.actors), len(self.roles))
        handlers = {s['handler']['id'] for s in self.cloud.workflows[-1]['steps'] if s.get('handler')}
        self.assertEqual(handlers, {m['member_id'] for m in self.cloud.members})

    def test_missing_package_attached_only_after_install(self):
        self.cloud.packages.pop(skills.PLATFORM)
        for row in self.cloud.actors.values():
            row['skills'] = [s for s in row['skills'] if s['id'] != skills.PLATFORM]
        text = self.publish(1 + len(self.cloud.actors))
        self.assertIn('新增挂载', text)
        self.assertEqual(self.cloud.events[0], ('import', skills.PLATFORM))
        self.assertEqual({key for op, key in self.cloud.events if op == 'bind'}, set(self.cloud.actors))

    def test_missing_package_does_not_mask_unknown_mount(self):
        self.cloud.packages.pop(skills.PLATFORM)
        self.publish(None, failure='技能绑定或启用状态不符')

    def test_missing_agent_cannot_replace_existing_handler(self):
        self.cloud.actors.pop(self.cloud.ids['feitato-analyst'])
        self.publish(None, failure='不能用新角色替换原指派')

    def test_unregistered_agent_is_not_adopted(self):
        self.actor['description'] = '同名外部角色'
        self.publish(None, failure='同名角色缺少 Kit 登记或版本')

    def test_new_agent_conflict_before_confirmation(self):
        self.missing_engineering()

        def conflict():
            self.cloud.actors[uid(999)] = dict(self.actor, id=uid(999), archived_at='old', description='',
                                               name=self.roles['feitato-analyst']['name'])
            return 'y'

        self.publish(4, failure='已存在，请重新盘点', confirm=conflict)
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

    def test_eof_after_plan(self):
        def stop():
            raise EOFError

        self.actor['instructions'] = '原说明'
        self.publish(1, failure='取消发布', confirm=stop)
        self.assertFalse(self.cloud.events)
        self.assertEqual(self.actor['instructions'], '原说明')

    def test_scope_conflict_on_runtime_profile_stops_before_reporting(self):
        other = Workspace(self.root, self.packages, self.roles)
        other.config_path = self.root / 'team' / 'config.json'
        other.config_path.parent.mkdir()
        other.projects.pop(uid(11))
        with patch.object(self.cloud, 'for_runtime', return_value=other):
            self.publish(None, failure='可见的在用项目不一致')
        history = self.root / '.local/state/feipi-workbench/multica-plan'
        self.assertFalse(list(history.glob('record-*.json')))

    def test_scope_change_after_confirmation_prevents_full_upgrade(self):
        self.actor['instructions'] = '原说明'
        ids = frozenset(self.cloud.projects)
        with patch.object(main, 'project_scope', side_effect=[ids, ids, frozenset()]):
            self.publish(1, failure='全量升级期间项目范围变化')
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

    def test_mixed_second_readback_bad(self):
        name = self.previous_package()
        self.actor['instructions'] = '原说明'
        self.cloud.corrupt = True
        text = self.publish(2, failure='未完成发布验收')
        self.assertEqual([op for op, _ in self.cloud.events if op != 'verify'], ['import', 'update', 'read'])
        self.assertEqual(text.count('已回读 · '), 1)
        self.assertIn('已回读 · 升级 ' + name, text)
        self.assertIn('发布回读不符', text)
        self.assertNotIn('隔离回放通过', text)
