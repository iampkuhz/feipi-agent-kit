from hashlib import sha256
import json
import unittest
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scan_upstream_terms import collect, git, scan


class UpstreamTermTests(unittest.TestCase):
    def test_report_binds_source_bytes_and_scanner_version_to_fixed_commit(self):
        scanner = Path(__file__).resolve().parents[1] / "scripts" / "scan_upstream_terms.py"
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory)
            git(repository, "init", "-q")
            skill = repository / "pstack/skills/architect/SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text("---\nname: architect\n---\n", encoding="utf-8")
            git(repository, "add", str(skill))
            git(repository, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.com",
                "commit", "-qm", "Add independent Skill")
            commit = git(repository, "rev-parse", "HEAD").decode().strip()
            document = repository / "fixed.md"
            document.write_bytes(b"Use architect.\r\n")
            report = json.loads(subprocess.check_output(
                [sys.executable, str(scanner), str(repository), commit, str(document)],
            ))
        self.assertEqual(report["check"], "upstream-terms")
        self.assertEqual(report["revision"], commit)
        self.assertEqual(report["input_sha256"], sha256(b"Use architect.\r\n").hexdigest())
        self.assertEqual(report["scanner_sha256"], sha256(scanner.read_bytes()).hexdigest())
        self.assertIn("architect", [hit["form"] for hit in report["lines"][0]["hits"]])

    def test_matches_aliases_without_collapsing_resource_types(self):
        sources = {
            "pstack/skills/principle-sequence-verifiable-units/SKILL.md":
                "---\nname: principle-sequence-verifiable-units\n---\n# Sequential work\n",
            "pstack/mode/playbooks/opening-a-pr.md": "### Opening a PR\n",
            "another/skills/opening-a-pr/SKILL.md":
                "---\nname: opening-a-pr\n---\n\n```\n# False heading\n```\n",
            "pstack/agents/triage.md": "---\nname: reviewer\n---\n",
            "pstack/guide.md": "Use `/loop` for repeated tasks.\n",
        }
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory)
            git(repository, "init", "-q")
            for name, content in sources.items():
                path = repository / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            git(repository, "add", ".")
            revision = git(repository, "write-tree").decode().strip()
            (repository / "pstack/guide.md").write_text("# Checkout-only\n", encoding="utf-8")
            count, entries = collect(repository, revision)
        self.assertEqual(count, len(sources))
        self.assertFalse({"False heading", "Checkout-only"} & {entry.label for entry in entries})
        results = list(scan([
            "Open: OPENING_A_PR, opening a PR, or opening-a-pr.",
            "Sequence verifiable units. Run /loop, then wait for the loop.",
            "Read [workflow](../playbooks/opening-a-pr.md).",
            "Answer with the **control skill**.",
        ], entries))

        def targets(line, spelling):
            return [target for hit in results[line - 1]["hits"] if hit["form"] == spelling
                    for target in hit["targets"]]

        for spelling in ("OPENING_A_PR", "opening a PR", "opening-a-pr"):
            self.assertTrue({"skill-id", "playbook"} <= {entry["kind"] for entry in targets(1, spelling)})
        self.assertEqual(targets(2, "Sequence verifiable units")[0]["kind"], "skill-short")
        self.assertEqual(targets(2, "/loop")[0]["kind"], "slash-mention")
        self.assertEqual(targets(2, "loop"), [])
        self.assertEqual(targets(3, "../playbooks/opening-a-pr.md")[0]["kind"], "playbook")
        self.assertIn("../playbooks/opening-a-pr.md", results[2]["marked_candidates"])
        self.assertIn("control skill", results[3]["marked_candidates"])


if __name__ == "__main__":
    unittest.main()
