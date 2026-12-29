"""通过实际安装入口检查 Feitato 项目边界与信号恢复。"""

from concurrent.futures import ThreadPoolExecutor
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]


class FeitatoInstallTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix='feipi-feitato-')
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name).resolve()
        self.project = self.base/'project'
        self.project.mkdir()
        home = self.base/'home'
        bindir = self.base/'bin'
        bindir.mkdir()
        invoked = self.base/'codex-invoked'
        self.env = dict(os.environ, HOME=str(home), CODEX_HOME=str(home/'.codex'),
                        PATH=f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}",
                        FEITATO_TEST_CODEX_SENTINEL=str(invoked))
        codex = bindir/'codex'
        codex.write_text('#!/bin/sh\nprintf invoked > "$FEITATO_TEST_CODEX_SENTINEL"\nexit 97\n')
        codex.chmod(0o755)
        self.addCleanup(lambda: self.assertFalse(invoked.exists(), 'Suite installation invoked Codex'))
        for name in ('GIT_DIR', 'GIT_WORK_TREE'):
            self.env.pop(name, None)

    def run_in_terminal(self, command, *, expected_exit=0, **terminal_env):
        env = dict(self.env, TERM='xterm-256color')
        env.update(terminal_env)
        if 'NO_COLOR' not in terminal_env:
            env.pop('NO_COLOR', None)
        reader, terminal = pty.openpty()
        process = None
        try:
            try:
                process = subprocess.Popen(command, env=env, stdout=terminal, stderr=terminal)
            finally:
                os.close(terminal)
            output = bytearray()
            while True:
                self.assertTrue(select.select([reader], [], [], 20)[0], 'Workbench output timed out')
                try:
                    chunk = os.read(reader, 8192)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                output.extend(chunk)
            text = output.decode().replace('\r\n', '\n')
            self.assertEqual(process.wait(timeout=5), expected_exit, text)
            return text
        finally:
            os.close(reader)
            if process is not None and process.poll() is None:
                process.kill()
                process.wait()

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

    def fixture_kit(self):
        kit = self.base/'kit'
        for relative in (
            'workbench', 'scripts/workbench/main.py', 'scripts/workbench/agent_config.py',
            'scripts/workbench/local_gate.py', 'scripts/workbench/zsh_config.py',
            'scripts/workbench/feitato.py', 'scripts/workbench/rollback.py',
            'templates/agent/roles/feitato_worker.toml', 'templates/agent/roles/feitato_comment_reviewer.toml',
            'scripts/package_skill.py', 'scripts/harness/validate_registry.py',
            'tools/runtime/service_health.py', 'LICENSE', 'THIRD-PARTY-NOTICES',
        ):
            target = kit/relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT/relative, target)
        names = ('feitato-mode', 'feitato-review-code-comments', 'feitato-review-instructions', 'principle-example')
        registry = kit/'skills/registry.yaml'
        registry.parent.mkdir()
        registry.write_text('skills:\n' + ''.join(f'  - skills/feitato/{name}\n' for name in names))
        for name in names:
            source = kit/'skills/feitato'/name
            source.mkdir(parents=True)
            (source/'SKILL.md').write_text(
                f'---\nname: {name}\ndescription: fixture\ninstall-scope: project\n---\nold\n')

        for relative in ('feitato-mode/worker.md', 'feitato-mode/references/project-tool-boundary.md',
                         'feitato-review-code-comments/references/comment-review.md'):
            target = kit/'skills/feitato'/relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT/'skills/feitato'/relative, target)
        return kit, names

    def test_sigterm_restores_partly_published_suite_and_allows_retry(self):
        subprocess.run(['git', 'init', '-q', str(self.project)], env=self.env, check=True)
        kit, names = self.fixture_kit()
        command = [kit/'workbench', 'install', 'feitato', self.project]
        subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)
        destination = self.project/'.agents/skills'
        def snapshot():
            return {path.relative_to(destination): path.read_bytes()
                    for path in destination.rglob('*') if path.is_file()}

        before = snapshot()
        notices = destination.parent/'feitato-notices.txt'
        old_notices = notices.read_bytes()
        receipt = destination.parent/'feitato-install.json'
        old_receipt = receipt.read_bytes()
        (kit/'LICENSE').write_bytes((kit/'LICENSE').read_bytes() + b'\nUpdated attribution.\n')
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
        self.assertEqual(notices.read_bytes(), old_notices)
        self.assertEqual(receipt.read_bytes(), old_receipt)
        self.assertEqual(list(destination.parent.glob('.feitato-*')), [])

        subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)
        self.assertIn(b'Updated attribution.', notices.read_bytes())
        for name in names:
            self.assertEqual((destination/name/'SKILL.md').read_bytes(),
                             (kit/'skills/feitato'/name/'SKILL.md').read_bytes())

    def test_legacy_install_collects_notices_and_removes_per_skill_metadata(self):
        subprocess.run(['git', 'init', '-q', str(self.project)], env=self.env, check=True)
        kit, names = self.fixture_kit()
        source = kit/'skills/feitato'
        (source/'feitato-mode/NOTICE').write_text('Fixture provenance.\n')
        (source/'feitato-review-instructions/LICENSE-UPSTREAM').write_text('Fixture upstream permission.\n')
        command = [kit/'workbench', 'install', 'feitato', self.project]
        subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)

        destination = self.project/'.agents/skills'
        notices = destination.parent/'feitato-notices.txt'
        receipt_path = destination.parent/'feitato-install.json'
        receipt = json.loads(receipt_path.read_text())
        receipt.update(format=1, native_project_roles=True)
        receipt.pop('skills')
        receipt.pop('notices_sha256')
        receipt_path.write_text(json.dumps(receipt))
        notices.unlink()
        removed_files = ('LICENSE', 'THIRD-PARTY-NOTICES', 'NOTICE', 'LICENSE-UPSTREAM', '.feipi-agent-kit-source')
        previous_source = self.base/'previous-kit'/'skills/feitato'
        for name in names:
            installed = destination/name
            for filename in removed_files[:4]:
                path = source/name/filename
                if filename in removed_files[:2] and not path.exists():
                    path = kit/filename
                if path.exists():
                    shutil.copy2(path, installed/filename)
            marker = installed/'.feipi-agent-kit-source'
            marker.write_text(f'{previous_source/name}\n')
            marker.chmod(0o600)
        retired = destination/'principle-retired'
        retired.mkdir()
        (retired/'.feipi-agent-kit-source').write_text(f'{previous_source/retired.name}\n')
        (source/'feitato-mode/SKILL.md').write_text(
            (source/'feitato-mode/SKILL.md').read_text().replace('old', 'new')
        )
        local = destination/'project-local'
        local.mkdir()
        (local/'LICENSE').write_text('Local project permission.\n')

        collision = destination/'feitato-mode'
        marker = collision/'.feipi-agent-kit-source'
        original_marker = marker.read_bytes()
        marker.unlink()
        rejected = subprocess.run(command, env=self.env, text=True, capture_output=True, timeout=20)
        self.assertEqual(rejected.returncode, 1)
        self.assertIn('同名入口归属冲突', rejected.stderr)
        self.assertTrue(retired.is_dir())
        marker.write_bytes(original_marker)

        plan = subprocess.run([kit/'workbench', 'doctor', 'feitato', self.project],
                              env=self.env, text=True, capture_output=True, timeout=20)
        self.assertEqual(plan.returncode, 1)
        self.assertTrue(plan.stdout.startswith('[待处理]'))
        self.assertIn(f'[已退役] {retired}', plan.stdout)

        runner = """
import os
from pathlib import Path
import runpy
import sys

replace = Path.replace
def publish(self, target):
    result = replace(self, target)
    if self.parent.name.startswith('.feitato-'):
        os._exit(97)
    return result

Path.replace = publish
sys.argv = sys.argv[1:]
sys.path.insert(0, str(Path(sys.argv[0]).parent))
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        interrupted = subprocess.run(
            [sys.executable, '-c', runner, kit/'scripts/workbench/main.py', *command[1:]],
            env=dict(self.env, TMPDIR=str(self.base)), capture_output=True, timeout=20,
        )
        self.assertEqual(interrupted.returncode, 97, interrupted.stderr)
        self.assertFalse((destination/'feitato-mode/.feipi-agent-kit-source').exists())
        self.assertEqual(json.loads(receipt_path.read_text())['format'], 1)

        subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)
        self.assertTrue((destination/'feitato-mode/SKILL.md').read_text().endswith('new\n'))
        for name in names:
            for filename in removed_files:
                self.assertFalse((destination/name/filename).exists())
        self.assertEqual((local/'LICENSE').read_text(), 'Local project permission.\n')
        self.assertFalse(retired.exists())
        legal_text = notices.read_bytes()
        for path in (kit/'LICENSE', kit/'THIRD-PARTY-NOTICES', source/'feitato-mode/NOTICE',
                     source/'feitato-review-instructions/LICENSE-UPSTREAM'):
            self.assertEqual(legal_text.count(path.read_bytes().rstrip()), 1)
        receipt = json.loads(receipt_path.read_text())
        self.assertEqual(receipt['format'], 2)
        self.assertEqual(receipt['skills'], sorted(names))
        self.assertNotIn('pending_notices_sha256', receipt)
        self.assertNotIn(str(kit), receipt_path.read_text())

        repeat = subprocess.run(command, env=self.env, text=True, capture_output=True, check=True, timeout=20)
        self.assertIn('新增 0 · 更新 0 · 移除退役 0 · 跳过 4', repeat.stdout)

    def test_legacy_skill_link_uses_final_directory_ignore_rules(self):
        kit, _ = self.fixture_kit()
        relative = '.agents/skills/feitato-mode'
        original = (
            b'/.agents/skills/feitato-*/\n/.agents/skills/principle-*/\n'
            b'/.agents/.install.lock\n/.agents/feitato-install.json\n/.agents/feitato-notices.txt\n'
            b'/.codex/agents/feitato_worker.toml\n/.codex/agents/feitato_comment_reviewer.toml\n'
            b'/.codex/config.toml\n'
        )
        exact_rule = f'/{relative}/\n'.encode()
        for negate_directory in (False, True):
            with self.subTest(negate_directory=negate_directory):
                project = self.base/('negated' if negate_directory else 'covered')
                subprocess.run(['git', 'init', '-q', project], env=self.env, check=True)
                target = project/relative
                target.parent.mkdir(parents=True)
                source = kit/'skills/feitato'/target.name
                target.symlink_to(source)
                receipt = project/'.agents/feitato-install.json'
                receipt.write_text(json.dumps({'format': 1, 'native_project_roles': True,
                                               'roles': {}, 'mcp': {}}))
                ignore = project/'.gitignore'
                before = original
                if negate_directory:
                    before += f'/{relative}\n!/{relative}/\n'.encode()
                ignore.write_bytes(before)
                git = ['git', '-C', project, 'check-ignore', '--no-index', '--']
                probe = subprocess.run([*git, relative], env=self.env, capture_output=True, timeout=20)
                self.assertEqual(probe.returncode, 0 if negate_directory else 1, probe.stderr)
                pending = subprocess.run([kit/'workbench', 'doctor', 'feitato', project], env=self.env,
                                         capture_output=True, text=True, timeout=20)
                self.assertEqual(pending.returncode, 1, pending.stdout + pending.stderr)
                self.assertIn(f'[待更新] {target}', pending.stdout)
                self.assertEqual(target.readlink(), source)
                self.assertEqual(ignore.read_bytes(), before)

                expected = before + exact_rule if negate_directory else before
                for action in ('install', 'doctor', 'install', 'doctor'):
                    result = subprocess.run([kit/'workbench', action, 'feitato', project], env=self.env,
                                            capture_output=True, text=True, timeout=20)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertTrue(target.is_dir())
                    self.assertFalse(target.is_symlink())
                    self.assertEqual(ignore.read_bytes(), expected)
                    subprocess.run([*git, relative + '/SKILL.md'], env=self.env,
                                   check=True, capture_output=True, timeout=20)
                    self.assertEqual(json.loads(receipt.read_text())['format'], 2)

    def test_legacy_link_rollback_preserves_competing_project_skill(self):
        git = shutil.which('git')
        subprocess.run([git, 'init', '-q', self.project], env=self.env, check=True)
        kit, _ = self.fixture_kit()
        destination = self.project/'.agents/skills'
        destination.mkdir(parents=True)
        target = destination/'feitato-mode'
        other = destination/'feitato-review-code-comments'
        for link in (target, other):
            link.symlink_to(kit/'skills/feitato'/link.name)
        old_link, other_link = target.readlink(), other.readlink()
        ignore = self.project/'.gitignore'
        relative = target.relative_to(self.project)
        ignore_bytes = f'/{relative}\r\n!/{relative}/\r\n'.encode()
        ignore.write_bytes(ignore_bytes)
        ignore.chmod(0o640)
        receipt = destination.parent/'feitato-install.json'
        receipt_bytes = b'{"format":1,"native_project_roles":true,"roles":{},"mcp":{}}\n'
        receipt.write_bytes(receipt_bytes)
        receipt.chmod(0o600)
        stamp = self.base/'project-write'
        wrapper = self.base/'bin/git'
        wrapper.write_text("""#!/bin/sh
