"""同版发布以脱敏包演练。线上独有文件、写前漂移及回读差异均停止发布。"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.cli import CommandError
from lib.plan import Change
from lib.skills import PLATFORM, VERSION_PATH, apply_skills, manifest, package_contents, plan_skill


class Workspace:
    workspace = 'workspace'
    server = 'example.invalid'

    def __init__(self):
        self.row = dict(id='skill', name=PLATFORM, workspace_id=self.workspace, updated_at='same')
        self.files = {'SKILL.md': f'---\nname: {PLATFORM}\n---\n入口',
                      VERSION_PATH: 'version: 16\n', 'scripts/read.py': 'old'}
        self.imports = 0
        self.corrupt = False

    def __call__(self, *args):
        if args == ('skill', 'list'):
            return [self.row]
        if args == ('skill', 'get', 'skill', '--with-content'):
            return dict(self.row, content=self.files['SKILL.md'],
                        files=[dict(path=k, content=v) for k, v in self.files.items() if k != 'SKILL.md'])
        if args[:3] == ('skill', 'import', '--file') and args[4:] == ('--on-conflict', 'overwrite'):
            self.imports += 1
            with ZipFile(args[3]) as archive:
                self.files = {key: archive.read(key).decode() for key in archive.namelist()}
            if self.corrupt:
                self.files['SKILL.md'] += ' drift'
            return self.row
        raise AssertionError(args)


class PlatformManifest(unittest.TestCase):
    def setUp(self):
        self.cloud = Workspace()
        self.local = dict(self.cloud.files)
        self.local.update({'scripts/read.py': 'new', 'scripts/extra.py': 'added'})
        self.sources = {PLATFORM: Path(PLATFORM)}
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.receipt = Path(tmp.name) / 'saved.json'
        self.enterContext(patch('lib.skills.stage_skill', return_value=self.local))

    def plan(self, explicit=False, receipt=None):
        change = Change(PLATFORM, PLATFORM, 16)
        previous = {PLATFORM: receipt} if receipt else {}
        plan_skill(self.cloud, [self.cloud.row], change, self.sources[PLATFORM],
                   dict(skills=previous, pending={}), explicit)
        return change

    def apply(self, change):
        change.selected = True
        state = dict(skills={}, pending={})
        apply_skills(self.cloud, {PLATFORM: change}, self.sources, self.receipt, state)
        return state['skills'][PLATFORM]

    def test_default_exposes_same_version_delta_even_with_prior_receipt(self):
        receipt = dict(self.cloud.row, version=16, manifest=manifest(self.cloud.files))
        plan = self.plan(receipt=receipt)
        self.assertEqual(plan.action, '受阻')
        self.assertIn('差异 2 项', plan.reason)
        self.assertIn('./workbench multica apply', plan.reason)
        self.assertEqual(self.cloud.imports, 0)
        plan = self.plan(explicit=True)
        self.assertEqual(plan.action, '升级')
        saved = self.apply(plan)
        self.assertEqual(self.cloud.imports, 1)
        self.assertEqual(saved['manifest'], manifest(self.local))
        self.assertEqual(self.plan(receipt=saved).action, '跳过')
        self.assertEqual(self.plan(explicit=True).action, '跳过')

    def test_cannot_drop_remote_files_even_on_version_upgrade(self):
        self.cloud.files['scripts/elsewhere.py'] = 'keep'
        for version in (16, 15):
            self.cloud.files[VERSION_PATH] = f'version: {version}\n'
            with self.subTest(version=version), self.assertRaisesRegex(CommandError, '独有文件'):
                self.plan(explicit=True)
        self.assertEqual(self.cloud.imports, 0)

    def test_either_manifest_drifting_after_confirmation_prevents_import(self):
        for files in (self.local, self.cloud.files):
            plan = self.plan(explicit=True)
            with patch.dict(files, {'SKILL.md': files['SKILL.md'] + ' edited'}), self.assertRaisesRegex(CommandError, '重新预览'):
                self.apply(plan)
        self.assertEqual(self.cloud.imports, 0)
        self.assertFalse(self.receipt.exists())

    def test_same_version_readback_mismatch_stops_without_success_receipt(self):
        self.cloud.corrupt = True
        with self.assertRaisesRegex(CommandError, '回读清单'):
            self.apply(self.plan(explicit=True))
        self.assertEqual(self.cloud.imports, 1)
        saved = json.loads(self.receipt.read_text())
        self.assertFalse(saved['skills'])
        self.assertEqual(saved['pending'][PLATFORM], dict(id='skill', target=manifest(self.local)))

    def test_ambiguous_manifest_cannot_be_used(self):
        for path in ('SKILL.md', VERSION_PATH):
            remote = self.cloud('skill', 'get', 'skill', '--with-content')
            remote['files'].append(dict(path=path, content='duplicate'))
            with self.assertRaises(CommandError):
                package_contents(remote)
