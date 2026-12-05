"""检查干净 checkout 的个人配置与仓库入口校验边界。"""

from contextlib import redirect_stdout
import io
from pathlib import Path
from runpy import run_path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
check_paths = run_path(str(ROOT/'scripts/harness/validate_manifest.py'))['check_referenced_paths_exist']


class ManifestPaths(unittest.TestCase):
    def test_optional_personal_config_is_neither_required_nor_created(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()) as output:
            config = 'private/settings.json'
            self.assertTrue(check_paths(directory, [('local_config', config)]))
            self.assertFalse((Path(directory)/config).exists())
            self.assertIn('[INFO]', output.getvalue())

    def test_missing_checkout_entrypoint_still_fails(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()) as output:
            self.assertFalse(check_paths(directory, [('entrypoint', 'docs/start.md')]))
            self.assertIn('[FAIL]', output.getvalue())
