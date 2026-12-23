"""检查 Kit 工作流本身以及组件分组，避免静默漏测。"""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/harness'))
import kit_ci as ci
import multica_tests as components


class Contract(unittest.TestCase):
    def test_discovery_partition_includes_new_tests_once(self):
        ids = [f'module.Case.test_{i}' for i in range(30)] + ['new.Case.test_unknown']
        weights = {'module': 1, ids[0]: 5}
        groups, loads = components.partition(ids, weights)
        self.assertEqual(len(groups), len(ci.COMPONENTS))
        self.assertCountEqual([key for group in groups for key in group], ids)
        self.assertLessEqual(max(loads) - min(loads), 1)
        self.assertEqual(components.partition(ids[::-1], weights), (groups, loads))
        for bad in (ids + ids[:1], []):
            with self.assertRaises(ValueError):
                components.partition(bad, weights)

    def test_aggregate_requires_both_jobs_and_no_cancellation(self):
        workflow = (ROOT / '.github/workflows/kit.yml').read_text()
        gate = workflow.split('  verify:\n', 1)[1]
        for marker in ('name: Kit verification', 'needs: [plan, check]', 'if: always()',
                       'needs.plan.result', 'needs.check.result', 'if: cancelled()\n        run: exit 1'):
            self.assertIn(marker, gate)
        script = gate.split('run: |\n', 1)[1]
        for plan in ('success', 'failure', 'skipped', 'cancelled', ''):
            for check in ('success', 'failure', 'skipped', 'cancelled', ''):
                result = subprocess.run(['bash', '-e', '-c', script], capture_output=True,
                                        env=dict(PLAN_RESULT=plan, CHECK_RESULT=check))
                self.assertEqual(result.returncode == 0, plan == check == 'success', (plan, check))

    def test_small_and_cross_module_changes(self):
        for path in ('skills/life/feipi-baidupan-retrieve-files/scripts/pan.py',
                     'scripts/workbench/local_cli.py', 'scripts/workbench/bdpan.py', 'tests/workbench/test_local_cli.py',
                     'components/linux/zsh/.zshrc', 'tests/workbench/test_linux.py', 'tests/workbench/test_workbench.py'):
            self.assertEqual(ci.select([path]), ['governance', 'linux'])
        self.assertCountEqual(ci.select(['skills/media/notes/feipi-xiaohongshu-read-note/SKILL.md']),
                              ['governance', 'video', 'openclaw', *ci.COMPONENTS])
        self.assertEqual(ci.select(['scripts/workbench/main.py']), list(ci.CHECKS))
        self.assertEqual(ci.select(['CHANGELOG.md']), ['governance'])
        self.assertEqual(ci.select(['components/openclaw/scripts/bootstrap.sh']), ['governance', 'mac', 'openclaw'])
        paths = ['skills/media/video/feipi-video-read-url/scripts/video.py', 'tests/workbench/test_local_gate.py']
        self.assertCountEqual(ci.select(paths), ['governance', 'video', 'openclaw', 'gate', *ci.COMPONENTS])
        for path in ('components/multica/runtime/main.py', ci.OPERATIONS + '/scripts/project.py'):
            self.assertCountEqual(ci.select([path]), ['governance', 'operations', *ci.COMPONENTS])

    def test_terminal_install_and_history_have_real_consumers(self):
        for path in ('components/mac/zsh/.zshrc', 'components/mac/bootstrap/env-history.py',
                     'tests/workbench/test_env_history.py', 'tests/workbench/test_startup.py',
                     'tests/test_service_bootstrap.py'):
            self.assertEqual(ci.select([path]), ['governance', 'mac'])
        self.assertEqual(ci.select(['tests/workbench/test_zsh.py']), ['governance', 'mac', 'linux'])
        for name in ('test.sh', 'test_env_history.py', 'test_startup.py', 'test_service_bootstrap.py', 'test_zsh.py'):
            self.assertTrue(any(command.endswith('/'+name) or command.endswith(' '+name) for command in ci.CHECKS['mac']))
        workflow = (ROOT/'.github/workflows/kit.yml').read_text()
        self.assertEqual(workflow.count('runs-on: feipi-kit-arm64'), 3)
        for marker in ('github.actor_id', 'github.triggering_actor', 'github.event.pull_request.head.repo.id',
                       'permissions: {}', '$KIT_CONTROLLER/job.py'):
            self.assertIn(marker, workflow)
        for marker in ('uses:', 'schedule:', 'pull_request_target:', 'ubuntu-latest', 'macos-latest'):
            self.assertNotIn(marker, workflow)

    def test_shared_unknown_or_missing_inputs_run_everything(self):
        for path in ('workbench', '.github/workflows/kit.yml', 'scripts/harness/kit_ci.py', 'tools/runtime/progress.py',
                     'components/zsh/.zshenv', 'scripts/workbench/zsh_config.py',
                     'components/multica/runtime/config/workspace-skills.json', 'README.md.bak', 'new/path'):
            self.assertEqual(ci.select(['CHANGELOG.md', path]), list(ci.CHECKS))
        self.assertEqual(ci.select([]), list(ci.CHECKS))
        for event in ('schedule', 'workflow_dispatch', ''):
            self.assertEqual(ci.changed_paths(event, 'a', 'b'), [])

    def test_trial_merge_includes_both_sides_of_renames(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as directory, patch.object(ci, 'ROOT', Path(directory)):
            def git(*args):
                return subprocess.check_output(['git', '-c', 'user.name=Fixture', '-c', 'user.email=test@example.org',
                                                *args], cwd=directory).decode().strip()
            git('init', '-q', '-b', 'main')
            (ci.ROOT / 'README.md').write_text('example')
            git('add', '.')
            git('commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')
            git('switch', '-qc', 'change')
            git('mv', 'README.md', 'CHANGELOG.md')
            git('commit', '-qm', 'move')
            head = git('rev-parse', 'HEAD')
            git('switch', '-q', 'main')
            git('merge', '--no-ff', '-qm', 'trial', 'change')
            self.assertCountEqual(ci.changed_paths('pull_request', base, head), ['README.md', 'CHANGELOG.md'])
            self.assertEqual(ci.changed_paths('pull_request', head, base), [])
