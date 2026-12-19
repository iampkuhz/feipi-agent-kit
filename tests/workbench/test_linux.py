"""用本地 Git 替身验证 Linux 发布、回滚和 Zsh 启动，不安装系统软件。"""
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


class LinuxTerminal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='kit linux ')
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.home = base/'home'
        self.home.mkdir()
        self.root = base/'kit'
        self.component = self.root/'components/linux'
        shutil.copytree(ROOT/'components/linux', self.component)
        self.entry = self.home/'.zshrc'
        self.state = self.home/'.local/state/feipi-workbench'
        self.runtime = self.home/'.local/share/feipi-workbench'
        self.package = self.runtime/'linux/dotfiles'
        self.record = self.state/'linux.json'
        # 只允许从临时目录下载。即使替身未命中，Git 也无法连接外部服务。
        env = dict(HOME=str(self.home), PATH=os.environ['PATH'], TERM='xterm-256color',
                   GIT_ALLOW_PROTOCOL='file', GIT_CONFIG_NOSYSTEM='1', LANG='C')
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.enterContext(patch.multiple(wb, HOME=self.home, STATE=self.state, RUNTIME=self.runtime, ROOT=self.root))
        self.enterContext(patch.object(sys, 'platform', 'linux'))
        self.dependencies = self.component/'bootstrap/ohmyzsh.sh'
        script = self.dependencies.read_text()
        # 四个仓库共用一份只含入口的本地提交，保留真实的 fetch、checkout 和来源核对。
        remote = base/'remote'
        remote.mkdir()
        entries = re.findall(r'^dependency (\S+) ([a-f0-9]{40}) \S+ (\S+)$', script, re.M)
        self.assertEqual(len(entries), 4)
        for _, _, entry in entries:
            (remote/entry).write_text('# 本地依赖\n')
        revision = self.commit(remote)
        for repo, sha, _ in entries:
            script = script.replace(sha, revision)
            subprocess.run(['git', 'config', '--global', '--add', f'url.{remote.as_uri()}.insteadOf',
                            f'https://github.com/{repo}.git'], check=True)
        self.dependencies.write_text(script)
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

    def test_login_reinstall_and_update(self):
        self.entry.write_text('旧配置\n')
        (self.home/'.env').write_text('FEIPI_FIXTURE=ok\nEDITOR=custom\n')
        (self.home/'.local/bin').mkdir(parents=True)
        (self.home/'.zsh_config').mkdir()
        (self.home/'.zsh_config/15-local.zsh').write_text('echo unexpected\n')
        wb.install('linux')
        self.assertEqual(self.entry.resolve(), self.package/'.zshrc')
        before = self.record.stat().st_mtime_ns
        wb.install('linux')
        self.assertEqual(before, self.record.stat().st_mtime_ns)
        backups = list(self.state.glob('linux-backup-*/.zshrc'))
        self.assertEqual([path.read_text() for path in backups], ['旧配置\n'])
        self.assertTrue(wb.linux_config_current(wb.mappings('linux')))
        new = self.component/'zsh/.zsh_config/80-test.zsh'
        new.write_text('export KIT_REFRESH=yes\n')
        self.assertFalse(wb.linux_config_current(wb.mappings('linux')))
        wb.install('linux')
        # 移开源码后仍从运行副本加载，且不执行 HOME 下其他同名目录中的模块。
        self.root.rename(self.root.with_name('moved'))
        command = ('print -r -- "$EDITOR $LANG $KIT_REFRESH $plugins"; '
                   'print -r -- "$path[1]"; printenv FEIPI_FIXTURE; bindkey "^I"')
        result = subprocess.run(['zsh', '-ic', command], cwd=self.home, capture_output=True, text=True, check=True)
        self.assertEqual(result.stderr, '')
        self.assertEqual(result.stdout.splitlines(), [
            'custom C yes git zsh-autosuggestions fast-syntax-highlighting',
            str(self.home/'.local/bin'), 'ok', '"^I" expand-or-complete-prefix'])
        self.assertEqual(subprocess.check_output(['zsh', '-c', 'echo "$FEIPI_FIXTURE"'], text=True), '\n')

    def test_preserve_unmanaged_links_and_local_changes(self):
        self.entry.symlink_to('other')
        with self.assertRaisesRegex(ValueError, '外部链接'):
            wb.install('linux')
        self.assertEqual(self.entry.readlink(), Path('other'))
        self.entry.unlink()
        wb.install('linux')
        self.entry.write_text('本机改动')
        with self.assertRaisesRegex(ValueError, '本机改动'):
            wb.install('linux')
        self.assertEqual(self.entry.read_text(), '本机改动')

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
            self.assertEqual([args.args[0][1].name for args in run.call_args_list], ['packages.sh', 'ohmyzsh.sh'])
            self.entry.unlink()
            self.assertEqual(wb.doctor('linux'), 1)
