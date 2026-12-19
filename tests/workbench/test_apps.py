"""隔离验证批量桌面安装的权限与清单边界。"""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class Applications(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='feipi app boundary ')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.bin = self.base/'bin'
        self.bin.mkdir()
        self.log = self.base/'calls'
        self.entry = self.base/'apps.sh'
        omlx = self.base/'omlx keg'
        source = (ROOT/'components/mac/bootstrap/apps.sh').read_text()
        # 若将来重新引入系统 sudo，也必须走替身并立即报错。
        self.entry.write_text(source.replace('/usr/bin/sudo', 'sudo'))
        for name, body in {
            'uname': 'echo Darwin', 'id': 'echo "${TEST_UID:-501}"',
            'brew': '''echo "$*" >> "$TEST_LOG"
test "$HOMEBREW_NO_SUDO" = 1 || exit 97
if [ "$1" = --prefix ]; then
  test "$2" = jundot/omlx/omlx || exit 96
  echo "$HOME/omlx keg"
  exit 0
fi
case "$2" in
  check) test -f "$HOME/installed" || exit "${TEST_BREW_STATUS:-0}" ;;
  install) test "${TEST_INSTALL_STATUS:-0}" = 0 && touch "$HOME/installed" ;;
  list) echo karabiner-elements ;;
esac''',
            'sudo': 'echo "sudo $*" >> "$TEST_LOG"; exit 98',
        }.items():
            target = self.bin/name
            target.write_text('#!/bin/sh\n'+body+'\n')
            target.chmod(0o755)
        for relative, body in {
            'bin/omlx': 'test "$1" = --version && echo 0.8.0',
            'libexec/bin/python': 'test "$*" = "-B -" || exit 95\ncat >/dev/null\nexit "${TEST_KERNEL_STATUS:-0}"',
        }.items():
            target = omlx/relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('#!/bin/sh\n'+body+'\n')
            target.chmod(0o755)
        self.env = {'HOME': str(self.base), 'PATH': str(self.bin)+':/usr/bin:/bin',
                    'TEST_LOG': str(self.log), 'LC_ALL': 'C'}

    def cli(self, mode, **values):
        return subprocess.run(['/bin/bash', str(self.entry), mode], stdin=subprocess.DEVNULL,
                              env=dict(self.env, **values), capture_output=True, text=True, timeout=10)

    def test_root_is_rejected_without_calling_brew(self):
        result = self.cli('install', TEST_UID='0')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.log.exists())

    def test_check_never_installs_missing_applications(self):
        result = self.cli('check', TEST_BREW_STATUS='1')
        self.assertEqual(result.returncode, 1)
        calls = self.log.read_text().splitlines()
        self.assertEqual(len(calls), 1)
        self.assertIn('bundle check --no-upgrade --verbose --file', calls[0])

    def test_completed_install_verifies_omlx_without_launching_it(self):
        result = self.cli('install')
        self.assertEqual(result.returncode, 0, result.stderr)
        install, check, prefix, admin_list = self.log.read_text().splitlines()
        self.assertIn("bundle install --verbose", install)
        self.assertTrue(check.startswith('bundle check '))
        self.assertEqual(prefix, '--prefix jundot/omlx/omlx')
        self.assertTrue(admin_list.startswith('bundle list --cask --file'))
        self.assertTrue(admin_list.endswith('/Brewfile.apps.admin'))
        self.assertIn('oMLX 0.8.0', result.stdout)

    def test_missing_apps_install_without_sudo_and_admin_packages_are_only_listed(self):
        result = self.cli('install', TEST_BREW_STATUS='1', HOMEBREW_NO_SUDO='0')
        self.assertEqual(result.returncode, 0, result.stderr)
        install, final_check, prefix, admin_list = self.log.read_text().splitlines()
        self.assertTrue(install.startswith('bundle install --verbose --file'))
        self.assertTrue(install.endswith('/Brewfile.apps'))
        self.assertTrue(final_check.startswith('bundle check '))
        self.assertEqual(prefix, '--prefix jundot/omlx/omlx')
        self.assertTrue(admin_list.startswith('bundle list --cask --file'))
        self.assertTrue(admin_list.endswith('/Brewfile.apps.admin'))
        self.assertIn('open "$(brew --caskroom sogouinput)"', result.stdout)

    def test_unavailable_kernel_reports_failure_even_when_bundle_is_satisfied(self):
        result = self.cli('install', TEST_KERNEL_STATUS='1')
        self.assertEqual(result.returncode, 1)
        self.assertIn('brew reinstall jundot/omlx/omlx --with-custom-kernel', result.stderr)
        _, check, prefix = self.log.read_text().splitlines()
        self.assertTrue(check.startswith('bundle check '))
        self.assertEqual(prefix, '--prefix jundot/omlx/omlx')

    def test_failed_install_does_not_retry_with_sudo(self):
        result = self.cli('install', TEST_BREW_STATUS='1', TEST_INSTALL_STATUS='1')
        self.assertEqual(result.returncode, 1)
        install, = self.log.read_text().splitlines()
        self.assertTrue(install.startswith('bundle install '))


