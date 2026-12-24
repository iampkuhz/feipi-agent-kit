"""用本地 Git 替身验证 Linux 发布、回滚和 Zsh 启动，不安装系统软件。"""
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'scripts/workbench'))
import main as wb
sys.path.insert(0, str(ROOT/'components/linux/bootstrap'))
import releases


class ManagerUpgrade(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='kit releases ')))
        self.root = self.base/'.nvm'
        releases.publish(self.source('old'), self.root, 'nvm', 'v1.9.0')
        (self.root/'alias').mkdir()
        (self.root/'alias/default').write_text('24\n')

    def source(self, label):
        source = self.base/label
        source.mkdir()
        for part in releases.CODE['nvm']:
            (source/part).write_text('# '+label+'\n')
        return source

    def test_update_preserves_alias_and_skips_older_equal_or_unknown(self):
        def clone(args, **kwargs):
            if 'clone' in args:
                self.assertIn('v1.10.0', args)
                source = self.source('new')
                (source/'.git').mkdir()
                source.rename(args[-1])

        with patch.object(releases.subprocess, 'run', side_effect=clone) as command:
            releases.manager('nvm', 'v1.10.0', self.root, None)
            command.reset_mock()
            for tag in ('v1.9.0', 'v1.10.0', None):
                releases.manager('nvm', tag, self.root, None)
            command.assert_not_called()
        self.assertEqual((self.root/'nvm.sh').read_text(), '# new\n')
        self.assertEqual((self.root/'alias/default').read_text(), '24\n')

    def test_rollback_and_preserve_local_edits(self):
        before = releases.managed('nvm', self.root)
        with patch.object(releases, 'fingerprint', side_effect=['expected', 'bad']):
            with self.assertRaisesRegex(ValueError, '更新后校验失败'):
                releases.publish(self.source('bad'), self.root, 'nvm', 'v2.0.0')
        self.assertEqual(releases.managed('nvm', self.root), before)
        self.assertEqual((self.root/'nvm.sh').read_text(), '# old\n')
        (self.root/'nvm.sh').write_text('# user\n')
        with self.assertRaisesRegex(ValueError, '保留本机修改'):
            releases.manager('nvm', 'v2.0.0', self.root, None)
        self.assertEqual((self.root/'nvm.sh').read_text(), '# user\n')


class LinuxPackages(unittest.TestCase):
    def test_help_and_invalid_arguments_do_not_install(self):
        for component, option in [('mac', '--full'), ('linux', '--backup-and-replace')]:
            for flag in ('-h', '--h', '--help', '--backup'):
                result = subprocess.run([ROOT/'workbench', 'install', component, flag],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 2 if flag == '--backup' else 0, result.stderr)
                if not result.returncode:
                    self.assertIn(option, result.stdout)

    def test_alinux3_existing_tools_do_not_require_sudo_or_python311(self):
        with tempfile.TemporaryDirectory(prefix='kit alinux ') as directory:
            home = Path(directory)
            release = home/'os-release'
            release.write_text('ID=alinux\nVERSION_ID="3"\nPRETTY_NAME="Alibaba Cloud Linux 3 (Soaring Falcon)"\n')
            script = (ROOT/'components/linux/bootstrap/packages.sh').read_text()
            script = script.replace('/etc/os-release', '"$HOME/os-release"')
            script = script.replace('/etc/pki/tls/certs/ca-bundle.crt', '"$HOME/ca.crt"')
            (home/'ca.crt').write_text('fixture')
            for name in ('uname', 'python3', 'git', 'zsh', 'curl', 'tar', 'gzip', 'zip', 'unzip'):
                path = home/name
                path.write_text('#!/bin/bash\n' + ('echo Linux' if name == 'uname' else 'exit 1'))
                path.chmod(0o700)
            for mode in ('check', 'install'):
                result = subprocess.run(['/bin/bash', '-s', '--', mode], input=script, text=True, capture_output=True,
                                        env={'HOME': str(home), 'PATH': str(home)})
                self.assertEqual(result.returncode, 0, result.stderr)
            (home/'tar').unlink()
            result = subprocess.run(['/bin/bash', '-s', '--', 'check'], input=script, text=True, capture_output=True,
                                    env={'HOME': str(home), 'PATH': str(home)})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('缺少依赖：tar', result.stderr)
            release.write_text('ID=alinux\nVERSION_ID=2\n')
            result = subprocess.run(['/bin/bash', '-s', '--', 'check'], input=script, text=True, capture_output=True,
                                    env={'HOME': str(home), 'PATH': str(home)})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('暂不支持', result.stderr)


