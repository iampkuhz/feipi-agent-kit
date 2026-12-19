"""用隔离的主线历史、正式打包器和合成工作区复验需求定义包。"""
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import test_skill_publication as publication
from lib.cli import CommandError
from lib.plan import Change, inspect_workspace
from lib.skills import (KIT, SCOPE, VERSION_PATH, apply_skills, check_scope_release,
                        local_package, manifest, save_skill_receipts, skill_receipts, skill_versions,
                        workspace_skill_sources)


class ScopeRelease(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(
            ['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', *args],
            cwd=self.root, env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull,
                                    GIT_CONFIG_NOSYSTEM='1'), text=True).strip()

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.cloud = publication.Cloud(self.root)
        source = workspace_skill_sources({})[SCOPE]
        self.source = self.root / source.relative_to(KIT)
        shutil.copytree(source, self.source)
        (self.root / 'scripts').symlink_to(KIT / 'scripts', target_is_directory=True)
        self.enterContext(patch('lib.skills.KIT', self.root))
        self.sources = {SCOPE: self.source}
        self.versions = skill_versions(self.sources)
        self.version = self.versions[SCOPE]
        self.assertGreater(self.version, 1)
        self.target = self.package()
        self.entry = self.source / 'SKILL.md'
        self.metadata = self.source / VERSION_PATH
        self.git('init', '-q', '--template=')
        self.entry.write_text(f'---\nname: {SCOPE}\n---\n合成已发布入口\n')
        self.metadata.write_text(f'version: {self.version - 1}\n')
        self.old = self.package()
        self.base = self.commit()
        self.cloud.store(SCOPE, self.old)
        self.entry.write_text(self.target['SKILL.md'])
        self.commit()  # 模拟在首次提交后改动入口却未升版
        self.metadata.write_text(self.target[VERSION_PATH])
        self.release = self.commit()

    def package(self):
        return local_package(Change(SCOPE, SCOPE, skill_versions(self.sources)[SCOPE]), self.source)

    def commit(self):
        self.git('add', 'skills')
        self.git('commit', '-qm', '合成需求包')
        return self.git('rev-parse', 'HEAD')

    def plan(self):
        self.path, self.state = skill_receipts(self.cloud)
        skills, *_ = inspect_workspace(
            self.cloud, {}, self.versions, self.state, dict(key='s', name='小队', version=1, id=None),
            [], sources=self.sources)
        self.change = skills[SCOPE]
        return self.change.action

    def apply(self):
        self.assertTrue(self.change.automatic)
        self.change.selected = True
        apply_skills(self.cloud, {SCOPE: self.change}, self.sources, self.path, self.state)

    def imports(self, number):
        self.assertEqual(self.cloud.calls['skill', 'import'], number)
        self.assertFalse(self.cloud.calls['bind'])

    def test_release_check_uses_shipped_contents(self):
        check_scope_release(self.source, self.base)
        released = self.release
        (self.source / 'maintenance/note').write_text('当天只改维护资料')
        check_scope_release(self.source, released)
        extra = self.source / 'empty'
        extra.touch()
        with self.assertRaisesRegex(CommandError, '递增版本'):
            check_scope_release(self.source, released)
        extra.unlink()
        self.entry.write_text('同日再次修改入口')
        with self.assertRaisesRegex(CommandError, '递增版本'):
            check_scope_release(self.source, released)
        self.entry.write_text(self.target['SKILL.md'])
        self.metadata.write_text(self.old[VERSION_PATH])
        with self.assertRaisesRegex(CommandError, '递增版本'):
            check_scope_release(self.source, released)

    def test_only_first_delivery_is_the_source_then_repeat_skips(self):
        self.assertEqual(self.plan(), '升级')
        self.assertEqual(self.change.package_plan.before['manifest'], manifest(self.old))
        self.apply()
        self.assertEqual(self.cloud.upload, self.target)
        self.assertEqual(self.plan(), '跳过')
        self.assertEqual(self.state['skills'][SCOPE]['manifest'], manifest(self.target))
        self.cloud.packages[SCOPE]['content'] += '同时间戳下的意外变更'
        self.assertEqual(self.plan(), '受阻')
        self.imports(1)

    def test_known_v1_amendment_requires_the_entire_main_package(self):
        first = 'ad787604a8d151f93ed3c3ac0557e059b491e9ca'
        amendment = '3133c78893649b5b1884bd884ee492f6a0d8d7ff'
        amended = {**self.old, 'SKILL.md': '已核对的历史补订'}
        packages = {first: self.old, amendment: amended, self.release: self.target}
        with patch('lib.skills.first_version', side_effect=lambda root, path, v: first if v == 1 else self.release), \
                patch('lib.skills.scope_baseline', side_effect=lambda path, rev: packages[rev]):
            self.cloud.store(SCOPE, amended)
            self.assertEqual(self.plan(), '升级')
            self.cloud.store(SCOPE, {**amended, 'extra': '未确认'})
            self.assertEqual(self.plan(), '受阻')
        self.imports(0)

    def test_revised_target_with_older_cloud_stops_before_selection(self):
        (self.source / 'maintenance/note').write_text('维护材料')
        self.assertEqual(self.plan(), '升级')
        (self.source / 'empty').touch()
        self.commit()
        self.assertEqual(self.plan(), '受阻')
        self.assertIn('递增版本', self.change.reason)
        self.imports(0)

    def test_lost_response_recovers_only_the_same_object(self):
        self.assertEqual(self.plan(), '升级')

        def lose_response(action, row):
            if action == 'import':
                raise TimeoutError()

        self.cloud.fault = lose_response
        with self.assertRaisesRegex(CommandError, '勿重发'):
            self.apply()
        self.cloud.fault = None
        self.cloud.packages['replacement'] = dict(self.cloud.packages.pop(SCOPE), id='replacement')
        self.assertEqual(self.plan(), '受阻')
        self.cloud.packages[SCOPE] = dict(self.cloud.packages.pop('replacement'), id=SCOPE)
        self.assertEqual(self.plan(), '查回')
        self.apply()
        self.assertEqual(self.plan(), '跳过')
        self.assertFalse(self.state['pending'])
        self.imports(1)

    def test_unknown_older_unversioned_same_and_newer_are_not_selected(self):
        for contents, expected in [
            ({**self.old, 'SKILL.md': '来源不明'}, '受阻'),
            ({**self.old, 'only-on-cloud': ''}, '受阻'),
            ({'SKILL.md': self.old['SKILL.md']}, '受阻'),
            ({**self.target, 'SKILL.md': '同版差异'}, '受阻'),
            ({**self.target, VERSION_PATH: f'version: {self.version + 1}\n'}, '跳过'),
        ]:
            self.cloud.store(SCOPE, contents)
            self.assertEqual(self.plan(), expected)
            self.assertFalse(self.change.selectable)
        self.imports(0)

    def test_drift_after_preview_stops_before_import(self):
        self.assertEqual(self.plan(), '升级')
        self.cloud.packages[SCOPE]['content'] += '并发改写'
        with self.assertRaisesRegex(CommandError, '重新预览'):
            self.apply()
        self.imports(0)

    def test_previous_identity_and_missing_history(self):
        self.assertEqual(self.plan(), '升级')
        self.apply()
        self.cloud.packages['other'] = dict(self.cloud.packages.pop(SCOPE), id='other')
        self.assertEqual(self.plan(), '受阻')
        self.assertIn('原对象', self.change.reason)
        self.cloud.packages.clear()
        self.assertEqual(self.plan(), '受阻')
        self.cloud.store(SCOPE, self.old)
        with patch('lib.skill_history.git', return_value=b'true'):
            self.assertEqual(self.plan(), '受阻')
            self.assertIn('完整 Kit 历史', self.change.reason)
        self.imports(1)

    def test_lost_object_between_plans_keeps_identity_without_success_proof(self):
        for cached in (True, False):
            with self.subTest(cached=cached), TemporaryDirectory() as directory:
                self.cloud = publication.Cloud(Path(directory))
                self.cloud.store(SCOPE, self.old)
                self.assertEqual(self.plan(), '升级')
                if cached:
                    self.state['skills'][SCOPE] = self.change.package_plan.before
                    save_skill_receipts(self.cloud, self.path, self.state)
                self.cloud.packages['new'] = dict(self.cloud.packages.pop(SCOPE), id='new')
                with self.assertRaisesRegex(CommandError, '重新预览'):
                    self.apply()
                self.assertEqual(self.plan(), '受阻')
                self.assertEqual(self.state['skills'][SCOPE], {'id': SCOPE})
                self.assertFalse(self.state['pending'])
                self.cloud.packages[SCOPE] = dict(self.cloud.packages.pop('new'), id=SCOPE)
                self.assertEqual(self.plan(), '升级')
                self.imports(0)

    def test_identity_survives_failure_of_first_list_after_confirmation(self):
        self.assertEqual(self.plan(), '升级')
        self.assertFalse(self.path.exists())  # 预览未确认不写回执
        with patch.object(publication.Cloud, '__call__', side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                self.apply()
        self.cloud.packages['second'] = dict(self.cloud.packages.pop(SCOPE), id='second')
        self.assertEqual(self.plan(), '受阻')
        self.assertEqual(self.state['skills'][SCOPE], {'id': SCOPE})
        self.assertFalse(self.state['pending'])
        self.imports(0)
