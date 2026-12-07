import json
from hashlib import sha256
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "review_window.py"
BATCH = "fixture"
VERSION = "1" * 64


class ReviewWindowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.register = self.root / "register.md"

    def ledger(self, *states, paused=False, limit=None):
        files = {
            f"{i}.md": {"status": status, "sha256": VERSION}
            for i, status in enumerate(states)
        }
        window = {"batch": BATCH, "paused": paused, "files": files}
        if limit is not None:
            window["limit"] = limit
        self.register.write_text(
            "# 台账\n\n```json pstack-review-window\n"
            + json.dumps(window)
            + "\n```\n", encoding="utf-8",
        )

    def call(self, *arguments, cwd=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.register), *map(str, arguments)],
            cwd=cwd if cwd is not None else self.root, text=True, capture_output=True, check=False,
        )

    def receipt(self, file, status, version=VERSION):
        evidence = self.root / "evidence.md"
        evidence.write_text("确认或交审定位\n", encoding="utf-8")
        path = self.root / f"{status}.json"
        path.write_text(json.dumps({
            "task": {"file": file, "batch": BATCH},
            "status": status, "sha256": version, "evidence": evidence.name,
        }), encoding="utf-8")
        return path

    def test_full_window_does_not_reopen_on_delivery_or_block(self):
        self.ledger("review_ready", "review_ready", "review_ready", "claimed", "reserved")
        self.assertNotEqual(self.call("reserve", "new.md").returncode, 0)
        self.assertEqual(self.call("record", self.receipt("3.md", "review_ready")).returncode, 0)
        self.assertEqual(self.call("record", self.receipt("4.md", "blocked")).returncode, 0)
        self.assertEqual(json.loads(self.call("status").stdout)["available"], 0)
        self.assertEqual(self.call("record", self.receipt("4.md", "review_ready")).returncode, 0)
        self.assertNotEqual(self.call("reserve", "new.md").returncode, 0)

    def test_only_same_version_approval_opens_one_place(self):
        self.ledger(*["review_ready"] * 5)
        self.assertNotEqual(self.call("record", self.receipt("0.md", "approved", "2" * 64)).returncode, 0)
        approved = self.receipt("0.md", "approved")
        self.assertEqual(self.call("record", approved).returncode, 0)
        self.assertEqual(self.call("reserve", "new.md").returncode, 0)
        self.assertEqual(self.call("record", approved).returncode, 0)
        self.assertNotEqual(self.call("reserve", "extra.md").returncode, 0)
        self.assertNotEqual(self.call("record", self.receipt("0.md", "claimed")).returncode, 0)

    def test_two_claimants_share_one_remaining_slot(self):
        for limit, expected in ((None, 5), (10, 10)):
            with self.subTest(limit=limit):
                self.ledger(*["claimed"] * (expected - 1), limit=limit)
                with ThreadPoolExecutor(max_workers=2) as executor:
                    results = list(executor.map(lambda file: self.call("reserve", file), ["a.md", "b.md"]))
                self.assertEqual(sum(result.returncode == 0 for result in results), 1)
                status = json.loads(self.call("status").stdout)
                self.assertEqual(status["limit"], expected)
                self.assertEqual(status["occupied"], expected)

    def test_linked_worktree_call_uses_register_checkout_lock(self):
        def git(*arguments):
            subprocess.run(
                ["git", *arguments], cwd=self.root, check=True, capture_output=True,
            )

        git("init", "-q")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "Fixture")
        owner = self.root / "owner"
        peer = self.root / "peer"
        git("worktree", "add", "-q", "--detach", str(owner))
        git("worktree", "add", "-q", "--detach", str(peer))
        self.register = owner / "docs" / "register.md"
        self.register.parent.mkdir()
        self.ledger()
        lock_file = sha256(os.fsencode(self.register.resolve())).hexdigest() + ".lock"

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(
                lambda cwd: self.call("reserve", "same.md", cwd=cwd), [owner, peer],
            ))
        self.assertEqual(sorted(result.returncode for result in results), [0, 1])
        self.assertTrue((owner / "tmp/pstack-review-window" / lock_file).is_file())
        self.assertFalse((peer / "tmp/pstack-review-window" / lock_file).exists())

    def test_invalid_configured_limit_fails_closed(self):
        for limit in (0, -1, True, "10"):
            with self.subTest(limit=limit):
                self.ledger(limit=limit)
                self.assertNotEqual(self.call("status").returncode, 0)
                self.assertNotEqual(self.call("reserve", "new.md").returncode, 0)

    def test_pause_overflow_and_duplicate_admissions(self):
        for states, paused in ((["review_ready"] * 7, False), ([], True)):
            with self.subTest(paused=paused):
                self.ledger(*states, paused=paused)
                self.assertNotEqual(self.call("reserve", "new.md").returncode, 0)
        self.ledger("claimed")
        self.assertNotEqual(self.call("reserve", "0.md").returncode, 0)
