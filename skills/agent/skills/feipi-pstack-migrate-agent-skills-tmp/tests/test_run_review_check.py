import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


RUNNER = Path(__file__).resolve().parents[1] / "scripts" / "run_review_check.py"
VERSION = "1" * 64


class RunReviewCheckTests(unittest.TestCase):
    def scenario(self, root, *inputs, version=VERSION):
        options = [item for path in inputs for item in ("--input", str(path))]
        return [
            sys.executable, str(RUNNER), "--deterministic", "entry-fixture", *options,
            str(root), version, "入口场景", "--",
            sys.executable, str(root / "check.py"), str(root / "expectation.txt"),
        ]

    def run_scenario(self, command, expected_code=0):
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, expected_code, result.stderr)
        return json.loads(result.stdout)

    def test_retains_child_output_and_returns_only_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            for exit_code in (0, 7):
                with self.subTest(exit_code=exit_code):
                    command = (
                        "import sys; "
                        "print('stdout-evidence-' * 8192); "
                        "print('stderr-evidence', file=sys.stderr); "
                        f"sys.exit({exit_code})"
                    )
                    result = subprocess.run(
                        [sys.executable, str(RUNNER), folder, VERSION, "入口场景", "--",
                         sys.executable, "-c", command],
                        capture_output=True, text=True, check=False,
                    )
                    self.assertEqual(result.returncode, exit_code, result.stderr)
                    self.assertEqual(result.stderr, "")
                    self.assertLess(len(result.stdout.encode()), 700)
                    receipt = json.loads(result.stdout)
                    self.assertEqual(receipt["candidate_sha256"], VERSION)
                    self.assertEqual(receipt["scope"], "入口场景")
                    self.assertEqual(receipt["exit_code"], exit_code)
                    self.assertEqual(receipt["status"], "passed" if exit_code == 0 else "failed")
                    log = Path(receipt["evidence"])
                    self.assertEqual(log.parent.parent, Path(folder).resolve())
                    self.assertIn("stderr-evidence", log.read_text(encoding="utf-8"))
                    self.assertIn("stdout-evidence-" * 8192, log.read_text(encoding="utf-8"))
                    self.assertEqual(json.loads(log.with_name("receipt.json").read_text(encoding="utf-8")),
                                     receipt)
            self.assertEqual(len(list(Path(folder).glob("check-*"))), 2)

    def test_reuses_a_pass_only_with_same_candidate_inputs_and_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            checker = root / "check.py"
            expectation = root / "expectation.txt"
            consumer = root / "consumer.md"
            checker.write_text("print('original check')\n", encoding="utf-8")
            expectation.write_text("allow\n", encoding="utf-8")
            consumer.write_text("original route\n", encoding="utf-8")
            command = self.scenario(root, checker, expectation, consumer)

            first = self.run_scenario(command)
            reused = self.run_scenario(command)
            self.assertFalse(first["reused"])
            self.assertEqual(reused, {**first, "reused": True})
            self.assertEqual(len(list(root.glob("check-*"))), 1)

            log = Path(first["evidence"])
            log.write_text("changed outside check\n", encoding="utf-8")
            new_log = self.run_scenario(command)
            self.assertFalse(new_log["reused"])
            self.assertNotEqual(new_log["evidence"], first["evidence"])
            Path(new_log["evidence"]).unlink()
            self.assertFalse(self.run_scenario(command)["reused"])

            for item in (expectation, checker, consumer):
                with self.subTest(item=item.name):
                    item.write_text(item.read_text(encoding="utf-8") + "\n", encoding="utf-8")
                    refreshed = self.run_scenario(command)
                    self.assertFalse(refreshed["reused"])
                    self.assertNotEqual(refreshed["input_sha256"], first["input_sha256"])
                    self.assertEqual(self.run_scenario(command), {**refreshed, "reused": True})
            self.assertFalse(self.run_scenario(
                self.scenario(root, checker, expectation, consumer, version="2" * 64)
            )["reused"])

    def test_same_input_failure_preserves_both_real_failures(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            checker = root / "check.py"
            expectation = root / "expectation.txt"
            checker.write_text(
                "from pathlib import Path\n"
                "import sys\n"
                "sys.exit(7 if Path(sys.argv[1]).read_text().strip() == 'deny' else 0)\n",
                encoding="utf-8",
            )
            expectation.write_text("deny\n", encoding="utf-8")
            command = self.scenario(root, checker, expectation)
            first = self.run_scenario(command, 7)
            second = self.run_scenario(command, 7)
            self.assertEqual(first["input_sha256"], second["input_sha256"])
            self.assertEqual([first["status"], second["status"]], ["failed", "failed"])
            self.assertFalse(second["reused"])
            self.assertNotEqual(first["evidence"], second["evidence"])

    def test_concurrent_same_input_pass_executes_once(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            checker = root / "check.py"
            expectation = root / "expectation.txt"
            checker.write_text("import time\ntime.sleep(0.15)\nprint('checked')\n", encoding="utf-8")
            expectation.write_text("allow\n", encoding="utf-8")
            command = self.scenario(root, checker, expectation)
            with ThreadPoolExecutor(max_workers=2) as executor:
                receipts = list(executor.map(self.run_scenario, (command, command)))
            self.assertEqual(sorted(item["reused"] for item in receipts), [False, True])
            self.assertEqual(receipts[0]["evidence"], receipts[1]["evidence"])
            self.assertEqual(len(list(root.glob("check-*"))), 1)

    def test_check_cannot_pass_if_frozen_input_changes_while_running(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            checker = root / "check.py"
            expectation = root / "expectation.txt"
            checker.write_text(
                "from pathlib import Path\n"
                "import sys\n"
                "Path(sys.argv[1]).write_text('changed')\n",
                encoding="utf-8",
            )
            expectation.write_text("original\n", encoding="utf-8")
            receipt = self.run_scenario(self.scenario(root, checker, expectation), 1)
            self.assertEqual(receipt["status"], "failed")
            self.assertFalse(receipt["reused"])
            self.assertIn("输入发生变化", Path(receipt["evidence"]).read_text(encoding="utf-8"))
