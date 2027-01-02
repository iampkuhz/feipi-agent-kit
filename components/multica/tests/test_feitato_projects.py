"""项目接入只使用合成的两台设备。所有未声明写操作均报错。"""
from copy import deepcopy
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib import feitato_projects as projects
from lib.bindings import declarations
from lib.cli import CommandError
from lib.config import agent_configs, config_snapshot, workflow_config
from lib.feitato import choose_name, role_fields
from lib.feitato_pair import installed_pair, resource_kind
from lib.maintenance_release import lead_for
from lib.projects import maintenance_route
from lib.workflow import workflow_description


def uid():
    return str(uuid4())


class Workspace:
    def __init__(self, path):
        self.config_path, self.workspace, self.server = path / 'config.json', uid(), 'https://example.org'
        self.owner = uid()
        self.runtimes, self.agents, self.skills, self.flows = {}, {}, {}, {}
        self.projects, self.resources, self.writes = {}, {}, []
        self.default = self.flow('Default', '', [dict(status_key='todo')], default=True)
        spec = declarations()[1]
        self.general = self.flow('General', workflow_description(spec), spec['steps'])
        self.engineering = workflow_config(agent_configs('codex'))
        self.four = self.flow('Engineering', workflow_description(self.engineering), self.engineering['steps'])
        self.daemon, self.targets = self.device()
        self.other, self.remote = self.device()
        self.lead = next(a['id'] for a in self.agents.values() if a['runtime_id'] == self.targets['codex'])
        self.change_count, self.history = 0, []

    def flow(self, name, description, steps, default=False):
        fid = uid()
        self.flows[fid] = dict(id=fid, workspace_id=self.workspace, name=name, description=description,
                               steps=steps, is_default=default, project_ids=[])
        return fid

    def device(self):
        daemon, targets = uid(), {}
        for kind in ('codex', 'qoder'):
            rid, aid = uid(), uid()
            targets[kind] = rid
            role = agent_configs(kind, directory='optional')['feitato']
            self.runtimes[rid] = dict(id=rid, provider=kind, workspace_id=self.workspace, runtime_mode='local',
                                      status='online', owner_id=self.owner, daemon_id=daemon,
                                      metadata=dict(capabilities=['local-worktree-v1']))
            for name in role['workspace_skills']:
                self.skills.setdefault(name, dict(id=uid(), workspace_id=self.workspace, name=name, updated_at='1'))
            a = role_fields(role, rid)
            a.update(id=aid, workspace_id=self.workspace, owner_id=self.owner, name=kind + '-' + daemon[:6],
                     runtime_bound=True, visibility='private', status='idle', disabled_runtime_skills=[],
                     has_custom_env=False, mcp_config_redacted=False, mcp_config=None, runtime_config={},
                     invocation_targets=[], skills=[dict(id=v['id'], name=n, enabled=True) for n, v in self.skills.items()])
            self.agents[aid] = a
        return daemon, targets

    def project(self, flow=None, lead=None):
        pid = uid()
        self.projects[pid] = dict(id=pid, title='测试 ' + pid[:5], description='边界', workspace_id=self.workspace,
                                  status='in_progress', lead_type='agent' if lead else None, lead_id=lead,
                                  workflow_id=flow, visibility='private', resource_count=0)
        self.flows[flow or self.default]['project_ids'].append(pid)
        self.resources[pid] = []
        return pid

    def resource(self, pid, daemon, path, mode='worktree'):
        self.projects[pid]['resource_count'] += 1
        self.resources[pid].append(dict(id=uid(), project_id=pid, workspace_id=self.workspace,
            resource_type='local_directory', resource_ref=dict(daemon_id=daemon, execution_mode=mode, local_path=path)))

    def __call__(self, *args, output=True):
        return deepcopy(self.call(*args))

    def call(self, *args):
        if args[:2] == ('issue', 'list'):
            return dict(issues=self.history, total=len(self.history), has_more=False)
        groups = dict(project=self.projects, workflow=self.flows, agent=self.agents,
                      runtime=self.runtimes, skill=self.skills)
        if args[1] == 'list':
            return list(groups[args[0]].values())
        if args[1] == 'get':
            return groups[args[0]][args[2]]
        if args[:2] == ('project', 'update'):
            assert args[3] == '--lead'
            self.projects[args[2]].update(lead_type='agent', lead_id=args[4])
        elif args[:3] == ('project', 'resource', 'list'):
            return self.resources[args[3]]
        elif args[:3] == ('project', 'resource', 'add'):
            self.resource(args[3], args[args.index('--daemon-id') + 1], args[args.index('--local-path') + 1],
                          args[args.index('--execution-mode') + 1])
        elif args[:2] == ('project', 'workflow'):
            pid = args[3]
            fid = self.projects[pid]['workflow_id']
            if args[2] == 'get':
                return dict(project_id=pid, uses_default=not fid, workflow=self.flows[fid or self.default])
            assert args[2] == 'set'
            if args[-1] == '--dry-run':
                return dict(dry_run=True, plan=dict(affected_issues=self.change_count, required=[],
                                                   total_issues=0, unchanged=[]))
            self.flows[fid or self.default]['project_ids'].remove(pid)
            self.projects[pid]['workflow_id'] = args[4]
            self.flows[args[4]]['project_ids'].append(pid)
        else:
            raise AssertionError(args)
        self.writes.append(args)


