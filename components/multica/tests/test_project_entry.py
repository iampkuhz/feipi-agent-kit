"""同一次只读核对分别报告操作包、路由和实际安装。"""
from contextlib import redirect_stdout
from io import StringIO
import os
import stat
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_projects as fixture
from lib import local_project
from lib.bindings import SKILL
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

    def check(self, code, *expected, names=('alpha',)):
        args = SimpleNamespace(names=list(names), prepare=False)
        with redirect_stdout(StringIO()) as out, patch('lib.local_project.project_run.write_domain',
                                                       side_effect=AssertionError('只读核对不能申请写入')):
            actual = projects(self.fx.client, args, self.fx.roles, dict(key='eng'), self.versions)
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