set -eu
if [ "${1:-}" = -C ] && [ "${2:-}" = "$FEITATO_TEST_PROJECT" ] && [ "${3:-}" = check-ignore ] &&
    [ ! -e "$FEITATO_TEST_TARGET" ] && [ ! -L "$FEITATO_TEST_TARGET" ]; then
    "$FEITATO_TEST_PYTHON" -c '
import json
from pathlib import Path
import sys
target, stamp = map(Path, sys.argv[1:])
target.mkdir()
skill = target / "SKILL.md"
skill.write_bytes(b"project-owned bytes\\r\\n")
skill.chmod(0o640)
stamp.write_text(json.dumps([[p.stat().st_dev, p.stat().st_ino] for p in (target, skill)]))
' "$FEITATO_TEST_TARGET" "$FEITATO_TEST_STAMP"
fi
exec "$FEITATO_TEST_GIT" "$@"
""")
        wrapper.chmod(0o755)
        env = dict(self.env, TMPDIR=str(self.base), FEITATO_TEST_GIT=git, FEITATO_TEST_PYTHON=sys.executable,
                   FEITATO_TEST_PROJECT=str(self.project), FEITATO_TEST_TARGET=str(target),
                   FEITATO_TEST_STAMP=str(stamp))
        result = subprocess.run([kit/'workbench', 'install', 'feitato', self.project], env=env,
                                capture_output=True, text=True, timeout=20)

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f'Skill 在安装期间出现归属冲突：{target}', result.stderr)
        self.assertFalse(target.is_symlink())
        skill = target/'SKILL.md'
        self.assertEqual(skill.read_bytes(), b'project-owned bytes\r\n')
        self.assertEqual(skill.stat().st_mode & 0o777, 0o640)
        self.assertEqual([[p.stat().st_dev, p.stat().st_ino] for p in (target, skill)], json.loads(stamp.read_text()))
        self.assertEqual(other.readlink(), other_link)
        self.assertEqual((ignore.read_bytes(), ignore.stat().st_mode & 0o777), (ignore_bytes, 0o640))
        self.assertEqual((receipt.read_bytes(), receipt.stat().st_mode & 0o777), (receipt_bytes, 0o600))
        self.assertFalse((destination.parent/'feitato-notices.txt').exists())
        backups = list(self.base.glob('feipi-install-*'))
        self.assertEqual(len(backups), 1)
        self.assertIn(str(backups[0]), result.stderr)
        recovery = json.loads((backups[0]/'paths.json').read_text())
        self.assertEqual((backups[0]/recovery[str(target)]).readlink(), old_link)

    def test_existing_rules_and_nonmanaged_configuration_remain_intact(self):
        subprocess.run(['git', 'init', '-q', str(self.project)], env=self.env, check=True)
        kit, _ = self.fixture_kit()
        agents = self.project/'AGENTS.md'
        original = b'# Project\n\n- Keep the release gate.\n- Keep the release gate.\n'
        agents.write_bytes(original)
        (self.project/'AGENTS.override.md').write_bytes(b'# User override\n')
        mcp = self.project/'.mcp.json'
        mcp.write_bytes(b'{"mcpServers": {}}\n')
        custom = self.project/'.codex/agents/project_helper.toml'
        custom.parent.mkdir(parents=True)
        custom.write_text('name = "project_helper"\n')
        command = [kit/'workbench', 'install', 'feitato', self.project]
        subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)
        self.assertEqual(agents.read_bytes(), original)
        self.assertEqual((self.project/'AGENTS.override.md').read_bytes(), b'# User override\n')
        self.assertEqual(mcp.read_bytes(), b'{"mcpServers": {}}\n')
        self.assertEqual(custom.read_text(), 'name = "project_helper"\n')
        worker = custom.parent/'feitato_worker.toml'
        edited = worker.read_text() + '# project edit\n'
        worker.write_text(edited)
        replacement = kit/'templates/agent/roles/feitato_worker.toml'
        replacement.write_text(replacement.read_text() + '# upstream change\n')
        result = subprocess.run(command, env=self.env, text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 1)
        self.assertIn('归属冲突', result.stderr)
        self.assertEqual(worker.read_text(), edited)

    def test_append_dispatch_flag_preserving_valid_toml(self):
        kit, _ = self.fixture_kit()
        cases = (
            (b'rate = nan\r\n["features"] # project flags\r\naudit = true\r\n',
             b'rate = nan\r\n["features"] # project flags\r\nmulti_agent_v2 = true\r\naudit = true\r\n'),
            (b"'features' = { audit = true } # keep\n",
             b"'features' = {multi_agent_v2 = true, audit = true } # keep\n"),
            (b'notes = """\n[features]\n"""\n["featur\\u0065s"]\naudit = true\n',
             b'notes = """\n[features]\n"""\n["featur\\u0065s"]\nmulti_agent_v2 = true\naudit = true\n'),
        )
        for index, (before, after) in enumerate(cases):
            with self.subTest(config=before):
                project = self.base/f'config-{index}'
                subprocess.run(['git', 'init', '-q', str(project)], env=self.env, check=True)
                path = project/'.codex/config.toml'
                path.parent.mkdir()
                path.write_bytes(before)
                command = [kit/'workbench', 'install', 'feitato', project]
                subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)
                self.assertEqual(path.read_bytes(), after)
                self.assertEqual(tomllib.loads(after.decode())['features'], {'audit': True, 'multi_agent_v2': True})
                subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)
                self.assertEqual(path.read_bytes(), after)

        disabled = b'["features"]\nmulti_agent_v2 = false\n'
        subprocess.run(['git', 'init', '-q', str(self.project)], env=self.env, check=True)
        config = self.project/'.codex/config.toml'
        config.parent.mkdir()
        config.write_bytes(disabled)
        result = subprocess.run([kit/'workbench', 'install', 'feitato', self.project],
                                env=self.env, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 1)
        self.assertIn('显式禁用', result.stderr)
        self.assertEqual(config.read_bytes(), disabled)

    def test_upgrade_reconciles_current_sources_and_removes_only_managed_retirements(self):
        subprocess.run(['git', 'init', '-q', str(self.project)], env=self.env, check=True)
        kit, _ = self.fixture_kit()
        installer = kit/'scripts/workbench/feitato.py'
        current_installer = installer.read_text()
        retired_roles = ('feitato_retired', 'feitato_retired_edited')
        installer.write_text(current_installer.replace(
            "ROLE_NAMES = ('feitato_worker', 'feitato_comment_reviewer')",
            f"ROLE_NAMES = {('feitato_worker', 'feitato_comment_reviewer', *retired_roles)!r}"))
        templates = kit/'templates/agent/roles'
        for role in retired_roles:
            (templates/f'{role}.toml').write_text(
                f'name = "{role}"\ndeveloper_instructions = "old role"\n')

        source = kit/'skills/feitato'
        scripts = source/'feitato-mode/scripts'
        scripts.mkdir()
        (scripts/'bootstrap.ts').write_text('old runtime launcher\n')
        (scripts/'package.json').write_text('{}\n')
        (scripts/'bun.lock').write_text('fixture lockfile\n')
        launcher = scripts/'task.sh'
        launcher.write_text('#!/bin/sh\nexit 0\n')
        (scripts/'obsolete.md').write_text('old reference\n')
        command = [kit/'workbench', 'install', 'feitato', self.project]
        subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)

        installed = self.project/'.agents/skills'
        roles = self.project/'.codex/agents'
        owned_mode = installed/'feitato-mode'
        unchanged = installed/'feitato-review-code-comments/SKILL.md'
        unchanged_inode = unchanged.stat().st_ino
        receipt_path = installed.parent/'feitato-install.json'
        old_receipt = json.loads(receipt_path.read_text())
        old_receipt.update(instruction_audit='previous one-step audit', native_project_roles=True)
        receipt_path.write_text(json.dumps(old_receipt))
        local_skill = installed/'principle-local'
        local_skill.mkdir()
        (local_skill/'SKILL.md').write_text('project-owned material\n')
        local_role = roles/'feitato_retired_edited.toml'
        local_role.write_text(local_role.read_text() + '# project edit\n')
        local_role_before = local_role.read_bytes()
        (owned_mode/'scripts/local-only.md').write_text('managed payload drift\n')

        installer.write_text(current_installer)
        (scripts/'bootstrap.ts').unlink()
        (scripts/'obsolete.md').unlink()
        launcher.chmod(0o755)
        (scripts/'replacement.md').write_text('current reference\n')
        (source/'feitato-mode/SKILL.md').write_text((source/'feitato-mode/SKILL.md').read_text().replace('old', 'new'))
        (templates/'feitato_worker.toml').write_text((templates/'feitato_worker.toml').read_text() + '# updated role\n')
        shutil.rmtree(source/'principle-example')
        additional = source/'principle-added'
        additional.mkdir()
        (additional/'SKILL.md').write_text('---\nname: principle-added\ndescription: fixture\ninstall-scope: project\n---\nnew\n')
        registry = kit/'skills/registry.yaml'
        registry.write_text(registry.read_text().replace('principle-example', 'principle-added'))

        doctor = [kit/'workbench', 'doctor', 'feitato', self.project]
        plan = subprocess.run(doctor, env=self.env, text=True, capture_output=True, timeout=20)
        self.assertEqual(plan.returncode, 1, plan.stdout + plan.stderr)
        for status, name in (('待更新', 'feitato-mode'), ('缺失', 'principle-added'),
                             ('已退役', 'principle-example'), ('已退役', 'feitato_retired.toml')):
            self.assertRegex(plan.stdout, rf'\[{status}\] [^\n]*/{name}\n')
        self.assertTrue((owned_mode/'scripts/obsolete.md').is_file())

        terminal_output = self.run_in_terminal(command)
        for label, style, name in (('新增', '1;32', 'principle-added'),
                                   ('更新', '1;34', 'feitato-mode'),
                                   ('移除退役', '1;33', 'principle-example'),
                                   ('移除退役角色', '1;33', 'feitato_retired')):
            self.assertIn(f'\x1b[{style}m[{label}]\x1b[0m {name}\n', terminal_output)
        self.assertIn('\n---\n\x1b[36m用 $feitato-mode 初始化项目规约', terminal_output)
        self.assertIn('\x1b[0m\n---\n', terminal_output)
        self.assertIn('\x1b[1;32m新增 1\x1b[0m · \x1b[1;34m更新 1\x1b[0m · \x1b[1;33m移除退役 1\x1b[0m',
                      terminal_output)
        plain = re.sub(r'\x1b\[[0-9;]*m', '', terminal_output)
        self.assertIn('新增 1 · 更新 1 · 移除退役 1 · 跳过 2', plain)
        self.assertIn(f'目标仓库：{self.project}', plain)
        for name in ('bootstrap.ts', 'obsolete.md', 'local-only.md'):
            self.assertFalse((owned_mode/'scripts'/name).exists())
        self.assertEqual((owned_mode/'scripts/replacement.md').read_text(), 'current reference\n')
        self.assertTrue(os.access(owned_mode/'scripts/task.sh', os.X_OK))
        self.assertFalse((installed/'principle-example').exists())
        self.assertTrue((installed/'principle-added/SKILL.md').is_file())
        self.assertEqual((local_skill/'SKILL.md').read_text(), 'project-owned material\n')
        self.assertEqual(unchanged.stat().st_ino, unchanged_inode)
        self.assertFalse((roles/'feitato_retired.toml').exists())
        self.assertEqual(local_role.read_bytes(), local_role_before)
        receipt = json.loads(receipt_path.read_text())
        self.assertNotIn('feitato_retired', receipt['roles'])
        self.assertNotIn('instruction_audit', receipt)
        self.assertNotIn('native_project_roles', receipt)
        self.assertEqual((roles/'feitato_worker.toml').read_bytes(), (templates/'feitato_worker.toml').read_bytes())
        subprocess.run(doctor, env=self.env, check=True, capture_output=True, timeout=20)

        # A matching legacy stamp does not keep a generated cache after the launcher retires.
        cache = owned_mode/'scripts/node_modules'
        (cache/'commander').mkdir(parents=True)
        (cache/'commander/package.json').write_text('{}\n')
        key = sha256((scripts/'package.json').read_bytes() + b'\0' + (scripts/'bun.lock').read_bytes()).hexdigest()
        (cache/'.poteto-mode-tools-install-key').write_text(f'{key}\n')
        subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)
        self.assertFalse(cache.exists())
        repeat = subprocess.run(command, env=self.env, text=True, capture_output=True, check=True, timeout=20)
        self.assertIn('新增 0 · 更新 0 · 移除退役 0 · 跳过 4', repeat.stdout)

    def test_install_rejects_a_non_git_folder_before_writing(self):
        result = subprocess.run([ROOT/'workbench', 'install', 'feitato', self.project],
                                env=self.env, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('需要已初始化的 Git 项目', result.stderr)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_blank_project_install_prints_initialization_prompt_without_creating_rules(self):
        subprocess.run(['git', 'init', '-q', str(self.project)], env=self.env, check=True)
        kit, _ = self.fixture_kit()
        result = subprocess.run([kit/'workbench', 'install', 'feitato', self.project],
                                env=self.env, check=True, text=True, capture_output=True, timeout=20)
        self.assertIn('套件安装：完成', result.stdout)
        self.assertIn('项目规约初始化：本次安装未执行', result.stdout)
        self.assertIn(f'目标仓库：{self.project}', result.stdout)
        self.assertIn('粘贴到该目录的新 Codex 会话', result.stdout)
        self.assertNotIn('\x1b[', result.stdout)
        prompt, = result.stdout.split('\n---\n')[1:-1]
        self.assertEqual(prompt, '用 $feitato-mode 初始化项目规约。授权修订仓库规约及其引用的说明文档。')
        self.assertFalse((self.project/'AGENTS.md').exists())
        for overrides in ({'NO_COLOR': '1'}, {'TERM': 'dumb'}):
            terminal_output = self.run_in_terminal([kit/'workbench', 'install', 'feitato', self.project], **overrides)
            self.assertNotIn('\x1b[', terminal_output)
            self.assertEqual(terminal_output.split('\n---\n')[1:-1], [prompt])
        subprocess.run([kit/'workbench', 'doctor', 'feitato', self.project],
                       env=self.env, check=True, capture_output=True, timeout=20)

    def test_install_and_doctor_use_effective_git_ignores(self):
        skill_dirs = [f'.agents/skills/{name}/' for name in re.findall(
            r'^  - skills/feitato/([a-z0-9-]+)$', (ROOT/'skills/registry.yaml').read_text(), re.M)]
        self.assertIn('.agents/skills/feitato-mode/', skill_dirs)
        roles = ['.codex/agents/feitato_worker.toml', '.codex/agents/feitato_comment_reviewer.toml']
        local_files = ['.agents/.install.lock', '.agents/feitato-install.json',
                       '.agents/feitato-notices.txt', '.codex/config.toml']
        managed = [*skill_dirs, *roles, *local_files]
        for complete in (True, False):
            with self.subTest(complete=complete):
                project = self.base/('explicit' if complete else 'incomplete')
                git = ['git', '-C', project]
                subprocess.run(['git', 'init', '-q', project], env=self.env, check=True)
                subdir = project/'src'
                subdir.mkdir()
                (subdir/'README.md').write_text('合成项目\n')
                ignore = project/'.gitignore'
                original = (''.join(f'/{path}\n' for path in [*skill_dirs, *roles]) if complete else
                            '/.agents/skills/feitato-*/\n!/.agents/skills/feitato-mode/\n'
                            '!/.agents/skills/feitato-local/\n!/.codex/agents/feitato_worker.toml\n')
                ignore.write_text(original)
                exclude = project/'.git/info/exclude'
                local_rules = ''.join(f'/{path}\n' for path in local_files).encode()
                exclude.write_bytes(local_rules)
                subprocess.run([*git, 'add', '.gitignore', 'src/README.md'], env=self.env, check=True)
                subprocess.run([*git, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                                'commit', '-qm', '合成项目'], env=self.env, check=True)

                commands = dict(cwd=subdir if complete else project, env=self.env, capture_output=True,
                                text=True, timeout=60)
                expected = original.encode() if complete else None
                for action in ('install', 'doctor', 'install', 'doctor'):
                    result = subprocess.run([ROOT/'workbench', action, 'feitato'], **commands)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    skills = project/'.agents/skills'
                    guide = skills/'feitato-review-technical-docs/line-editing/guide.md'
                    source = ROOT/'skills/content/writing/feipi-writing-compose-text/references/line-editing/guide.md'
                    self.assertTrue(guide.resolve().is_relative_to(skills.resolve()))
                    self.assertEqual(guide.read_bytes(), source.read_bytes())
                    self.assertFalse((skills/'feipi-writing-compose-text').exists())
                    self.assertFalse((skills/'feitato-remove-ai-patterns').exists())
                    self.assertEqual(exclude.read_bytes(), local_rules)
                    diff = subprocess.run([*git, 'diff', 'HEAD', '--name-only'],
                                          env=self.env, check=True, text=True, capture_output=True)
                    self.assertEqual(diff.stdout, '' if complete else '.gitignore\n')
                    paths = subprocess.run([*git, 'check-ignore', '--', *managed],
                                           env=self.env, check=True, text=True, capture_output=True)
                    self.assertEqual(paths.stdout.splitlines(), managed)
                    visible = subprocess.run([*git, 'ls-files', '--others', '--exclude-standard'],
                                             env=self.env, check=True, text=True, capture_output=True)
                    self.assertEqual(visible.stdout, '')
                    if action == 'doctor':
                        self.assertTrue(result.stdout.startswith('[通过]'))
                    if expected is None:
                        missing = [path for path in skill_dirs
                                   if path == '.agents/skills/feitato-mode/'
                                   or not path.startswith('.agents/skills/feitato-')]
                        expected = (original + ''.join(f'/{path}\n' for path in [*missing, *roles])).encode()
                    self.assertEqual(ignore.read_bytes(), expected)
                self.assertFalse((subdir/'.gitignore').exists())
                unrelated = project/'.agents/skills/feitato-local/SKILL.md'
                unrelated.parent.mkdir()
                unrelated.write_text('项目自有 Skill\n')
                visible = subprocess.run([*git, 'ls-files', '--others', '--exclude-standard'],
                                         env=self.env, check=True, text=True, capture_output=True)
                self.assertEqual(visible.stdout, '.agents/skills/feitato-local/SKILL.md\n')

    def test_install_ignores_generated_suite_files_and_repairs_old_rules(self):
        subprocess.run(['git', 'init', '-q', str(self.project)], env=self.env, check=True)
        kit, names = self.fixture_kit()
        ignore = self.project/'.gitignore'
        original = b'/build/\r\n.agents/skills/feitato-*'
        generated_files = [
            '.agents/.install.lock', '.agents/feitato-install.json', '.agents/feitato-notices.txt',
            '.codex/agents/feitato_worker.toml', '.codex/agents/feitato_comment_reviewer.toml', '.codex/config.toml',
        ]
        new_rules = b''.join(f'/{path}\r\n'.encode() for path in generated_files)
        expected = original + b'\r\n/.agents/skills/principle-example/\r\n' + new_rules
        ignore.write_bytes(original)
        ignore.chmod(0o640)
        subdir = self.project/'src'
        subdir.mkdir()
        command = [kit/'workbench', 'install', 'feitato', subdir]
        for _ in range(2):
            subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)
            self.assertEqual(ignore.read_bytes(), expected)
            self.assertEqual(ignore.stat().st_mode & 0o777, 0o640)
        self.assertFalse((subdir/'.gitignore').exists())

        git = ['git', '-C', str(self.project)]
        suite_skills = [f'.agents/skills/{name}/SKILL.md' for name in names]
        generated = suite_skills + generated_files
        ignored = subprocess.run([*git, 'check-ignore', '--', *generated], env=self.env,
                                 check=True, text=True, capture_output=True, timeout=20)
        self.assertEqual(ignored.stdout.splitlines(), generated)
        unrelated = ['.agents/skills/project-local/SKILL.md', '.codex/agents/project-local.toml',
                     'skills/integration/feipi-antding-assist-office/SKILL.md']
        for name in unrelated:
            path = self.project/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('项目自有文件\n')
        visible = subprocess.run([*git, 'ls-files', '--others', '--exclude-standard'],
                                 env=self.env, check=True, text=True, capture_output=True, timeout=20)
        self.assertEqual(visible.stdout.splitlines(), sorted(['.gitignore', *unrelated]))
        tracked = subprocess.run([*git, 'ls-files'], env=self.env, check=True, text=True,
                                 capture_output=True, timeout=20)
        self.assertEqual(tracked.stdout, '')

        legacy = original + b'\r\n/.agents/skills/principle-*/\r\n'
        ignore.write_bytes(legacy)
        pending = subprocess.run([kit/'workbench', 'doctor', 'feitato', subdir],
                                 env=self.env, text=True, capture_output=True, timeout=20)
        self.assertEqual(pending.returncode, 1, pending.stdout + pending.stderr)
        self.assertIn(f'[待补充 Feitato 忽略规则] {ignore}', pending.stdout)
        self.assertEqual(ignore.read_bytes(), legacy)
        subprocess.run(command, env=self.env, check=True, capture_output=True, timeout=20)
        self.assertEqual(ignore.read_bytes(), legacy + new_rules)

    def test_parallel_installs_reuse_the_same_ignore_rules(self):
        subprocess.run(['git', 'init', '-q', self.project], env=self.env, check=True)
        kit, names = self.fixture_kit()
        command = [kit/'workbench', 'install', 'feitato', self.project]
        with ThreadPoolExecutor(max_workers=2) as executor:
            installs = [executor.submit(subprocess.run, command, env=self.env, text=True,
                                        capture_output=True, timeout=20) for _ in range(2)]
        results = [install.result() for install in installs]
        for result in results:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(sum(f'新增 {len(names)} ·' in result.stdout for result in results), 1)
        self.assertEqual(sum('新增 0 ·' in result.stdout for result in results), 1)
        subprocess.run([kit/'workbench', 'doctor', 'feitato', self.project],
                       env=self.env, check=True, capture_output=True, timeout=20)

    def test_install_keeps_existing_project_config_and_roles_visible(self):
        subprocess.run(['git', 'init', '-q', str(self.project)], env=self.env, check=True)
        kit, _ = self.fixture_kit()
        config = self.project/'.codex/config.toml'
        config.parent.mkdir()
        config.write_bytes(b'model = "project-model"\n')
        role = self.project/'.codex/agents/feitato_worker.toml'
        role.parent.mkdir()
        shutil.copyfile(kit/'templates/agent/roles'/role.name, role)
        subprocess.run([kit/'workbench', 'install', 'feitato', self.project],
                       env=self.env, check=True, capture_output=True, timeout=20)
        visible = subprocess.run(['git', '-C', self.project, 'ls-files', '--others', '--exclude-standard', '--', '.codex'],
                                 env=self.env, check=True, text=True, capture_output=True, timeout=20)
        self.assertEqual(visible.stdout.splitlines(), ['.codex/agents/feitato_worker.toml', '.codex/config.toml'])
        self.assertEqual(tomllib.loads(config.read_text()),
                         {'model': 'project-model', 'features': {'multi_agent_v2': True}})

    def test_doctor_reports_installation_status_with_or_without_color(self):
        subprocess.run(['git', 'init', '-q', str(self.project)], env=self.env, check=True)
        kit, _ = self.fixture_kit()
        doctor = [kit/'workbench', 'doctor', 'feitato', self.project]

        pending = self.run_in_terminal(doctor, expected_exit=1)
        self.assertTrue(pending.startswith('\x1b[1;33m[待处理]'))
        self.assertIn('\x1b[1;33m[缺失]\x1b[0m', pending)
        self.assertIn('\x1b[1;33m[待接通派工]\x1b[0m', pending)

        subprocess.run([kit/'workbench', 'install', 'feitato', self.project],
                       env=self.env, check=True, capture_output=True, timeout=20)
        self.assertTrue(self.run_in_terminal(doctor).startswith('\x1b[1;32m[通过]'))
        for overrides in ({'NO_COLOR': '1'}, {'TERM': 'dumb'}):
            terminal_output = self.run_in_terminal(doctor, **overrides)
            self.assertTrue(terminal_output.startswith('[通过]'))
            self.assertNotIn('\x1b[', terminal_output)
        plain = subprocess.run(doctor, env=self.env, check=True, text=True, capture_output=True, timeout=20).stdout
        self.assertTrue(plain.startswith('[通过]'))
        self.assertNotIn('\x1b[', plain)

        role = self.project/'.codex/agents/feitato_worker.toml'
        role.write_text(role.read_text() + '# locally edited\n')
        conflict = self.run_in_terminal(doctor, expected_exit=1)
        self.assertTrue(conflict.startswith('\x1b[1;31m[归属冲突]'))
        self.assertIn(f'\x1b[1;31m[归属冲突]\x1b[0m {role}', conflict)

    def test_failed_bundle_readback_rolls_back_roles_config_and_skills(self):
        subprocess.run(['git', 'init', '-q', str(self.project)], env=self.env, check=True)
        kit, _ = self.fixture_kit()
        agents = self.project/'AGENTS.md'
        original = b'# Project\n\n- Keep the release gate.\n- Keep the release gate.\n'
        agents.write_bytes(original)
        ignore = self.project/'.gitignore'
        ignore_original = b'/build/'
        ignore.write_bytes(ignore_original)
        target = self.project/'.agents/skills/feitato-mode'
        source = kit/'skills/feitato'/target.name
        target.parent.mkdir(parents=True)
        target.symlink_to(source)
        receipt = target.parent.parent/'feitato-install.json'
        receipt_original = json.dumps({'format': 1, 'native_project_roles': True, 'roles': {}, 'mcp': {}}).encode()
        receipt.write_bytes(receipt_original)
        runner = """
