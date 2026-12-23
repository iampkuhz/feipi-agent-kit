"""用临时用户和可执行工具验证真实 Zsh 启动行为，不读取本机配置。"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT/'components/zsh'


class ShellEnvironment(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='中文 kit zsh ')
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name).resolve()
        shutil.copytree(SHARED, self.home, dirs_exist_ok=True)
        self.env = dict(PATH=os.defpath, HOME=str(self.home), TERM='dumb',
                        SDKMAN_DIR=str(self.home/'.sdkman'), TMPDIR=str(self.home), LANG='C')
        self.zsh = shutil.which('zsh')
        self.assertTrue(self.zsh, '需要安装 Zsh')
        self.write('.sdkman/bin/sdkman-init.sh', 'sdk() { print "sdk $*"; }\n')

    def write(self, name, data):
        file = self.home/name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(data)
        return file

    def tool(self, name, output):
        file = self.write(name, '#!/bin/sh\nprintf "%s\\n" "'+output+'"\n')
        file.chmod(0o700)
        return str(file)

    def shell(self, program, mode='-c', **extra):
        result = subprocess.run([self.zsh, mode, program], env=dict(self.env, **extra), cwd=self.home,
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
        self.assertEqual((result.returncode, result.stderr), (0, ''), result.stdout)
        return result.stdout

    def test_settings_and_client_access(self):
        self.write('.env', 'CODEX_HOME=$HOME/.codex\nexport NO_PROXY=localhost\nLITELLM_BASE_URL="http://localhost:4000/v1"\n'
                   'LITELLM_LOCAL_API_KEY=client\nLITELLM_MASTER_KEY=admin\n'
                   'POSTGRES_PASSWORD=hidden\ntouch executed\nAGENT_VIDEO_PROXY_PORT=$(touch executed)\n')
        self.write('.env.shared', 'ZDOTDIR=/bad\nPATH=/bad\nexport TEST_VISIBLE="hello world"\nNO_PROXY=shared\n'
                   'PYENV_ROOT="${HOME}/py env"\nCARGO_HOME=$HOME/cargo\nTEST_LAST=ok')
        self.write('.env.interactive', 'TEST_UI=interactive\n')
        check = ('[[ $CODEX_HOME == "$HOME/.codex" && ${ZDOTDIR:-} != /bad ]] || exit 4; '
                 '[[ $TEST_VISIBLE == "hello world" && $TEST_LAST == ok && $CARGO_HOME == "$HOME/cargo" '
                 '&& $PYENV_ROOT == "$HOME/py env" && $LITELLM_BASE_URL == http://localhost:4000/v1 '
                 '&& ! -e executed && -z $AGENT_VIDEO_PROXY_PORT && -z $POSTGRES_PASSWORD '
                 '&& -z $TEST_UI && -z $LITELLM_MASTER_KEY ]] || exit 2; '
                 'print -r -- "$NO_PROXY|$LITELLM_LOCAL_API_KEY"')
        for mode in ('-c', '-lc'):
            self.assertEqual(self.shell(check, mode), 'shared|\n')
            self.assertEqual(self.shell(check, mode, CODEX_THREAD_ID='test', NO_PROXY=''), '|client\n')
            self.assertEqual(self.shell(check, mode, CLAUDECODE='1', NO_PROXY='parent'), 'parent|client\n')
        self.assertFalse((self.home/'executed').exists())

    def test_noninteractive_children_and_idempotence(self):
        for candidate, tool in [('java', 'java'), ('java', 'javac'), ('maven', 'mvn'),
                                ('gradle', 'gradle'), ('kotlin', 'kotlinc')]:
            self.tool('.sdkman/candidates/'+candidate+'/current/bin/'+tool, tool+'-ok')
        self.write('.nvm/alias/default', 'lts/*\n')
        self.write('.nvm/alias/lts/*', 'lts/test\n')
        self.write('.nvm/alias/lts/test', '24.1.0\n')
        self.tool('.nvm/versions/node/v24.1.0/bin/node', 'node-ok')
        self.tool('.pyenv/shims/python', 'python-ok')
        self.tool('.rbenv/shims/ruby', 'ruby-ok')
        self.tool('.cargo/bin/cargo', 'cargo-ok')
        self.tool('go/bin/go-tool', 'go-tool-ok')
        self.write('probe.py', '''import os, subprocess
for name in "java javac mvn gradle kotlinc node python ruby cargo go-tool".split():
    assert subprocess.check_output([name]).strip().decode()==name+"-ok", name
assert os.environ["JAVA_HOME"].endswith("/java/current")
assert subprocess.check_output(["/bin/sh", "-c", "java"]).strip()==b"java-ok"
''')
        for mode in ('-c', '-lc', '-ic', '-lic'):
            with self.subTest(mode=mode):
                self.assertEqual(self.shell('before=$PATH; source "$HOME/.zshenv"; '
                                            '[[ $before == $PATH ]] || exit 3; '
                                            '"$PROBE" -IB probe.py', mode, PROBE=sys.executable), '')

    def test_active_project_and_agent_tools_win(self):
        self.tool('.nvm/versions/node/v24.1.0/bin/node', 'default')
        self.write('.nvm/alias/default', 'v24.1.0')
        self.tool('.sdkman/candidates/java/current/bin/java', 'default')
        self.tool('.pyenv/shims/python', 'default')
        for tool in ['java', 'python', 'node']:
            self.tool('project/bin/'+tool, 'active')
        self.tool('agent/tool', 'agent')
        self.tool('.local/bin/tool', 'fallback')
        selected = str(self.home/'project')
        for mode in ('-c', '-lc'):
            env = dict(JAVA_HOME=selected, VIRTUAL_ENV=selected, NVM_BIN=selected+'/bin',
                       PATH=str(self.home/'agent')+':'+os.defpath)
            self.assertEqual(self.shell('java; python; node; tool', mode, **env), 'active\n'*3+'agent\n')

    def test_lazy_managers_and_alias_cycle(self):
        self.write('.nvm/nvm.sh', 'nvm() { print "nvm $*"; }\n')
        self.write('.nvm/alias/default', 'loop')
        self.write('.nvm/alias/loop', 'default')
        self.assertEqual(self.shell('[[ -z $NVM_BIN ]] || exit 9; nvm current; sdk version; sdk list'),
                         'nvm current\nsdk version\nsdk list\n')
        self.write('.nvm/alias/default', '22')
        for minor in (3, 11):
            self.tool(f'.nvm/versions/node/v22.{minor}.0/bin/node', str(minor))
        self.assertEqual(self.shell('node'), '11\n')

    @unittest.skipUnless(sys.platform.startswith('linux'), '需要 Linux 全局 Zsh 配置')
    def test_no_tty_completion_ignores_insecure_directory(self):
        shutil.copytree(ROOT/'components/linux/zsh', self.home, dirs_exist_ok=True)
        # 仅在隔离 HOME 内模拟 Ubuntu Runner 上权限过宽的系统补全目录。
        directory = self.write('unsafe/_fixture', '#compdef fixture\n').parent
        directory.chmod(0o777)
        fpath = str(directory)+':'+self.shell('print -r -- "$FPATH"').strip()
        for mode in ('-ic', '-lic'):
            self.assertEqual(self.shell('(( $+functions[compdef] )) && [[ -z ${_comps[fixture]} ]]',
                                        mode, FPATH=fpath), '')
        self.assertEqual(self.shell('[[ -z $skip_global_compinit ]]', FPATH=fpath), '')

    @unittest.skipUnless(sys.platform == 'darwin', '需要 Mac 交互配置')
    def test_aws_plugin_requires_local_completion(self):
        module = ROOT/'components/mac/zsh/.interactive_zsh_config/10-oh-my-zsh-plugins.zsh'
        self.write('.oh-my-zsh/oh-my-zsh.sh', 'if (( ${plugins[(Ie)aws]} )); then print aws; fi\n')
        self.tool('bin/aws', 'test')
        command = 'path=("$HOME/bin" /bin /usr/bin); source "$PLUGIN"'
        self.assertEqual(self.shell(command, '-ic', PLUGIN=str(module)), '')
        self.tool('bin/aws_completer', 'test')
        self.assertEqual(self.shell(command, '-ic', PLUGIN=str(module)), 'aws\n')

    @unittest.skipUnless(sys.platform == 'darwin', '需要 Mac 交互配置')
    def test_completion_cache_under_non_ascii_home(self):
        module = ROOT/'components/mac/zsh/.interactive_zsh_config/10-oh-my-zsh-plugins.zsh'
        cache = self.home/'.oh-my-zsh/cache'
        cache.mkdir(parents=True)
        self.write('.oh-my-zsh/oh-my-zsh.sh', '''[[ $ZSH_CACHE_DIR -ef "$HOME/.oh-my-zsh/cache" ]] || exit 7
if (( ${plugins[(Ie)kubectl]} )); then
  TMPPREFIX="$ZSH_CACHE_DIR/completions/._kubectl"
  /bin/cat =( print generated )
else
  print cached
fi
''')
        with tempfile.TemporaryDirectory(prefix='omz-') as directory:
            tmp = Path(directory)
            def check():
                return self.shell('source "$PLUGIN"', '-ic', PLUGIN=str(module), TMPDIR=directory)
            tmp.chmod(0o755)
            self.assertEqual(check(), 'cached\n')
            self.assertFalse(list(tmp.iterdir()))
            tmp.chmod(0o700)
            if directory.isascii():
                self.assertEqual(check(), 'generated\n')
                self.assertEqual(check(), 'generated\n')
                link = tmp/'feipi-omz-cache'
                self.assertEqual(link.resolve(), cache)
                link.unlink()
                link.symlink_to(self.home)
                self.assertEqual(check(), 'cached\n')
                self.assertEqual(link.resolve(), self.home)

    @unittest.skipUnless(sys.platform == 'darwin', '需要 macOS 系统 Zsh')
    def test_doctor_checks_runtime_from_clean_path(self):
        import plistlib
        sys.path.insert(0, str(ROOT/'scripts/workbench'))
        self.addCleanup(sys.path.pop, 0)
        import zsh_config
        package = self.home/'runtime'
        shutil.copytree(SHARED, package)
        self.write('.zshenv.local', 'echo should-not-run\n')
        self.write('.zprofile.local', 'exit 72\n')
        self.write('.env.shared', 'SDKMAN_DIR=$HOME/.sdkman\n')
        self.write('.env.interactive', '')
        self.write('.env', '')
        self.tool('.local/bin/node', 'test')
        job = self.write('Library/LaunchAgents/test.plist', '')
        job.write_bytes(plistlib.dumps({'WatchPaths': [str(self.home/p) for p in
                                                      ('.env', '.env.shared', '.env.interactive')]}))
        zsh_config.check_mac_environment(self.home, package, 'test')
        self.write('.local/bin/node', '#!/bin/sh\nexit 1\n')
        with self.assertRaisesRegex(ValueError, 'Zsh -c'):
            zsh_config.check_mac_environment(self.home, package, 'test')
        (self.home/'.env.shared').unlink()
        with self.assertRaisesRegex(ValueError, '监听路径'):
            zsh_config.check_mac_environment(self.home, package, 'test')

    @unittest.skipUnless(sys.platform == 'darwin', 'OpenClaw 部署仅支持 macOS')
    def test_service_consumers_keep_original_file(self):
        # 同一个 HOME 同时供 Zsh、OpenClaw 和 LiteLLM 使用。后两个只运行只读检查。
        self.write('.env', 'NO_PROXY=localhost\nHTTPS_PROXY=\nCLASH_PROXY=fixture\n'
                   'LITELLM_API_KEY_OPENAI=test\nLITELLM_BASE_URL=http://localhost:4000/v1\n'
                   'OPENCLAW_GATEWAY_TOKEN=fixture\nOPENCLAW_TG_BOT_TOKEN=fixture\n')
        self.write('.env.shared', 'DEVELOPMENT=ok\n')
        self.write('.env.interactive', 'EDITOR=nvim\n')
        for tool in ('node', 'npm', 'jq'):
            executable = shutil.which(tool)
            self.assertTrue(executable, '需要安装 '+tool)
            path = self.home/'.local/bin'/tool
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(executable)
        self.assertEqual(self.shell('[[ $DEVELOPMENT == ok && $NO_PROXY == localhost && '
                                    '-z $OPENCLAW_TG_BOT_TOKEN && -z $LITELLM_API_KEY_OPENAI ]]'), '')
        for script, args in [('components/openclaw/scripts/deploy.sh', ['--check']),
                             ('tools/gateway/litellm/scripts/litellm.sh', ['check-client-env', 'openai'])]:
            env = dict(self.env, PATH=str(self.home/'.local/bin')+':/usr/bin:/bin:/usr/sbin:/sbin')
            result = subprocess.run(['/bin/bash', ROOT/script, *args], env=env, cwd=self.home,
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