class DesktopReleases(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='kit desktop ')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.log = self.base/'calls'
        self.apps = self.base/'Applications'
        self.apps.mkdir()
        self.target = self.apps/'FlClash for oixCloud.app'
        bootstrap = self.base/'bootstrap'
        bootstrap.mkdir()
        (self.base/'config').symlink_to(ROOT/'components/mac/config')
        self.entry = bootstrap/'desktop-extras.sh'
        source = (ROOT/'components/mac/bootstrap/desktop-extras.sh').read_text()
        self.entry.write_text(source.replace('/Applications', '$HOME/Applications')
                              .replace('/usr/libexec/PlistBuddy', 'PlistBuddy'))
        for name, body in {
            'uname': 'if [ "$1" = -s ]; then echo Darwin; else echo arm64; fi',
            'id': 'echo 501', 'sw_vers': 'echo 26.0',
            'curl': '''echo "$*" >> "$HOME/calls"
while [ "$1" != -o ]; do shift; done
case "$2" in
  *.json) cp "$HOME/release.json" "$2" ;;
  *.dmg) printf %s "$VERSION" > "$2" ;;
esac''',
            'hdiutil': '''if [ "$1" = attach ]; then
  app="$6/FlClash for oixCloud.app"
  mkdir -p "$app/Contents"
  cp "$7" "$app/Contents/Info.plist"
fi''',
            'PlistBuddy': '''case "$2" in
  Print:CFBundleIdentifier) echo com.oixcloud.clash ;;
  Print:CFBundleShortVersionString) cat "$3" ;;
esac''',
            'codesign': 'exit "${SIGN_STATUS:-0}"',
            'ditto': 'cp -R "$1" "$2"',
            'xattr': '''case "$1" in
  -w) echo "$3" > "$4/source" ;;
  -p) cat "$3/source" ;;
esac''',
        }.items():
            tool = bootstrap/name
            tool.write_text('#!/bin/sh\nset -eu\n'+body+'\n')
            tool.chmod(0o755)
        if sys.platform != 'darwin':
            tool = bootstrap/'plutil'
            tool.write_text(f'''#!{sys.executable}
import json, sys
with open(sys.argv[-1]) as f:
    value = json.load(f)
for key in sys.argv[2].split('.'):
    value = value[int(key)] if isinstance(value, list) else value[key]
print(len(value) if isinstance(value, list) else value)
''')
            tool.chmod(0o755)

    def cli(self, version, action='install', digest=None, sign_status='0'):
        digest = digest or hashlib.sha256(version.encode()).hexdigest()
        (self.base/'release.json').write_text(json.dumps({
            'tag_name': 'v'+version,
            'assets': [{'name': 'flclash-macos-amd64.dmg'}, {
                'name': 'flclash-macos-arm64.dmg', 'digest': 'sha256:'+digest}],
        }))
        env = {'HOME': str(self.base), 'TMPDIR': str(self.base), 'VERSION': version,
               'PATH': str(self.entry.parent)+':/usr/bin:/bin', 'SIGN_STATUS': sign_status}
        return subprocess.run(['/bin/bash', str(self.entry), action, 'flclash'], env=env,
                              capture_output=True, text=True, timeout=10)

    def test_upgrade_preserves_other_sources_and_checks_without_network(self):
        for version in ['1.9.0', '1.10.0', '1.10.0', '1.9.1']:
            result = self.cli(version)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.target/'Contents/Info.plist').read_text(), '1.10.0')
        self.assertEqual(self.log.read_text().count('download.dmg'), 2)
        self.log.unlink()
        self.assertEqual(self.cli('2.0.0', 'check').returncode, 0)
        (self.target/'source').unlink()
        self.assertEqual(self.cli('2.0.0').returncode, 0)
        self.assertFalse(self.log.exists())

    def test_invalid_digest_or_signature_never_publishes(self):
        self.assertNotEqual(self.cli('1.0.0', sign_status='1').returncode, 0)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.cli('1.0.0').returncode, 0)
        self.assertNotEqual(self.cli('2.0.0', digest='0'*64).returncode, 0)
        self.assertEqual((self.target/'Contents/Info.plist').read_text(), '1.0.0')


if __name__ == '__main__':
    unittest.main()
