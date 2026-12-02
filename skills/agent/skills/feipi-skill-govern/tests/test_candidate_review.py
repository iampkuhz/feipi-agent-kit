import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from review_skill import digest, fingerprint, inventory, verify_approval


class CandidateReviewTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.skill = self.root / "feipi-demo-read-brief"
        self.skill.mkdir()
        (self.skill / "SKILL.md").write_text("# Candidate\n", encoding="utf-8")

    def test_approval_bound_to_candidate_and_review_context(self):
        skill = self.skill
        context = self.root / "context.json"
        context.write_text('{"verification":[]}', encoding="utf-8")
        approval = self.root / "approval.json"
        confirmed = fingerprint(inventory(skill), digest(context))
        receipt = {"status": "approved", "skill": skill.name,
                   "fingerprint": confirmed, "evidence": "test fixture confirmation"}
        approval.write_text(json.dumps(receipt), encoding="utf-8")
        self.assertEqual(verify_approval(skill, context, approval), confirmed)
        context.write_text('{"verification":["new evidence"]}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "重新确认"):
            verify_approval(skill, context, approval)
        context.write_text('{"verification":[]}', encoding="utf-8")
        (skill / "SKILL.md").write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "重新确认"):
            verify_approval(skill, context, approval)

    def test_approval_rejects_changed_shared_file(self):
        skill = self.skill
        shared = self.root / "installer.py"
        shared.write_text("published", encoding="utf-8")
        context = self.root / "context.json"
        context.write_text(json.dumps({"shared_diff": "+published",
                                       "shared_files": {"installer.py": digest(shared)}}), encoding="utf-8")
        approval = self.root / "approval.json"
        confirmed = fingerprint(inventory(skill), digest(context))
        approval.write_text(json.dumps({"status": "approved", "skill": skill.name,
                                        "fingerprint": confirmed, "evidence": "test fixture"}), encoding="utf-8")
        self.assertEqual(verify_approval(skill, context, approval, self.root), confirmed)
        shared.write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "共享文件已变"):
            verify_approval(skill, context, approval, self.root)


if __name__ == "__main__":
    unittest.main()