from pathlib import Path
import runpy
import sys

sys.argv = sys.argv[1:]
scripts = Path(sys.argv[0]).parents[1]
sys.path[:0] = [str(scripts/'workbench'), str(scripts/'harness')]
import feitato
verify = feitato.verify_bundle_files

def fail_after_readback(project, roles):
    verify(project, roles)
    assert (project/'.codex/config.toml').is_file()
    assert b'/.agents/skills/principle-example/' in (project/'.gitignore').read_bytes()
    raise ValueError('injected suite readback failure')

feitato.verify_bundle_files = fail_after_readback
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        result = subprocess.run([sys.executable, '-c', runner, kit/'scripts/workbench/main.py',
                                 'install', 'feitato', self.project], env=self.env,
                                text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('injected suite readback failure', result.stderr)
        self.assertIn('正在还原受管文件', result.stderr)
        self.assertEqual(agents.read_bytes(), original)
        self.assertEqual(ignore.read_bytes(), ignore_original)
        self.assertEqual(target.readlink(), source)
        self.assertFalse((target.parent/'principle-example').exists())
        self.assertFalse((self.project/'.codex/agents/feitato_worker.toml').exists())
        self.assertFalse((self.project/'.codex/config.toml').exists())
        self.assertEqual(receipt.read_bytes(), receipt_original)
