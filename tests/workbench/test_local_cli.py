"""通过工作台真实入口验证版本解析、失败回滚和用户级作用域。"""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/workbench'))
import bdpan
import local_cli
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


class LifeCli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='kit life ')
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.link = self.home / '.local/bin/bdpan'
        self.runtime = self.home / '.local/share/feipi-workbench'
        self.downloads = self.home / 'downloads'
        self.fixture = self.home / 'installer'
        self.fixture.write_text('''#!/bin/sh
set -eu
test "$1" = -dir && test "$2" = "$HOME/.local/bin" && test "$3" = -yes
test "$TMPDIR" = "$HOME"
test -z "${BDPAN_PRIVATE_TEST:-}"
echo changed > "$HOME/.profile"
version=3.9.0
if [ "$#" -gt 3 ]; then
  test "$4" = -version
  version="$5"
fi
cat > "$2/bdpan" <<EOF
#!/bin/sh
test "\\$*" = "version --json --no-check-update" || exit 7
touch "\\$HOME/.version-probe" || exit 8
echo '{"version":"$version"}'
EOF
''')
        self.checksum = hashlib.sha256(self.fixture.read_bytes()).hexdigest()
        curl = self.home / 'curl'
        curl.write_text('''#!/bin/sh
set -eu
while [ "$1" != --output ]; do shift; done
echo "$3" >> "$HOME/downloads"
cp "$HOME/installer" "$2"
''')
        curl.chmod(0o700)
        (self.home / '.profile').write_text('用户配置')
        env = patch.dict(os.environ, HOME=str(self.home), BDPAN_PRIVATE_TEST='private',
                         PATH=os.pathsep.join([str(self.home), str(self.link.parent), os.environ['PATH']]))
        env.start()
        self.addCleanup(env.stop)

    def test_explicit_selection_required(self):
        for args in [('install',), ('upgrade',), ('install', '--group', 'all'),
                     ('install', '--g', 'life'), ('install', 'opencli', '--group', 'life'),
                     ('upgrade', '--group', 'life', '3.9.0'), ('doctor', 'bdpan'),
                     ('install', 'bdpan', '3.8.4'), ('install', 'bdpan', '3.x')]:
            with self.subTest(args=args):
                result = subprocess.run([ROOT/'workbench', args[0], 'cli', *args[1:]],
                                        capture_output=True, text=True, timeout=15)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.link.is_symlink() or self.link.exists() or self.downloads.exists())

    def test_group_and_named_entry_check_installer_before_running(self):
        for args in [('install', '--group', 'life'), ('upgrade', 'bdpan')]:
            result = subprocess.run([ROOT/'workbench', args[0], 'cli', *args[1:]],
                                    capture_output=True, text=True, timeout=15)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('SHA-256', result.stderr)
            self.assertFalse(self.link.is_symlink())
        self.assertEqual(self.downloads.read_text().splitlines(),
                         [f'{bdpan.INSTALLER}/bdpan-installer-{bdpan.platform_key()}'] * 2)
        self.assertFalse((self.runtime / 'cli/opencli').exists())

    def test_install_upgrade_recover(self):
        with patch.dict(bdpan.CHECKSUMS, {bdpan.platform_key(): self.checksum}), patch('builtins.print'):
            local_cli.manage_group(self.runtime, 'install', 'life')
            first = self.link.resolve(strict=True)
            local_cli.manage(self.runtime, 'install', 'bdpan', '3.9.0')
            local_cli.manage(self.runtime, 'doctor', 'bdpan')
            self.assertEqual(len(self.downloads.read_text().splitlines()), 1)
            local_cli.manage_group(self.runtime, 'upgrade', 'life')
            self.assertEqual(self.link.resolve(), first)
            local_cli.manage(self.runtime, 'upgrade', 'bdpan', '3.10.0')
            second = self.link.resolve(strict=True)
            self.assertNotEqual(first, second)
            self.assertEqual(bdpan.version_of(self.link), '3.10.0')
            self.fixture.write_text(self.fixture.read_text().replace('version="$5"', 'version=3.9.0'))
            with patch.dict(bdpan.CHECKSUMS, {bdpan.platform_key(): hashlib.sha256(self.fixture.read_bytes()).hexdigest()}):
                with self.assertRaisesRegex(ValueError, '候选版本'):
                    local_cli.manage(self.runtime, 'upgrade', 'bdpan', '3.11.0')
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                local_cli.manage(self.runtime, 'upgrade', 'bdpan')
            self.assertEqual(self.link.resolve(), second)
            self.assertEqual({p for p in second.parent.parent.iterdir() if p.is_dir()}, {first.parent, second.parent})
            self.assertEqual((self.home / '.profile').read_text(), '用户配置')
            self.assertFalse((self.home / '.version-probe').exists())
            self.assertEqual([p.name for p in second.parent.iterdir()], ['bdpan'])

    def test_preserve_foreign_entry(self):
        self.link.parent.mkdir(parents=True)
        self.link.write_text('其他渠道')
        with self.assertRaisesRegex(ValueError, '非工作台入口'):
            local_cli.manage_group(self.runtime, 'install', 'life')
        self.assertEqual(self.link.read_text(), '其他渠道')
        self.assertFalse(self.downloads.exists())

    def test_life_skill_install_and_diagnosis(self):
        # 独立 checkout 不继承开发机的项目级 Skill 和回执。
        repo = self.home/'kit'
        name = 'feipi-baidupan-retrieve-files'
        source = Path('skills/life')/name
        for directory in (source, Path('skills/agent/skills/feipi-skill-govern/scripts')):
            shutil.copytree(ROOT/directory, repo/directory, symlinks=True)
        for file in ('workbench', 'tools/runtime/service_health.py', 'scripts/install_skills.sh',
                     'scripts/package_skill.py', 'scripts/harness/validate_registry.py',
                     'assets/skill-icons/cloud-download.png', 'assets/skill-icons/catalog.json',
                     *(p.relative_to(ROOT) for p in (ROOT/'scripts/workbench').glob('*.py'))):
            (repo/file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT/file, repo/file)
        (repo/'skills/registry.yaml').write_text(f'skills:\n  - {source}\n')
        for args in (['init', '-q'], ['add', '.'], ['-c', 'user.name=Kit', '-c', 'user.email=kit@example.org',
                                                 'commit', '-qm', 'fixture']):
            subprocess.run(['git', *args], cwd=repo, check=True)
        codex = self.home/'codex home'
        env = dict(os.environ, CODEX_HOME=str(codex), OPENCLAW_HOME=str(self.home/'claw'))
        entry = codex/'skills'/name

        def run(*args, ok=True):
            result = subprocess.run([repo/'workbench', *args], cwd=repo, env=env,
                                    text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
            return result.stdout + result.stderr

        install = ('install', 'skills', '--agent', 'codex')
        run(*install)
        run('doctor', 'skills')
        run(*install, '--group', 'life', '--skill', name, ok=False)
        self.assertFalse(self.downloads.exists() or entry.exists())
        self.assertIn('SHA-256', run(*install, '--group', 'life', ok=False))
        self.assertFalse(entry.exists())
        cli = repo/'scripts/workbench/bdpan.py'
        cli.write_text(cli.read_text().replace(bdpan.CHECKSUMS[bdpan.platform_key()], self.checksum))
        run(*install, '--skill', name)
        self.assertTrue((entry/'scripts/pan.py').is_file())
        self.assertFalse((entry/'tests').exists() or (entry/'maintenance').exists() or (entry/'evals').exists())
        self.assertFalse((entry/'assets/cloud-download.png').is_symlink())
        run('install', 'skills', '--agent', 'cursor', '--group', 'life')
        self.assertTrue((self.home/'.cursor/skills'/name/'SKILL.md').is_file())
        self.assertIn('3.9.0', run('doctor', 'skills'))
        original = (entry/'SKILL.md').stat().st_ino
        run(*install)
        self.assertEqual(original, (entry/'SKILL.md').stat().st_ino)
        self.assertEqual(len(self.downloads.read_text().splitlines()), 2)
        shutil.rmtree(entry)
        self.assertIn('codex/'+name, run('doctor', 'skills', ok=False))
        self.link.resolve().write_text('#!/bin/sh\necho \'{"version":"3.8.0"}\'\n')
        self.assertIn('3.9.0', run(*install, '--skill', name, ok=False))
        self.link.unlink()
        self.link.write_text('个人入口')
        self.assertIn('非工作台入口', run(*install, '--group', 'life', ok=False))
        self.assertEqual(self.link.read_text(), '个人入口')
        self.assertFalse(entry.exists())

    def test_platforms(self):
        for system, arch, key in [('Darwin', 'arm64', 'darwin-arm64'), ('Linux', 'aarch64', 'linux-arm64'),
                                  ('Darwin', 'x86_64', 'darwin-amd64'), ('Linux', 'amd64', 'linux-amd64')]:
            with patch('platform.system', return_value=system), patch('platform.machine', return_value=arch):
                self.assertEqual(bdpan.platform_key(), key)
        with patch('platform.machine', return_value='unsupported'), self.assertRaisesRegex(ValueError, '暂不支持'):
            bdpan.platform_key()
