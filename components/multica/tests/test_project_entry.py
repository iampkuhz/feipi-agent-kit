"""同一次只读核对分别报告操作包、路由和实际安装。"""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import os
import stat
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_projects as fixture
from lib import local_project
from lib.bindings import OPERATOR, SKILL, declarations, identity, protected_digest, render, state_file
from lib.routes import operator
from lib.cli import CommandError
from lib.projects import projects
from lib.skills import skill_versions, workspace_skill_sources


class EntryTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixture.ProjectTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.entry, self.repo = self.fx.entry, self.fx.repo
        self.resource = self.fx.client.resources['alpha'][0]
        self.resource['id'] = 'alpha-resource'
        self.versions = skill_versions(workspace_skill_sources(self.fx.roles))
        self.cloud(self.versions[SKILL])
        for command in (['add', 'AGENTS.md'], ['commit', '-qm', '合成基线']):
            subprocess.run(['git', '-c', 'user.name=Fixture', '-c', 'user.email=test@example.invalid',
                            *command], cwd=self.repo, check=True)

    def cloud(self, version):
        self.fx.resolve.return_value = dict(workspace_id='ws', id='s'), dict(version=version)

    def check_projects(self, names):
        args = SimpleNamespace(names=list(names), prepare=False)
        return projects(self.fx.client, args, self.fx.roles, dict(key='eng'), self.versions)

    def check(self, code, *expected, names=('alpha',)):
        with redirect_stdout(StringIO()) as out, patch('lib.local_project.project_run.write_domain',
                                                       side_effect=AssertionError('只读核对不能申请写入')):
            actual = self.check_projects(names)
        text = out.getvalue()
        self.assertEqual(code, actual, text)
        for item in expected:
            self.assertIn(item, text)
        return text

    def isolate(self):
        work = self.repo.with_name('run')
        work.mkdir(mode=0o700)
        self.resource['resource_ref']['local_path'] = str(work)

    def install(self):
        return self.fx.execute('alpha', prepare=True)[1]

    def snapshot(self):
        root = self.repo.parent
        return {p.relative_to(root): (p.stat().st_ino, p.stat().st_mode, p.stat().st_mtime_ns,
                                      p.read_bytes() if p.is_file() else None) for p in root.rglob('*')}

    def test_read_only_matrix_and_managed_repair(self):
        version = self.versions[SKILL]
        for layout in ('v1', 'v2'):
            if layout == 'v2':
                self.isolate()
            self.install()
            original = self.entry.read_bytes()
            self.assertTrue(original.startswith(f'# FeiPi project-run {layout} '.encode()))
            for cloud in (version - 1, version):
                self.cloud(cloud)
                package = '版本不同' if cloud != version else '共享操作包一致'
                for content, mode, result in (
                    (original, 0o700, '一致'), (None, 0o700, '缺失'),
                    (original + b'#\n', 0o700, '字节不同'),
                    (original.replace(b'\n', b'\r\n'), 0o700, '仅换行不同'),
                    (original, 0o600, '权限为 0600'),
                ):
                    with self.subTest(layout=layout, cloud=cloud, result=result):
                        if content is None:
                            self.entry.unlink()
                        else:
                            self.entry.write_bytes(content)
                            self.entry.chmod(mode)
                        before = self.snapshot()
                        self.check(int(cloud != version or result != '一致'), package, '项目路由一致',
                                   f'本机入口 {layout} {result}')
                        self.assertEqual(before, self.snapshot())
                        self.install()
                        self.assertEqual(self.entry.read_bytes(), original)
                        self.assertEqual(stat.S_IMODE(self.entry.stat().st_mode), 0o700)
                        self.assertIn('未写入', self.install())
                        self.check(int(cloud != version), f'本机入口 {layout} 一致')

    def test_route_failure_does_not_probe_or_hide_other_projects(self):
        self.cloud(None)
        self.fx.client.projects['alpha']['resource_count'] = 2
        with patch('lib.projects.local_plan', wraps=local_project.local_plan) as plan:
            self.check(1, '版本未知', '本机入口跳过', '资源', '本机入口 v1 缺失', names=())
            self.assertEqual([c.args[1]['id'] for c in plan.call_args_list], ['other'])
        del self.fx.client.projects['alpha']['resource_count']
        for problem in (dict(runtime_bound=False), dict(permission_mode=None), dict(skills=[]),
                        dict(instructions='非受管'), dict(archived_at='已归档')):
            with patch.dict(self.fx.client.agent, problem), patch('lib.projects.local_plan') as plan:
                self.check(1, '版本未知', '本机入口跳过')
                plan.assert_not_called()
        self.fx.resolve.return_value = None, None
        with patch('lib.projects.local_plan') as plan:
            self.check(1, '操作包缺失', '本机入口跳过')
            plan.assert_not_called()

    def test_package_and_entry_failures_are_independent(self):
        self.install()
        self.entry.write_bytes(self.entry.read_bytes() + b'#\n')
        self.entry.chmod(0o600)
        with patch('lib.projects.EngineeringCheck.package', return_value='同版内容有差异') as package:
            self.check(1, '同版内容有差异', '项目路由一致', '字节不同，权限为 0600', '本机入口 v1 缺失', names=())
            package.assert_called_once()
        self.cloud(None)
        with patch('lib.local_project.read_entry', side_effect=PermissionError('不可外显路径')):
            text = self.check(1, '版本未知', '本机入口跳过', '访问权限不足')
            self.assertNotIn('不可外显路径', text)

    def test_refuse_before_git_or_entry_read(self):
        config = self.repo / '.git/config'
        config.rename(config.with_suffix('.saved'))
        config.symlink_to(config.with_suffix('.saved'))
        with patch('lib.local_project.origin_hash') as origin:
            self.check(1, '本机入口跳过', '链接')
            origin.assert_not_called()
        config.unlink()
        config.with_suffix('.saved').rename(config)
        subprocess.run(['git', 'remote', 'set-url', 'origin', 'example:owner/other'], cwd=self.repo, check=True)
        with patch('lib.local_project.read_entry') as read:
            self.check(1, '本机入口跳过', 'origin')
            read.assert_not_called()

    def test_refuse_untrusted_paths_and_unknown_receipts(self):
        self.install()
        with patch.dict(self.resource, project_id='other'), patch('lib.local_project.origin_hash') as origin:
            self.check(1, '本机入口跳过', '资源')
            origin.assert_not_called()
        self.entry.chmod(0o744)
        self.check(1, '本机入口跳过', '权限')
        self.entry.unlink()
        self.entry.symlink_to(self.repo / 'AGENTS.md')
        self.check(1, '本机入口跳过', '链接')
        self.entry.unlink()
        os.link(self.repo / 'AGENTS.md', self.entry)
        self.check(1, '本机入口跳过', '链接')
        self.entry.unlink()
        self.entry.write_bytes(b'# FeiPi project-run v3 {}\n')
        self.entry.chmod(0o700)
        self.check(1, '本机入口跳过', '来源')
        with self.assertRaises(CommandError):
            self.install()
        self.assertEqual(self.entry.read_bytes(), b'# FeiPi project-run v3 {}\n')

    def test_migration_and_restore_same_binding(self):
        self.install()
        backup = self.entry.read_bytes()
        self.isolate()
        self.check(1, '本机入口 v2', '已安装 v1')
        self.install()
        with patch.dict(self.resource, id='another'):
            self.check(1, '本机入口跳过', '来源')
            with self.assertRaises(CommandError):
                self.install()
        self.resource['resource_ref']['local_path'] = str(self.repo)
        with self.assertRaises(CommandError):
            self.install()
        self.entry.write_bytes(backup)
        self.check(0, '本机入口 v1 一致')
        self.assertIn('未写入', self.install())

    def test_isolated_identity_change_is_diagnostic_only(self):
        self.isolate()
        self.install()
        before = self.entry.read_bytes()
        work = self.repo.with_name('run')
        work.rename(self.repo.with_name('previous-run'))
        work.mkdir(mode=0o700)
        self.check(1, '本机入口跳过', '资源 ID', '设备号', 'inode')
        with self.assertRaisesRegex(CommandError, '设备号'):
            self.install()
        self.assertEqual(self.entry.read_bytes(), before)

        # 即使目录也变了，其他头部字段有差异时不能归因于隔离标识。
        self.entry.write_bytes(before.replace(b'"project": "alpha"', b'"project": "other"', 1))
        text = self.check(1, '本机入口跳过', '不属于此项目')
        self.assertNotIn('设备号', text)

    def test_recheck_mode_after_confirmation(self):
        self.install()
        self.entry.write_bytes(self.entry.read_bytes() + b'#\n')
        with patch('lib.local_project.project_run.check_previous', side_effect=lambda _: self.entry.chmod(0o600)):
            with self.assertRaisesRegex(CommandError, '变化'):
                self.install()
        self.assertEqual(stat.S_IMODE(self.entry.stat().st_mode), 0o600)

    def test_reject_replaced_resource_while_confirming_v1(self):
        def confirm(_):
            self.resource['id'] = 'replacement'
            return 'y'

        with patch('builtins.input', side_effect=confirm), redirect_stdout(StringIO()), \
                self.assertRaisesRegex(CommandError, '变化'):
            local_project.prepare(self.fx.client, self.fx.client.projects['alpha'], [self.resource.copy()], 'd')
        self.assertFalse(self.entry.exists())

    def test_private_directories_before_and_after_confirmation(self):
        for layout in ('v1', 'v2'):
            if layout == 'v2':
                self.isolate()
            for name in ('data', 'tmp', 'cache'):
                folder = self.repo.with_name(name)
                for mode in (0o600, 0o500, 0o777):
                    with self.subTest(layout=layout, name=name, mode=mode):
                        def confirm(_):
                            folder.chmod(mode)
                            return 'y'

                        try:
                            with patch('builtins.input', side_effect=confirm), redirect_stdout(StringIO()), \
                                    self.assertRaisesRegex(CommandError, name):
                                local_project.prepare(self.fx.client, self.fx.client.projects['alpha'],
                                                      [self.resource], 'd')
                            self.assertFalse(self.entry.exists())
                            with patch('lib.local_project.origin_hash') as git, \
                                    patch('lib.local_project.read_entry') as read:
                                self.check(1, '本机入口跳过', name, '0700')
                                git.assert_not_called()
                                read.assert_not_called()
                        finally:
                            folder.chmod(0o700)
            self.install()
            self.check(0, f'本机入口 {layout} 一致')
            self.entry.unlink()

    def test_directory_drift_during_locked_install_preserves_previous_entry(self):
        self.install()
        previous = self.entry.read_bytes() + b'#\n'
        self.entry.write_bytes(previous)
        folder = self.repo.with_name('data')
        try:
            with patch('lib.local_project.project_run.check_previous', side_effect=lambda _: folder.chmod(0o600)):
                with self.assertRaisesRegex(CommandError, 'data'):
                    self.install()
            self.assertEqual(self.entry.read_bytes(), previous)
        finally:
            folder.chmod(0o700)

    def test_bad_operator_preserves_independent_project_checks(self):
        self.install()
        client = self.fx.client
        operator = dict(client.agent, id='o', name='独立运维',
                        description='[workbench agent key: multica-operator-ops version: 1]')
        client.extra = [operator]
        ops = dict(client.projects['alpha'], id='ops', title='ops', workflow_id='dedicated', lead_id='o')
        client.projects['ops'] = ops
        client.resources['ops'] = []
        flow = dict(client.flow, id='dedicated', description='独立流程', steps=[dict(status_key='todo', handler=None)])
        original = fixture.Workspace.__call__

        def reply(workspace, *cmd):
            if cmd == ('workflow', 'list'):
                return [deepcopy(client.flow), flow]
            if cmd == ('project', 'resource', 'list', 'ops'):
                self.fail('归属异常的项目不能继续查询资源')
            return original(workspace, *cmd)

        with patch.object(fixture.Workspace, '__call__', reply):
            for lead, steps, reason in (('o', flow['steps'], '运维流程'), (None, flow['steps'], '独立负责'),
                                        ('o', [None], '接手信息无法核实')):
                ops['lead_id'] = lead
                flow['steps'] = steps
                for names in (['alpha'], []):
                    for version in (self.versions[SKILL], self.versions[SKILL] - 1):
                        self.cloud(version)
                        with self.subTest(lead=lead, names=names, version=version), \
                                redirect_stdout(StringIO()) as out, self.assertRaises(CommandError) as err, \
                                patch('lib.local_project.read_entry', wraps=local_project.read_entry) as read:
                            self.check_projects(names)
                            text = out.getvalue()
                            self.assertIn(reason, text + str(err.exception))
                            self.assertIn('共享操作包一致' if version == self.versions[SKILL] else '版本不同', text)
                            self.assertIn('项目路由一致', text)
                            self.assertIn('本机入口 v1 一致', text)
                            self.assertEqual([c.args[0].parent.name for c in read.call_args_list],
                                             names or ['alpha', 'other'])
                            if not names:
                                self.assertIn('本机入口 v1 缺失', text)
                                self.assertIn('本机入口跳过', text)

    def registered_operator(self):
        client = self.fx.client
        del client.projects['other']
        general = fixture.pinned(fixture.definition(), 'f' * 64)
        client.flow.update(general)
        client.flow['description'] = (general['description'] + f"\n\n[workbench workflow version: {general['version']}]\n"
                                      + fixture.workflow_marker(general))
        agent = dict(client.agent, id='o', name='独立运维', custom_env_key_count=1, instructions='独立复核',
                     max_concurrent_tasks=3)
        client.extra = [agent]
        ops = dict(client.projects['alpha'], id='ops', title='ops', lead_id='o')
        client.projects['ops'] = ops
        resources = [dict(project_id='ops', workspace_id='ws', resource_type='github_repo',
                          resource_ref=dict(ref='main', url='https://github.com/iampkuhz/feipi-agent-kit'))]
        client.resources['ops'] = resources
        role = declarations()[0][OPERATOR]
        item = dict(identity(ops, agent, resources, role), role=OPERATOR, policy='ops 独立复核', original={})
        installed = item['installed'] = render('ops', item, role, 's')
        agent.update(instructions=installed['instructions'], description=installed['description'])
        return item

    def save_registration(self, records, **changes):
        client = self.fx.client
        state = dict(server=client.server, workspace=client.workspace, projects=records)
        state.update(changes)
        path = state_file(client)
        path.write_text(json.dumps(state))
        path.chmod(0o600)
        return path

    def check_damaged_registration(self, record, names, layout, cloud):
        path = self.save_registration({'ops': record})
        self.cloud(cloud)
        original = fixture.Workspace.__call__
        resources = []

        def track(workspace, *cmd):
            if cmd[:3] == ('project', 'resource', 'list'):
                resources.append(cmd[3])
            return original(workspace, *cmd)

        before = self.snapshot(), path.read_bytes()
        with patch.object(fixture.Workspace, '__call__', track), \
                redirect_stdout(StringIO()) as out, self.assertRaises(CommandError) as err, \
                patch('lib.local_project.project_run.write_domain', side_effect=AssertionError('只读不能申请写入')), \
                patch('lib.local_project.origin_hash', wraps=local_project.origin_hash) as git, \
                patch('lib.local_project.read_entry', wraps=local_project.read_entry) as read:
            self.check_projects(names)
        text = out.getvalue()
        self.assertEqual(resources, ['alpha'], text + str(err.exception))
        git.assert_called_once_with(self.repo)
        read.assert_called_once()
        self.assertEqual(read.call_args.args[0], self.entry)
        self.assertIn('共享操作包一致' if cloud == self.versions[SKILL] else '版本不同', text)
        self.assertIn('项目路由一致', text)
        self.assertIn(f'本机入口 {layout} 一致', text)
        self.assertIn('登记', str(err.exception))
        if not names:
            self.assertIn('本机入口跳过', text)
        self.assertEqual(before, (self.snapshot(), path.read_bytes()))

    def test_only_original_operator_limit_can_differ_in_saved_fingerprint(self):
        item = self.registered_operator()
        client = self.fx.client
        agent, = client.extra
        args = client, client.projects['ops'], agent, client.resources['ops']
        for old in (3, 1):
            saved = dict(item, protected=protected_digest(dict(agent, max_concurrent_tasks=old)))
            path = self.save_registration({'ops': saved})
            original = path.read_bytes()
            operator(*args)
            self.check(0, '项目路由一致', names=('ops',))
            for change in (dict(model='other'), dict(runtime_id='other'), dict(custom_env_key_count=2),
                           dict(max_concurrent_tasks=1), dict(permission_mode='public')):
                with self.subTest(old=old, change=change), patch.dict(agent, change):
                    with self.assertRaises(CommandError):
                        operator(*args, prepare=True)
                    self.check(1, names=('ops',))
            self.assertEqual(original, path.read_bytes())
        for change in (dict(protected=protected_digest(dict(agent, max_concurrent_tasks=2))),
                       dict(agent='other'), dict(resource='other'), dict(pending=True)):
            self.save_registration({'ops': dict(item, **change)})
            with self.assertRaises(CommandError):
                operator(*args)
            if 'agent' in change:
                with self.assertRaisesRegex(CommandError, '身份异常'):
                    self.check(1, names=('ops',))
            else:
                self.check(1, names=('ops',))

    def test_missing_operator_fields_preserve_independent_checks(self):
        item = self.registered_operator()
        version = self.versions[SKILL]
        for layout in ('v1', 'v2'):
            if layout == 'v2':
                self.isolate()
            self.install()
            self.save_registration({'ops': item})
            self.cloud(version)
            self.check(0, '2 个一致', f'本机入口 {layout} 一致', names=())
            for field in ('agent', 'role', 'agent=null'):
                damaged = item.copy()
                if field == 'agent=null':
                    damaged['agent'] = None
                else:
                    del damaged[field]
                for cloud in (version - 1, version):
                    for names in (['alpha'], []):
                        with self.subTest(layout=layout, field=field, cloud=cloud, names=names):
                            self.check_damaged_registration(damaged, names, layout, cloud)

    def test_malformed_registration_is_scoped_to_its_project(self):
        item = self.registered_operator()
        self.install()
        for record in (None, [], {}, dict(item, role=None), dict(item, role=[]), dict(item, role=' '),
                       dict(item, agent=[]), dict(item, agent={}), dict(item, agent='')):
            with self.subTest(record=type(record), role=record.get('role') if record else None,
                              agent=record.get('agent') if record else None):
                self.check_damaged_registration(record, [], 'v1', self.versions[SKILL])

    def test_untrusted_registration_file_still_stops_all_probes(self):
        with patch('lib.projects.local_plan') as plan:
            for changes in (dict(server='other'), dict(workspace='other'), dict(projects=[])):
                self.save_registration({}, **changes)
                with self.assertRaises(CommandError):
                    self.fx.execute('alpha')
            self.save_registration({}).chmod(0o644)
            with self.assertRaises(CommandError):
                self.fx.execute('alpha')
            plan.assert_not_called()

    def test_unscoped_general_does_not_ignore_extra_routing(self):
        for field in ('route_by_instructions', 'new_status'):
            with patch.dict(self.fx.client.flow['steps'][1], {field: True}), patch('lib.projects.local_plan') as plan:
                self.check(1, '维护流程有差异', '本机入口跳过')
                plan.assert_not_called()