class LinuxTerminal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='kit linux ')
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.home = base/'home'
        self.home.mkdir()
        self.root = base/'kit'
        self.component = self.root/'components/linux'
        # 避免将本机忽略的模块复制进临时 Git 仓库后当成公开配置执行。
        source = ROOT/'components/linux'
        files = [source/'bootstrap/ohmyzsh.sh', source/'bootstrap/tools.sh', source/'bootstrap/releases.py',
                 *(src for src, _ in wb.mappings('linux').values())]
        for item in files:
            target = self.root/item.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
        self.entry = self.home/'.zshrc'
        self.state = self.home/'.local/state/feipi-workbench'
        self.runtime = self.home/'.local/share/feipi-workbench'
        self.package = self.runtime/'linux/dotfiles'
        self.record = self.state/'linux.json'
        # 只允许本地文件协议。即使替身未命中，Git 也无法连接外部服务。
        self.tools = base/'tools'
        self.tools.mkdir()
        (self.tools/'uname').write_text('#!/bin/bash\nif [[ $1 == -m ]]; then echo aarch64; else echo Linux; fi\n')
        (self.tools/'uname').chmod(0o700)
        for name in ('curl', 'zip', 'unzip', 'sha256sum', 'nvim', 'pyenv'):
            tool = self.tools/name
            tool.write_text('#!/bin/bash\n' + ('exit 1' if name == 'curl' else 'exit 0'))
            tool.chmod(0o700)
        for name in ('.nvm/nvm.sh', '.sdkman/bin/sdkman-init.sh', '.sdkman/var/candidates',
                     '.sdkman/var/platform', '.sdkman/src/sdkman-main.sh'):
            path = self.home/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('# 已安装\n')
        env = dict(HOME=str(self.home), PATH=str(self.tools)+os.pathsep+os.environ['PATH'], TERM='xterm-256color',
                   GIT_ALLOW_PROTOCOL='file', GIT_CONFIG_NOSYSTEM='1', LANG='C')
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.enterContext(patch.multiple(wb, HOME=self.home, STATE=self.state, RUNTIME=self.runtime, ROOT=self.root))
        self.enterContext(patch.object(sys, 'platform', 'linux'))
        self.enterContext(patch.object(sys, 'stdin', io.StringIO()))
        (self.component/'bootstrap/packages.sh').write_text('exit 0\n')
        self.dependencies = self.component/'bootstrap/ohmyzsh.sh'
        script = self.dependencies.read_text()
        # 四个仓库共用一份只含入口的本地提交，保留真实的 fetch、checkout 和来源核对。
        remote = base/'remote'
        remote.mkdir()
        entries = re.findall(r'^dependency (\S+) \S+ (\S+)$', script, re.M)
        self.assertEqual(len(entries), 4)
        for _, entry in entries:
            (remote/entry).write_text('# 本地依赖\n')
        self.remote = remote
        self.commit(remote)
        for repo, _ in entries:
            subprocess.run(['git', 'config', '--global', '--add', f'url.{remote.as_uri()}.insteadOf',
                            f'https://github.com/{repo}.git'], check=True)
        self.commit(self.root)

    @staticmethod
    def commit(root):
        def git(*args):
            return subprocess.check_output(['git', '-c', 'user.name=Kit', '-c', 'user.email=test@example.org',
                                            *args], cwd=root, text=True).strip()
        git('init', '-q')
        git('add', '.')
        git('commit', '-qm', 'fixture')
        return git('rev-parse', 'HEAD')

    def test_git_updates_only_on_install(self):
        wb.install('linux')
        plugin = self.home/'.local/share/feipi-workbench/linux/oh-my-zsh'
        (self.remote/'oh-my-zsh.sh').write_text('# 新提交\n')
        latest = self.commit(self.remote)
        subprocess.run(['bash', self.dependencies, 'check'], check=True)
        self.assertEqual((plugin/'oh-my-zsh.sh').read_text(), '# 本地依赖\n')
        wb.install('linux')
        self.assertEqual(subprocess.check_output(['git', '-C', plugin, 'rev-parse', 'refs/kit/installed'],
                                                text=True).strip(), latest)
        self.assertEqual((plugin/'oh-my-zsh.sh').read_text(), '# 新提交\n')
        (self.remote/'oh-my-zsh.sh').unlink()
        self.commit(self.remote)
        failed = subprocess.run(['bash', self.dependencies, 'install'], capture_output=True, text=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn('上游缺少启动文件', failed.stderr)
        self.assertEqual((plugin/'oh-my-zsh.sh').read_text(), '# 新提交\n')

    def test_login_reinstall_and_update(self):
        self.entry.write_text('旧配置\n')
        (self.home/'.env').write_text('POSTGRES_PASSWORD=hidden\nEDITOR=custom\n')
        (self.home/'.env.interactive').write_text('FEIPI_FIXTURE=ok\n')
        (self.home/'.env.shared').write_text('FEIPI_SHARED=yes\n')
        (self.home/'.zshenv').write_text('export FEIPI_ORIGINAL=preserved\n')
        (self.home/'.local/bin').mkdir(parents=True)
        (self.home/'.zsh_config').mkdir()
        (self.home/'.zsh_config/15-local.zsh').write_text('echo unexpected\n')
        wb.install('linux')
        self.assertEqual(self.entry.resolve(), self.package/'.zshrc')
        self.assertEqual((self.home/'.config/nvim/init.lua').resolve(), self.package/'init.lua')
        before = self.record.stat().st_mtime_ns
        wb.install('linux')
        self.assertEqual(before, self.record.stat().st_mtime_ns)
        backups = list(self.state.glob('linux-backup-*/.zshrc'))
        self.assertEqual([path.read_text() for path in backups], ['旧配置\n'])
        self.assertTrue(wb.linux_config_current(wb.mappings('linux')))
        new = self.component/'zsh/.interactive_zsh_config/80-test.zsh'
        new.write_text('export KIT_REFRESH=yes\n')
        self.assertFalse(wb.linux_config_current(wb.mappings('linux')))
        wb.install('linux')
        # 移开源码后仍从运行副本加载，且不执行 HOME 下其他同名目录中的模块。
        self.root.rename(self.root.with_name('moved'))
        command = ('print -r -- "$EDITOR $LANG $KIT_REFRESH $plugins"; '
                   '[[ "${path[(Ie)$HOME/.local/bin]}" != 0 && -z $POSTGRES_PASSWORD ]] || exit 3; '
                   'printenv FEIPI_FIXTURE; bindkey "^I"')
        # Ubuntu 的全局 zshrc 可能在加载用户配置前要求从终端确认补全目录。
        shell = ['zsh', '--no-globalrcs']
        result = subprocess.run([*shell, '-ic', command], cwd=self.home, capture_output=True, text=True, check=True)
        self.assertEqual(result.stderr, '')
        self.assertEqual(result.stdout.splitlines(), [
            'custom C yes git zsh-autosuggestions fast-syntax-highlighting',
            'ok', '"^I" expand-or-complete-prefix'])
        for mode in ('-c', '-lc'):
            result = subprocess.check_output([*shell, mode, 'print -r -- "$FEIPI_SHARED $FEIPI_ORIGINAL"; '
                                               '[[ -z $FEIPI_FIXTURE && -z $POSTGRES_PASSWORD ]]'], text=True)
            self.assertEqual(result, 'yes preserved\n')

    def test_preserve_unmanaged_links_and_local_changes(self):
        self.entry.symlink_to('other')
        with self.assertRaisesRegex(ValueError, '外部链接'):
            wb.install('linux')
        self.assertEqual(self.entry.readlink(), Path('other'))
        self.entry.unlink()
        wb.install('linux')
        self.entry.write_text('本机改动')
        with patch.object(wb, 'run') as run, self.assertRaisesRegex(ValueError, '本机改动') as error:
            wb.install('linux')
        run.assert_not_called()
        message = str(error.exception)
        self.assertIn('~/.zshrc → ', message)
        self.assertIn('git diff --no-index -- components/linux/zsh/.zshrc ', message)
        self.assertIn('./workbench install linux --backup-and-replace', message)
        self.assertEqual(self.entry.read_text(), '本机改动')

    def test_prompt_defaults_to_keep_then_backs_up_each_change_once(self):
        wb.install('linux')
        original = self.record.read_bytes()
        module = next((self.package/'.interactive_zsh_config').glob('*.zsh'))
        self.entry.write_text('# private value')
        module.write_bytes(b'old module')
        with patch.object(sys, 'stdin', io.StringIO('\nn\ny\n')), patch.object(sys, 'stderr', io.StringIO()):
            with patch.object(sys.stdin, 'isatty', return_value=True), patch.object(sys.stderr, 'isatty', return_value=True):
                with patch.object(wb, 'run'):
                    self.assertEqual(wb.doctor('linux'), 1)
                for _ in range(2):
                    with self.assertRaisesRegex(wb.LinuxConfigConflict, '取消安装'):
                        wb.install('linux')
                self.assertEqual(self.record.read_bytes(), original)
                self.assertEqual(self.entry.read_text(), '# private value')
                self.assertFalse(list(self.state.glob('linux-backup-*')))
                wb.install('linux')
                self.assertIn('[y/N]', sys.stderr.getvalue())
                self.assertNotIn('# private value', sys.stderr.getvalue())
        wb.install('linux')
        backup, = self.state.glob('linux-backup-*')
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)
        self.assertEqual((backup/'.zshrc').read_text(), '# private value')
        self.assertEqual((backup/module.relative_to(self.package)).read_bytes(), b'old module')
        self.assertTrue(wb.linux_config_current(wb.mappings('linux')))

    def test_explicit_backup_never_overwrites_unknown_or_later_edits(self):
        wb.install('linux')
        original = self.record.read_bytes()
        self.entry.write_text('# first edit')
        private = self.package/'extra'
        private.write_text('private')
        with self.assertRaisesRegex(wb.LinuxConfigConflict, 'extra'):
            wb.install_linux(backup_and_replace=True)
        self.assertEqual(private.read_text(), 'private')
        private.unlink()
        self.record.unlink()
        with self.assertRaisesRegex(wb.LinuxConfigConflict, 'linux.json'):
            wb.install_linux(backup_and_replace=True)
        self.record.write_bytes(original)
        self.assertEqual(self.entry.read_text(), '# first edit')
        with self.dependencies.open('a') as script:
            script.write('echo "# later edit" > "$HOME/.zshrc"\n')
        with self.assertRaisesRegex(wb.LinuxConfigConflict, '再次变化'):
            wb.install_linux(backup_and_replace=True)
        self.assertEqual(self.entry.read_text(), '# later edit\n')
        self.assertEqual(self.record.read_bytes(), original)
        self.assertFalse(list(self.state.glob('linux-backup-*')))

    def test_backup_and_publication_failures_keep_local_changes(self):
        wb.install('linux')
        original = self.record.read_bytes()
        self.entry.write_text('# local')
        for action in ('backup_linux_changes', 'receipt'):
            with patch.object(wb, action, side_effect=OSError), self.assertRaises(OSError):
                wb.install_linux(backup_and_replace=True)
            self.assertEqual(self.entry.read_text(), '# local')
            self.assertEqual(self.record.read_bytes(), original)
        backup, = self.state.glob('linux-backup-*/.zshrc')
        self.assertEqual(backup.read_text(), '# local')

    def test_preserve_editor_and_managers(self):
        config = self.home/'custom config'
        user_init = config/'nvim/init.vim'
        user_init.parent.mkdir(parents=True)
        user_init.write_text('set number\n')
        default = self.home/'.nvm/alias/default'
        default.parent.mkdir()
        default.write_text('lts/*\n')
        with patch.dict(os.environ, {'XDG_CONFIG_HOME': str(config)}):
            wb.install('linux')
            self.assertEqual(user_init.read_text(), 'set number\n')
            self.assertFalse((user_init.parent/'init.lua').is_symlink())
            self.assertEqual(default.read_text(), 'lts/*\n')
            self.assertTrue(wb.linux_config_current(wb.mappings('linux')))
            user_init.unlink()
            wb.install('linux')
            self.assertEqual((user_init.parent/'init.lua').resolve(), self.package/'init.lua')
            (self.package/'init.lua').write_text('-- 本地修改\n')
            with self.assertRaisesRegex(ValueError, '本机改动'):
                wb.install('linux')

    def test_incomplete_manager_does_not_overwrite_or_publish(self):
        (self.home/'.nvm/nvm.sh').unlink()
        versions = self.home/'.nvm/versions'
        versions.mkdir()
        with self.assertRaises(subprocess.CalledProcessError):
            wb.install('linux')
        self.assertTrue(versions.is_dir())
        self.assertFalse(self.entry.is_symlink())

    def test_cli_explains_failed_dependency_and_how_to_retry(self):
        self.entry.write_text('原配置')
        self.dependencies.write_text('exit 1\n')
        with patch.object(sys, 'argv', ['workbench', 'install', 'linux']), patch.object(sys, 'stderr', io.StringIO()):
            self.addCleanup(os.umask, os.umask(0o077))
            self.assertEqual(wb.main(), 1)
            self.assertIn('Zsh 插件准备失败', sys.stderr.getvalue())
            self.assertIn('./workbench install linux', sys.stderr.getvalue())
        self.assertEqual(self.entry.read_text(), '原配置')
        self.assertFalse(self.record.exists())

    def test_compiled_entry_is_preserved_and_reported(self):
        wb.install('linux')
        cache = self.home/'.zshrc.zwc'
        cache.write_bytes(b'old')
        with self.assertRaisesRegex(ValueError, 'zshrc.zwc'):
            wb.install('linux')
        with patch.object(wb, 'run'):
            self.assertEqual(wb.doctor('linux'), 1)
        self.assertEqual(cache.read_bytes(), b'old')

    def test_publish_checks_content_after_dependency_install(self):
        self.entry.write_text('# 原入口')
        with self.dependencies.open('a') as script:
            script.write('echo "if [[" > "$(dirname "$0")/../zsh/.zshrc"\n')
        with self.assertRaises(subprocess.CalledProcessError):
            wb.install('linux')
        self.assertEqual(self.entry.read_text(), '# 原入口')
        self.assertFalse(self.record.exists())

    def test_invalid_source_stops_before_dependency_update(self):
        (self.component/'zsh/.zshrc').write_text('if [[\n')
        with self.assertRaises(subprocess.CalledProcessError):
            wb.install('linux')
        self.assertFalse((self.runtime/'linux/oh-my-zsh').exists())

    def test_user_bin_precedes_editor_detection(self):
        editor = self.home/'.local/bin/nvim'
        editor.parent.mkdir(parents=True)
        editor.touch(mode=0o700)
        wb.install('linux')
        command = 'print -r -- "$EDITOR $VISUAL $aliases[vi] $aliases[vim]"'
        # 只给启动脚本提供 mkdir，避免宿主已有的 nvim 掩盖错误的探测顺序。
        tools = self.home/'tools'
        tools.mkdir()
        (tools/'mkdir').symlink_to(shutil.which('mkdir'))
        result = subprocess.check_output([shutil.which('zsh'), '--no-globalrcs', '-ic', command],
                                         env=dict(os.environ, PATH=str(tools)), text=True)
        self.assertEqual(result.strip(), 'nvim nvim nvim nvim')

    def test_default_doctor_continues_after_missing_zsh(self):
        self.state.mkdir(parents=True)
        (self.state/'services.json').write_text('{}')
        with patch.object(wb, 'run', side_effect=subprocess.CalledProcessError(1, 'packages.sh')), \
                patch.object(wb, 'differences', return_value=[]), patch.object(wb, 'services_ready') as services:
            self.assertEqual(wb.doctor(None), 1)
            services.assert_called_once_with()

    def test_missing_dependency_and_modified_checkout(self):
        wb.install('linux')
        plugin = self.runtime/'linux/oh-my-zsh/oh-my-zsh.sh'
        plugin.unlink()
        with self.assertRaises(subprocess.CalledProcessError):
            wb.run(['bash', self.dependencies, 'check'])
        plugin.write_text('本机改动')
        with self.assertRaises(subprocess.CalledProcessError):
            wb.install('linux')
        self.assertEqual(plugin.read_text(), '本机改动')

    def test_publication_failure_restores_entry_and_previous_install(self):
        self.entry.write_text('原始配置')
        with patch.object(wb, 'receipt', side_effect=OSError), self.assertRaises(OSError):
            wb.install('linux')
        self.assertFalse(self.entry.is_symlink())
        self.assertEqual(self.entry.read_text(), '原始配置')
        self.assertFalse(self.package.exists())
        self.assertFalse((self.home/'.config/nvim/init.lua').is_symlink())
        wb.install('linux')
        previous = self.record.read_bytes()
        old = self.entry.read_bytes()
        (self.component/'zsh/.zshrc').write_text('# 新版本\n')
        with patch.object(wb, 'receipt', side_effect=OSError), self.assertRaises(OSError):
            wb.install('linux')
        self.assertEqual(self.entry.read_bytes(), old)
        self.assertEqual(self.record.read_bytes(), previous)
        self.assertEqual(self.entry.resolve(), self.package/'.zshrc')

    def test_default_doctor_checks_only_installed_components_and_linux(self):
        wb.install('linux')
        with patch.object(wb, 'run') as run:
            self.assertEqual(wb.doctor(None), 0)
            self.assertEqual([args.args[0][1].name for args in run.call_args_list],
                             ['packages.sh', 'ohmyzsh.sh', 'tools.sh'])
            self.entry.unlink()
            run.reset_mock()
            self.assertEqual(wb.doctor('linux'), 1)
            run.assert_any_call(['bash', self.dependencies, 'check'])