class FeitatoProjects(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.c = Workspace(self.root)

    def read(self, pid):
        c = self.c
        return projects.inspect_route(c, pid, c.daemon, c.lead, c.general)

    def connect(self, *answers, write=True):
        c = self.c
        with patch('builtins.input', side_effect=answers), patch.object(projects, 'check_clients'):
            projects.connect(c, c.targets, c.engineering, config_snapshot(), write=write)

    def test_checks_declared_model_without_usage(self):
        model = agent_configs('qoder', directory='optional')['feitato']['model']
        for text in ('Auto', f'({model}) 当前不可选', f'({model}) unavailable'):
            with patch.object(projects.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=text)), \
                    self.assertRaisesRegex(CommandError, 'Token Plan'):
                projects.check_clients()
        with patch.object(projects.subprocess, 'run', return_value=SimpleNamespace(
                returncode=0, stdout=f'Example ({model})')) as cli:
            projects.check_clients()
        self.assertEqual([call.args[0] for call in cli.call_args_list], [
            ['codex', 'login', 'status'], ['qodercli', '--list-models']])

    def test_switch_only_selected_and_noop_reinstall(self):
        c = self.c
        fresh, old = c.project(), c.project(c.general, uid())
        four = c.project(c.four)
        custom = c.project(c.flow('其他流程', '自行管理', []))
        off = c.project()
        c.projects[off]['archived_at'] = 'date'
        self.connect(write=False)
        self.connect('all', 'n')
        self.assertFalse(c.writes)
        self.connect('1', 'y')
        self.assertEqual(len(c.writes), 2)
        self.assertNotEqual(c.projects[old]['lead_id'], c.lead)
        self.connect('all', 'y')
        self.connect()
        self.assertEqual(len(c.writes), 3)
        for pid in (fresh, old):
            self.assertEqual((c.projects[pid]['lead_id'], c.projects[pid]['workflow_id']), (c.lead, c.general))
        for pid in (four, custom, off):
            self.assertIsNone(c.projects[pid]['lead_id'])
        for log in self.root.glob('feitato-projects-*.json'):
            self.assertEqual(log.stat().st_mode & 0o777, 0o600)
            self.assertNotIn('description', json.loads(log.read_text())['projects'][0])

    def test_two_devices_new_worktree_and_keep_old_resource(self):
        c = self.c
        pid = c.project(c.general, uid())
        c.resource(pid, c.other, 'other-machine')
        before = deepcopy(c.resources[pid])
        repo = self.root / 'example'
        repo.mkdir()
        with self.assertRaises(CommandError):
            self.connect('all', str(repo))
        self.assertFalse(c.writes)
        for args in (['init', '-q'], ['-c', 'user.name=Example', '-c', 'user.email=example@example.org',
                                    'commit', '-qm', '测试', '--allow-empty']):
            subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True)
        self.connect('all', str(repo), 'y')
        self.connect()
        self.assertEqual(len(c.writes), 2)
        self.assertEqual(c.resources[pid][:1], before)
        self.assertEqual(c.resources[pid][1]['resource_ref']['daemon_id'], c.daemon)
        self.assertEqual(c.writes[1][-1], c.lead)

    def test_migration_drift_rejected(self):
        c = self.c
        pid = c.project()
        item = self.read(pid)
        for changes in (dict(archived_at='date'), dict(lead_id=uid()), dict(visibility='workspace'),
                        dict(workflow_id=c.four), dict(description='新要求')):
            with self.subTest(changes=changes), patch.dict(c.projects[pid], changes), self.assertRaises(CommandError):
                projects.apply_one(c, item, c.daemon)
        c.change_count = 1
        with self.assertRaises(CommandError):
            projects.apply_one(c, item, c.daemon)
        self.assertFalse(c.writes)

    def test_no_cross_device_or_custom_agent(self):
        c = self.c
        first = installed_pair(c, c.targets)
        second = installed_pair(c, c.remote)
        self.assertNotEqual(first[1]['codex']['id'], second[1]['codex']['id'])
        self.assertEqual(choose_name(c, 'example', c.targets['codex'], paired=True), first[1]['codex']['name'])
        with self.assertRaises(CommandError):
            installed_pair(c, dict(c.targets, qoder=c.remote['qoder']))
        for change in (dict(instructions='手动定制'), dict(model='auto'), dict(invocation_targets=['x']),
                       dict(visibility='workspace'), dict(owner_id=uid()), dict(skills=[])):
            with self.subTest(change=change), patch.dict(c.agents[c.lead], change), self.assertRaises(CommandError):
                installed_pair(c, c.targets)

    def test_guarded_resource_visibility_and_duplicates(self):
        c = self.c
        pid = c.project(c.general)
        c.resource(pid, c.daemon, 'private', 'in_place')
        with self.assertRaisesRegex(ValueError, '固定副本'):
            self.read(pid)
        c.projects[pid]['visibility'] = 'workspace'
        self.assertIn('仍拒绝', self.read(pid).warning)
        self.assertEqual(resource_kind(c, c.projects[pid], c.resources[pid], c.other), 'remote')
        c.resource(pid, c.daemon, 'private', 'in_place')
        with self.assertRaises(CommandError):
            self.read(pid)
        self.assertFalse(c.writes)

    def test_pair_uses_scoped_skill_reads_when_cli_omits_mounts(self):
        c = self.c
        expected = installed_pair(c, c.targets)
        original, looked_up = c.call, set()

        def summaries(*args):
            if args[:3] == ('agent', 'skills', 'list'):
                looked_up.add(args[3])
                return c.agents[args[3]]['skills']
            result = deepcopy(original(*args))
            if args[:2] in (('agent', 'list'), ('agent', 'get')):
                for row in result if isinstance(result, list) else [result]:
                    row.pop('skills')
            return result

        with patch.object(c, 'call', summaries):
            self.assertEqual(installed_pair(c, c.targets), expected)
            pid = c.project(c.general, lead=c.lead)
            guests = {a['id']: a for a in c('agent', 'list')}
            checks = SimpleNamespace(roles={}, inventory=({}, c.runtimes, {v['id']: v for v in c.skills.values()}))
            package = (c.skills['feipi-multica-operations']['id'], '')
            args = c, c.projects[pid], c.flows[c.general], guests, checks, *declarations()
            self.assertEqual(maintenance_route(*args, package, resources=[]), ('Feitato', None))
            with self.assertRaisesRegex(CommandError, '平台操作包'):
                maintenance_route(*args, (uid(), ''), resources=[])
        self.assertEqual(looked_up, {row['id'] for row in expected[1].values()})
        self.assertFalse(c.writes)

    def test_old_backlog_and_wake_survive_but_active_run_or_drift_stops_switch(self):
        c = self.c
        prev, iid = uid(), uid()
        pid = c.project(c.general, lead=prev)
        c.resource(pid, c.daemon, 'private', 'in_place')
        c.history = [dict(workspace_id=c.workspace, project_id=pid, id=iid, status='backlog',
                          assignee_type='agent', assignee_id=prev)]
        wake = dict(workspace_id=c.workspace, id=uid(), issue_id=iid, enabled=True, agent_id=prev,
                    kind='event', condition={'type': 'issue_state', 'state': 'done'},
                    revision=1, fire_count=0, next_fire_at='t1', updated_at='t0')
        active, original = [], c.call

        def read(*args):
            if args == ('issue', 'runs', iid, '--active'):
                return active
            if args == ('issue', 'wakeup', 'list', iid):
                return [wake]
            return original(*args)

        with patch.object(c, 'call', read), patch.object(projects, 'local_plan') as plan:
            plan.return_value.difference.return_value = ''
            route = self.read(pid)
            self.assertIn('Backlog 1 张和已启用唤醒 1 条', route.warning)
            active.append(dict(id=uid()))
            with self.assertRaisesRegex(CommandError, '原卡'):
                projects.apply_one(c, route, c.daemon)
            active.clear()
            for change in (dict(enabled=False), dict(revision=2), dict(fire_count=1),
                           dict(condition={'type': 'issue_state', 'state': 'blocked'})):
                with self.subTest(change=change), patch.dict(wake, change), self.assertRaisesRegex(CommandError, '预览'):
                    projects.apply_one(c, route, c.daemon)
            self.assertFalse(c.writes)
            wake.update(next_fire_at='t3', updated_at='t2')
            projects.apply_one(c, route, c.daemon)
        self.assertEqual(c.writes, [('project', 'update', pid, '--lead', c.lead)])
        self.assertEqual(c.history[0]['assignee_id'], prev)
        self.assertTrue(wake['enabled'])

    def test_schedule_change_is_not_a_condition_poll(self):
        for wake in (dict(kind='event'), dict(kind='interval'), dict(kind='cron')):
            with self.subTest(wake=wake):
                self.assertNotEqual(projects.wake_snapshot(dict(wake, next_fire_at='t1')),
                                    projects.wake_snapshot(dict(wake, next_fire_at='t2')))

    def test_migration_checks_history_and_protects_assigned_tasks(self):
        c = self.c
        prev = uid()
        pid = c.project(lead=prev)
        c.history = [dict(workspace_id=c.workspace, project_id=pid, id=uid(), status='in_progress',
                          assignee_type='agent', assignee_id=prev)]
        with self.assertRaisesRegex(CommandError, '原流程切换'):
            self.read(pid)
        c.projects[pid]['workflow_id'] = c.general
        c.flows[c.general]['project_ids'].append(pid)
        c.resource(pid, c.daemon, 'private', 'in_place')
        with patch.object(projects, 'local_plan') as plan:
            plan.return_value.difference.return_value = ''
            with self.assertRaisesRegex(CommandError, '原卡'):
                self.read(pid)
        self.assertFalse(c.writes)

    def test_global_plan_recognizes_current_pair(self):
        c = self.c
        pid = c.project(c.general, c.lead)
        checks = SimpleNamespace(roles={}, inventory=({}, c.runtimes, {v['id']: v for v in c.skills.values()}))
        result = maintenance_route(c, c.projects[pid], c.flows[c.general], c.agents, checks, *declarations(),
                                   (c.skills['feipi-multica-operations']['id'], ''), resources=[])
        self.assertEqual(result, ('Feitato', None))
        agent = c.agents[c.lead]
        self.assertEqual(lead_for(c, c.projects[pid], {c.lead: agent}, [], c.runtimes), agent)
        c.resource(pid, c.daemon, 'protected', 'in_place')
        c.projects[pid]['visibility'] = 'workspace'
        role, local = maintenance_route(c, c.projects[pid], c.flows[c.general], c.agents, checks, *declarations(),
                                        (c.skills['feipi-multica-operations']['id'], ''), resources=c.resources[pid])
        self.assertIn('受保护命令停用', role)
        self.assertIsNone(local)
