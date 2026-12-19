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
                       'needs.plan.result', 'needs.check.result', 'cancelled()'):
            self.assertIn(marker, gate)
        script = gate.split('run: |\n', 1)[1]
        for plan in ('success', 'failure', 'skipped', 'cancelled', ''):
            for check in ('success', 'failure', 'skipped', 'cancelled', ''):
                for cancelled in ('true', 'false'):
                    result = subprocess.run(['bash', '-e', '-c', script], capture_output=True,
                                            env=dict(PLAN_RESULT=plan, CHECK_RESULT=check, CANCELLED=cancelled))
                    self.assertEqual(result.returncode == 0, plan == check == 'success' and cancelled == 'false',
                                     (plan, check, cancelled))
