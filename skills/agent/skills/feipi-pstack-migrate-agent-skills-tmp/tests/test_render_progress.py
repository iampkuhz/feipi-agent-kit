import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "render_progress.py"
MAINTENANCE = Path("docs/maintenance/pstack")
OUTPUT = Path("tmp/pstack-progress/migration-progress.html")
UI = Path("skills/feitato/feitato-control-ui/SKILL.md")
CLI = Path("skills/feitato/feitato-control-cli/SKILL.md")
BOT = Path("skills/feitato/feitato-build-bot-ui/SKILL.md")


class ProgressViewTests(unittest.TestCase):
    def setUp(self):
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.git("init", "--quiet")
        self.write(".gitignore", "tmp/\n")
        self.write(UI, "UI\n")
        self.write(BOT, "Bot\n")
        self.write(MAINTENANCE / "pstack-path-inventory.tsv",
                   "group\tupstream_path\tdisposition\tpublished_path\n"
                   "feiteto-runtime\ta\tmigrate\tskills/feitato/a/SKILL.md\n"
                   "feiteto-runtime\tb\texclude\t\n"
                   "plugin-docs\tc\tmigrate\t\n")
        self.write(MAINTENANCE / "progress-view.md", "# 看板\n\n## 现状判断与下一步\n\n- 审阅 <script>\n")
        self.write_window(False, "claimed")
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "--quiet", "-m", "Initial fixture")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def write(self, path, value):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value, encoding="utf-8")

    def write_window(self, paused, status):
        data = {"batch": "fixture", "paused": paused, "limit": 5,
                "files": {"SKILL.md": {"status": status, "sha256": "0" * 64}}}
        self.write(MAINTENANCE / "file-review-register.md",
                   f"```json pstack-review-window\n{json.dumps(data)}\n```\n")

    def render(self):
        subprocess.run([sys.executable, "-B", str(SCRIPT)], cwd=self.root,
                       check=True, capture_output=True)
        return (self.root / OUTPUT).read_text(encoding="utf-8")

    def test_distinguishes_worktree_index_and_published_paths(self):
        (self.root / BOT).unlink()
        self.write(CLI, "CLI\n")
        self.git("add", str(CLI))
        page = self.render()
        self.assertIn("feitato-control-ui</code> <span>HEAD 已入库", page)
        self.assertIn("feitato-control-cli</code> <span>有暂存变更", page)
        self.assertIn("HEAD 已入库 · 工作区已移除", page)
        self.assertIn("<td>3</td><td>1</td><td>1</td><td>1</td>", page)
        self.assertIn("审阅 &lt;script&gt;", page)
        self.git("check-ignore", str(OUTPUT))

    def test_refresh_changes_with_review_status_and_is_idempotent(self):
        before = self.render()
        self.assertIn("占用\n      1/5 · 待审 0", before)
        self.write_window(True, "review_ready")
        after = self.render()
        self.assertIn("批次暂停", after)
        self.assertIn("1/5 · 待审 1", after)
        stamp = (self.root / OUTPUT).stat().st_mtime_ns
        self.assertEqual(self.render(), after)
        self.assertEqual((self.root / OUTPUT).stat().st_mtime_ns, stamp)
