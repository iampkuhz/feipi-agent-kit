import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "commit_approved.py"
REGISTRY_PATH = Path("scripts/harness/validate_registry.py")
PACKAGE = Path("skills/feitato/feitato-mode")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PublishApprovalTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.repo = root / "kit"
        self.repo.mkdir()
        self.remote = root / "remote.git"
        self.git("init", "--bare", str(self.remote))
        self.git("init")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.git("config", "user.name", "Approval fixture")
        self.git("config", "user.email", "approval@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", str(root / "empty-hooks"))
        self.git("remote", "add", "origin", str(self.remote))
        self.target = self.repo / PACKAGE / "SKILL.md"
        self.target.parent.mkdir(parents=True)
        self.target.write_text("approved baseline\n")
        self.git("add", ".")
        self.git("commit", "-m", "Initial")
        self.git("push", "-u", "origin", "main")
        self.base = digest(self.target)
        self.candidate = root / "candidate.md"
        self.candidate.write_text("next approved version\n")
        self.proof = root / "proof.json"
        self.manifest = root / "manifest.json"
        self.receipt = root / "manifest.publication.json"
        self.write_approval()

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def write_approval(self):
        approval = {"message": "user-message-123", "turn": "user-turn-123", "text": "审核通过。"}
        self.proof.write_text(json.dumps({
            "approval_message": approval,
            "approved_files": {"SKILL.md": digest(self.candidate)},
        }))
        self.manifest.write_text(json.dumps({
            "status": "approved",
            "approval": {"message": approval["message"], "evidence": self.proof.name, "sha256": digest(self.proof)},
            "files": {"SKILL.md": {
                "source": self.candidate.name,
                "sha256": digest(self.candidate),
                "base_sha256": self.base,
            }},
        }))

    def publish(self):
        return subprocess.run(["python3", str(SCRIPT), str(self.manifest)],
                              cwd=self.repo, capture_output=True, text=True)

    def test_writes_exact_file_and_preserves_unrelated_staging(self):
        (self.repo / "unrelated.txt").write_text("already staged\n")
        self.git("add", "unrelated.txt")
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.target.read_bytes(), self.candidate.read_bytes())
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "unrelated.txt")
        self.assertEqual(self.git("diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD"),
                         (PACKAGE / "SKILL.md").as_posix())
        self.assertIn("Feiteto-Approval: user-message-123", self.git("log", "-1", "--format=%B"))
        receipt = json.loads(self.receipt.read_text())
        self.assertEqual(receipt["status"], "synced")
        self.assertEqual(receipt["files"]["SKILL.md"]["commit"], self.git("rev-parse", "@{upstream}"))

    def test_failed_push_resumes_same_commit(self):
        unavailable = self.remote.with_suffix(".offline")
        self.remote.rename(unavailable)
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(json.loads(self.receipt.read_text())["status"], "committed")
        approval_commit = self.git("rev-parse", "HEAD")
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "2")
        self.assertNotEqual(self.git("rev-parse", "@{upstream}"), approval_commit)
        unavailable.rename(self.remote)
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), approval_commit)
        self.assertEqual(json.loads(self.receipt.read_text())["status"], "synced")

    def test_one_approval_commits_the_new_attachment_with_its_file(self):
        name = "references/approved.md"
        source = self.proof.parent / "attachment.md"
        source.write_bytes(b"approved attachment\n")
        proof = json.loads(self.proof.read_text())
        proof["approved_files"][name] = digest(source)
        self.proof.write_text(json.dumps(proof))
        manifest = json.loads(self.manifest.read_text())
        manifest["approval"]["sha256"] = digest(self.proof)
        manifest["files"][name] = {"source": source.name, "sha256": digest(source), "base_sha256": None}
        self.manifest.write_text(json.dumps(manifest))

        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.repo / PACKAGE / name).read_bytes(), source.read_bytes())
        paths = self.git("diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").splitlines()
        self.assertEqual(set(paths), {(PACKAGE / "SKILL.md").as_posix(), (PACKAGE / name).as_posix()})
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "2")

    def test_rejects_stale_approval_at_newer_head(self):
        self.target.write_text("another approved revision\n")
        self.git("commit", "-am", "Newer baseline")
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("基线", result.stderr)
        self.assertEqual(self.target.read_text(), "another approved revision\n")
        self.assertFalse(self.receipt.exists())

    def write_kit_approval(self, sources, executable, symlinks=()):
        proof = json.loads(self.proof.read_text())
        proof["scope"] = "kit"
        proof["approved_files"] = {
            name: (hashlib.sha256(os.fsencode(os.readlink(source))).hexdigest()
                   if name in symlinks else digest(source))
            for name, source in sources.items()
        }
        proof["executable_paths"] = executable
        proof["symlink_paths"] = list(symlinks)
        self.proof.write_text(json.dumps(proof))
        manifest = json.loads(self.manifest.read_text())
        manifest["scope"] = "kit"
        manifest["approval"]["sha256"] = digest(self.proof)
        manifest["files"] = {name: {"source": source.name, "sha256": proof["approved_files"][name],
                                    "base_sha256": None}
                             for name, source in sources.items()}
        self.manifest.write_text(json.dumps(manifest))

    def kit_entry(self, name, scope="project"):
        validator = self.repo / REGISTRY_PATH
        validator.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SCRIPT.parents[5] / REGISTRY_PATH, validator)
        entry = self.proof.parent / f"{name}.md"
        document = f"---\nname: {name}\ndescription: 测试新增 Skill 的安装范围。\n"
        if scope:
            document += f"install-scope: {scope}\n"
        entry.write_text(document + "---\n项目入口。\n")
        return entry

    def test_one_kit_approval_publishes_multiple_skill_roots_and_executable(self):
        first = "skills/engineering/feipi-example-one/SKILL.md"
        second = "skills/engineering/feipi-example-two/SKILL.md"
        runner = "skills/engineering/feipi-example-two/tests/run.sh"
        reference = "docs/pstack/example[1].md"
        neighbor = self.repo / "docs/pstack/example1.md"
        neighbor.parent.mkdir(parents=True)
        neighbor.write_text("leave the unapproved file untracked\n")
        script = self.proof.parent / "runner.sh"
        script.write_text("#!/bin/sh\nexit 0\n")
        sources = {first: self.kit_entry("feipi-example-one"), second: self.kit_entry("feipi-example-two"),
                   runner: script, reference: self.candidate}
        self.write_kit_approval(sources, [runner])
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(self.receipt.read_text())
        self.assertEqual(set(receipt["files"]), set(sources))
        self.assertIn(f"?? {neighbor.relative_to(self.repo)}", self.git("status", "--short"))
        commit = self.git("rev-parse", "@{upstream}")
        self.assertEqual({item["commit"] for item in receipt["files"].values()}, {commit})
        self.assertTrue(self.git("ls-tree", "HEAD", "--", runner).startswith("100755 "))
        self.assertIn("Pstack-Approval: user-message-123", self.git("log", "-1", "--format=%B"))
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), commit)

    def test_kit_scope_refuses_unowned_paths_before_writing(self):
        valid = "skills/engineering/feipi-example/reference.md"
        self.write_kit_approval({valid: self.candidate, ".mcp.json": self.candidate}, [])
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("不在 Kit 发布范围", result.stderr)
        self.assertFalse((self.repo / valid).exists())
        self.assertFalse(self.receipt.exists())

    def test_kit_approval_accepts_only_exact_third_party_notices_path(self):
        notice = "THIRD-PARTY-NOTICES"
        unrelated = "THIRD-PARTY-NOTICES.backup"
        self.write_kit_approval({notice: self.candidate, unrelated: self.candidate}, [])
        refused = self.publish()
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(f"不在 Kit 发布范围：{unrelated}", refused.stderr)
        self.assertFalse((self.repo / notice).exists())

        self.write_kit_approval({notice: self.candidate}, [])
        accepted = self.publish()
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertEqual(self.git("diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD"), notice)
        self.assertEqual((self.repo / notice).read_bytes(), self.candidate.read_bytes())
        self.assertEqual(json.loads(self.receipt.read_text())["status"], "synced")

    def test_new_kit_skill_must_be_project_only_before_approval(self):
        name = "skills/engineering/principle-example/SKILL.md"
        for scope in ("", "user"):
            with self.subTest(scope=scope):
                entry = self.kit_entry("principle-example", scope)
                self.write_kit_approval({name: entry}, [])
                result = self.publish()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("须显式使用 install-scope: project", result.stderr)
                self.assertFalse((self.repo / name).exists())

    def test_group_publishes_registry_support_and_relative_icon_link(self):
        registry_check = "scripts/harness/validate_registry.py"
        registry_schema = "harness/schemas/skill-registry.schema.json"
        workbench_entry = "scripts/workbench/main.py"
        installation_ignore = ".gitignore"
        icon = "assets/skill-icons/sample.png"
        skill_icon = "skills/engineering/feipi-example/assets/sample.png"
        link = self.proof.parent / "local-icon-link"
        link_target = os.path.relpath(icon, Path(skill_icon).parent)
        link.symlink_to(link_target)
        self.write_kit_approval(
            {registry_check: self.candidate, registry_schema: self.candidate, workbench_entry: self.candidate,
             installation_ignore: self.candidate,
             icon: self.candidate, skill_icon: link}, [], [skill_icon]
        )
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(os.readlink(self.repo / skill_icon), link_target)
        self.assertTrue(self.git("ls-tree", "HEAD", "--", skill_icon).startswith("120000 "))
        self.assertEqual(self.git("cat-file", "blob", f"@{{upstream}}:{skill_icon}"), link_target)
        self.assertEqual((self.repo / skill_icon).read_bytes(), self.candidate.read_bytes())

    def test_group_rejects_link_escape_and_unrelated_harness_script(self):
        name = "skills/engineering/feipi-example/assets/sample.png"
        link = self.proof.parent / "local-icon-link"
        link.symlink_to("../../../../../outside.png")
        self.write_kit_approval({name: link}, [], [name])
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("链接目标不在 Kit 发布范围", result.stderr)
        self.write_kit_approval({"scripts/harness/unrelated.py": self.candidate}, [])
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("不在 Kit 发布范围", result.stderr)
        self.assertFalse(self.receipt.exists())

    def test_prepare_group_deduplicates_shared_paths_and_preserves_git_state(self):
        shared = "skills/registry.yaml"
        own = "skills/engineering/feipi-example/reference.md"
        other = "docs/maintenance/pstack/group-details.md"
        paths = (self.proof.parent / "one.json", self.proof.parent / "two.json")
        record = {"source": self.candidate.name, "sha256": digest(self.candidate), "base_sha256": None}
        for path, entry in zip(paths, (own, other)):
            path.write_text(json.dumps({"scope": "kit", "status": "review_ready",
                                        "files": {shared: record, entry: record}}))
        initial = self.git("rev-parse", "HEAD")
        args = ["python3", str(SCRIPT), "--prepare", *map(str, paths)]
        result = subprocess.run(args, cwd=self.repo, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        preview = json.loads(result.stdout)
        self.assertEqual(set(preview["files"]), {shared, own, other})
        self.assertEqual(preview["status"], "review_ready")
        self.assertEqual(len(preview["group_manifests"]), 2)
        self.assertEqual(self.git("rev-parse", "HEAD"), initial)
        self.assertFalse((self.repo / shared).exists())
        self.assertEqual(self.git("status", "--short"), "")

        second = json.loads(paths[1].read_text())
        second["files"][shared]["sha256"] = "0" * 64
        paths[1].write_text(json.dumps(second))
        result = subprocess.run(args, cwd=self.repo, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("共享路径存在不同候选", result.stderr)
        self.assertIn(shared, result.stderr)
        self.assertFalse((self.repo / shared).exists())

    def test_prepared_group_keeps_the_user_confirmed_baseline(self):
        name = "skills/engineering/feipi-example/SKILL.md"
        entry = self.kit_entry("feipi-example")
        self.write_kit_approval({name: entry}, [])
        approved = json.loads(self.manifest.read_text())
        original = self.proof.parent / "group.json"
        original.write_text(json.dumps({"scope": "kit", "status": "review_ready", "files": approved["files"]}))
        output = subprocess.run(["python3", str(SCRIPT), "--prepare", str(original)],
                                cwd=self.repo, text=True, capture_output=True, check=True)
        frozen = self.proof.parent / "frozen-review.json"
        frozen.write_text(output.stdout)
        review = {"path": frozen.name, "sha256": digest(frozen)}
        proof = json.loads(self.proof.read_text())
        proof["frozen_review_sha256"] = review["sha256"]
        self.proof.write_text(json.dumps(proof))
        approval = {**approved["approval"], "sha256": digest(self.proof)}
        candidate = json.loads(output.stdout)
        current = {**candidate, "status": "approved", "approval": approval, "frozen_review": review}
        current["files"][name]["base_sha256"] = "a" * 64
        self.manifest.write_text(json.dumps(current))
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("基线或类型偏离", result.stderr)
        self.assertFalse((self.repo / name).exists())

        current["files"][name]["base_sha256"] = None
        self.manifest.write_text(json.dumps(current))
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(digest(self.repo / name), digest(entry))

    def test_rejects_unrelated_edit_and_unapproved_manifest_version(self):
        self.target.write_text("local edit\n")
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("工作树改动", result.stderr)
        self.assertEqual(self.target.read_text(), "local edit\n")
        manifest = json.loads(self.manifest.read_text())
        manifest["files"]["SKILL.md"]["sha256"] = self.base
        self.manifest.write_text(json.dumps(manifest))
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("用户批准的路径或版本", result.stderr)
        self.assertFalse(self.receipt.exists())
