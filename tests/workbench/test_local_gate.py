"""用真实 Git 副本验证 Gate 入口，由离线 Codex 替身检查运行参数。"""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


class LocalGate(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='feitato gate ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.project = self.root/'项目 source'
        self.project.mkdir()
        self.git_env = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        self.git('init', '--quiet', '--template=')

        bin_dir = self.root/'bin'
        bin_dir.mkdir()
        codex = bin_dir/'codex'
        codex.write_text('''#!/usr/bin/env python3
import os
from pathlib import Path
import sys
import tomllib

args = sys.argv[1:]
if args == ['--version']:
    print('codex-cli test-double')
    sys.exit(0)

assert args[:4] == ['sandbox', '-P', 'feipi-gate', '-C']
scratch = Path(args[4])
assert scratch.is_absolute() and Path.cwd() == scratch
assert args[5] == '--'
assert all(key not in os.environ for key in ('OPENAI_API_KEY', 'GITHUB_TOKEN', 'SSH_AUTH_SOCK', 'GIT_DIR', 'GIT_WORK_TREE'))
assert Path(os.environ['HOME']) == scratch/'home'
assert Path(os.environ['TMPDIR']) == scratch/'tmp'
config = Path(os.environ['CODEX_HOME'])/'config.toml'
assert config.is_relative_to(scratch)
profile = tomllib.loads(config.read_text())['permissions']['feipi-gate']
assert profile == {'filesystem': {':root': 'read', str(scratch): 'write'}, 'network': {'enabled': False}}
os.execvp(args[6], args[6:])
''', encoding='utf-8')
        codex.chmod(0o755)
        self.env = dict(self.git_env, PATH=str(bin_dir) + os.pathsep + os.environ.get('PATH', os.defpath),
                        PYTHONDONTWRITEBYTECODE='1', OPENAI_API_KEY='test', GITHUB_TOKEN='test', SSH_AUTH_SOCK='test')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.project), *args], env=self.git_env, text=True).strip()

    def commit(self, content):
        (self.project/'candidate.txt').write_text(content, encoding='utf-8')
        self.git('add', 'candidate.txt')
        self.git('-c', 'user.name=测试', '-c', 'user.email=test@example.invalid', 'commit', '-qm', content)
        return self.git('rev-parse', 'HEAD')

    def run_gate(self, head, *command, env=None):
        return subprocess.run([ROOT/'workbench', 'verify', '--project', self.project, '--head', head, '--', *command],
                              cwd=ROOT, env=self.env if env is None else env,
                              capture_output=True, text=True, timeout=20)

    def test_frozen_commit_uses_independent_checkout(self):
        sha = self.commit('指定提交')
        latest = self.commit('当前提交')
        self.git('remote', 'add', 'origin', 'https://github.com/example/project.git')
        (self.project/'candidate.txt').write_text('本地编辑', encoding='utf-8')
        (self.project/'untracked').touch()

        unrelated = self.root/'other'
        subprocess.run(['git', 'init', '--quiet', '--template=', unrelated], env=self.git_env, check=True)
        env = dict(self.env, GIT_DIR=str(unrelated/'.git'), GIT_WORK_TREE=str(unrelated))
        script = '''
test "$(cat candidate.txt)" = 指定提交
test "$(git rev-parse HEAD)" = "$1"
test "$2" = '字面量 ; $变量'
test ! -e untracked
test ! -e .git/objects/info/alternates
test -z "$(git remote)"
git config --local gate.checked yes
printf 'Gate 日志\\n'
printf '副本产物\\n' > output.txt
'''
        command = ['/bin/sh', '-ec', script, 'sh', sha, '字面量 ; $变量']
        result = self.run_gate(sha, *command, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, 'Gate 日志\n')
        receipt = json.loads(result.stdout)
        self.assertEqual((receipt['schema'], receipt['repository'], receipt['head']),
                         (1, 'github.com/example/project', sha))
        self.assertEqual(receipt['command'], command)
        self.assertEqual(receipt['exit_code'], 0)
        self.assertEqual(receipt['environment']['codex'], 'codex-cli test-double')
        self.assertEqual(self.git('rev-parse', 'HEAD'), latest)
        self.assertEqual((self.project/'candidate.txt').read_text(encoding='utf-8'), '本地编辑')
        self.assertFalse((self.project/'output.txt').exists())

    def test_failed_gate_returns_receipt_and_fails_cli(self):
        sha = self.commit('候选')
        command = ['/bin/sh', '-c', 'printf "未通过\\n"; exit 23']
        result = self.run_gate('HEAD', *command)
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertEqual(result.stderr, '未通过\n')
        receipt = json.loads(result.stdout)
        self.assertEqual((receipt['repository'], receipt['head'], receipt['exit_code']),
                         (str(self.project), sha, 23))

    def test_invalid_commit_has_no_gate_receipt(self):
        self.commit('候选')
        result = self.run_gate('invalid-ref', '/bin/echo', '不应运行 Gate')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertIn('invalid-ref', result.stderr)
        self.assertNotIn('不应运行 Gate', result.stderr)


if __name__ == '__main__':
    unittest.main()
