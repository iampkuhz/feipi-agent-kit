"""通过实际安装入口检查 Feitato 项目边界与信号恢复。"""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


class FeitatoInstallTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix='feipi-feitato-')
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name).resolve()
        self.project = self.base/'project'
        self.project.mkdir()
        self.env = dict(os.environ, HOME=str(self.base/'home'))
        for name in ('GIT_DIR', 'GIT_WORK_TREE'):
            self.env.pop(name, None)

    def test_git_override_cannot_redirect_install(self):
        other = self.base/'other'
        other.mkdir()
        subprocess.run(['git', 'init', '-q', str(other)], env=self.env, check=True)
        sentry = other/'AGENTS.md'
        sentry.write_bytes(b'project rules\r\n')
        result = subprocess.run(
            [ROOT/'workbench', 'install', 'feitato', self.project],
            env=dict(self.env, GIT_DIR=str(other/'.git'), GIT_WORK_TREE=str(other)),
            text=True, capture_output=True, timeout=20,
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('不属于 Git 定位的项目', result.stderr)
        self.assertFalse((self.project/'.agents').exists())
        self.assertFalse((other/'.agents').exists())
        self.assertEqual(sentry.read_bytes(), b'project rules\r\n')

    def test_sigterm_restores_partly_published_suite_and_allows_retry(self):
        kit = self.base/'kit'
        for relative in (
            'workbench', 'scripts/workbench/main.py', 'scripts/workbench/agent_config.py',
            'scripts/workbench/feitato.py', 'scripts/workbench/rollback.py',
            'scripts/package_skill.py', 'scripts/harness/validate_registry.py',
            'tools/runtime/service_health.py', 'LICENSE', 'THIRD-PARTY-NOTICES',
        ):
            target = kit/relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT/relative, target)
        names = ('feitato-example', 'principle-example')
        registry = kit/'skills/registry.yaml'
        registry.parent.mkdir()
        registry.write_text('skills:\n' + ''.join(f'  - skills/feitato/{name}\n' for name in names))
        for name in names:
            source = kit/'skills/feitato'/name
            source.mkdir(parents=True)
            (source/'SKILL.md').write_text(
                f'---\nname: {name}\ndescription: fixture\ninstall-scope: project\n---\nold\n')

        command = [kit/'workbench', 'install', 'feitato', self.project]
        subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)
        destination = self.project/'.agents/skills'
        def snapshot():
            return {path.relative_to(destination): path.read_bytes()
                    for path in destination.rglob('*') if path.is_file()}

        before = snapshot()
        for name in names:
            source = kit/'skills/feitato'/name/'SKILL.md'
            source.write_text(source.read_text().replace('old', 'new'))

        # 让真实 SIGTERM 落在第一项发布后、第二项写入前。
        runner = """
import os
from pathlib import Path
import runpy
import signal
import sys

replace = Path.replace
def publish(self, target):
    result = replace(self, target)
    if self.parent.name.startswith('.feitato-'):
        assert (target/'SKILL.md').read_text().endswith('new\\n')
        os.kill(os.getpid(), signal.SIGTERM)
    return result

Path.replace = publish
sys.argv = sys.argv[1:]
sys.path.insert(0, str(Path(sys.argv[0]).parent))
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        result = subprocess.run(
            [sys.executable, '-c', runner, kit/'scripts/workbench/main.py', *command[1:]],
            env=self.env, text=True, capture_output=True, timeout=20,
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('正在还原受管文件', result.stderr)
        self.assertIn('收到终止信号', result.stderr)
        self.assertEqual(snapshot(), before)
        self.assertEqual(list(destination.parent.glob('.feitato-*')), [])

        subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)
        for name in names:
            self.assertEqual((destination/name/'SKILL.md').read_bytes(),
                             (kit/'skills/feitato'/name/'SKILL.md').read_bytes())
