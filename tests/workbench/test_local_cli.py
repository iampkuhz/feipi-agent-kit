"""通过工作台真实入口验证版本解析、失败回滚和用户级作用域。"""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/workbench'))
from local_cli import select_version


class LocalCli(unittest.TestCase):
    def test_stable_semver(self):
        versions = ['2.1.9', '2.1.12', '2.10.0', '3.0.0-beta.2', '2.1.0', '1.0.2']
        for spec, expected in {'latest': '2.10.0', '2.x': '2.10.0', '2.1.*': '2.1.12',
                               '2.1.0': '2.1.0', '*': '2.10.0'}.items():
            self.assertEqual(select_version(versions, spec), expected)
        for spec in ('2.01.0', '3.x', '2.1.*.1', '2..x', '--global', '2.1.10'):
            with self.assertRaises(ValueError):
                select_version(versions, spec)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        home = self.root / 'home alias'
        home.symlink_to(self.root)
        self.link = home / '.local/bin/opencli'
        self.env = dict(os.environ, HOME=str(home), PATH=os.pathsep.join(
            [str(self.link.parent), str(self.root), os.environ['PATH']]))
        for name, text in [('node', 'exec /bin/sh "$@"'), ('npm', """
if [ "$1" = view ]; then
  test "$2" = @jackwener/opencli
  echo '["2.0.1","2.1.0","2.2.0","2.3.0-beta"]'
  exit
fi
test "$1" = install && test "$2" = --prefix
mkdir -p "$3/node_modules/.bin"
for arg do last="$arg"; done
echo "$last" >> "$HOME/installs"
test -z "${FAIL_INSTALL:-}" || exit 8
echo "echo ${BAD_VERSION:-${last##*@}}" > "$3/node_modules/.bin/opencli"
""")]:
            (self.root / name).write_text('#!/bin/sh\nset -eu\n' + text + '\n')
            (self.root / name).chmod(0o700)

    def command(self, action, *args, success=True, **env):
        result = subprocess.run([ROOT / 'workbench', action, 'cli', 'opencli', *args],
                                env=dict(self.env, **env), capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, success, result)
        return result.stdout

    def test_install_upgrade_recover(self):
        self.command('install', '2.0.1')
        original = self.link.resolve()
        self.command('install', '2.0.*')
        self.assertEqual(self.link.resolve(), original)
        self.assertEqual((self.root / 'installs').read_text(), '@jackwener/opencli@2.0.1\n')
        for version, env in [('3.x', {}), ('2.x', {'FAIL_INSTALL': '1'}), ('2.1.0', {'BAD_VERSION': '1.0.0'})]:
            self.command('upgrade', version, success=False, **env)
            self.assertEqual(self.link.resolve(), original)
            self.assertIn('2.0.1', self.command('doctor'))
        self.command('upgrade', '2.1.*')
        self.assertIn('2.1.0', self.command('doctor'))
        self.command('install')
        self.assertIn('2.2.0', self.command('doctor'))

    def test_foreign_entry_preserved(self):
        self.link.parent.mkdir(parents=True)
        self.link.write_text('用户原件')
        self.command('install', success=False)
        self.assertEqual(self.link.read_text(), '用户原件')
