"""图标候选、名称刷新、应用和统一画法的回归。"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from skill_icon_catalog import bind, cursor_names, find_candidates, load_codex_catalog, search_cursor


class SkillIconTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        repo = Path(scratch.name).resolve()
        self.skill = repo / "skills/content/feipi-example-review-rules"
        self.library = repo / "assets/skill-icons"
        self.library.mkdir(parents=True)
        (self.skill / "assets").mkdir(parents=True)
        (self.skill / "agents").mkdir()
        (repo / "workbench").touch()
        (repo / "skills/registry.yaml").touch()
        self.entry = self.skill / "SKILL.md"
        self.entry.write_text('---\nname: feipi-example-review-rules\ndescription: 读取家庭健康档案与健康随访。\n'
                              'disable-model-invocation: false\n"icon": code # keep\ncolor: default\n---\n正文\n',
                              encoding="utf-8")
        self.metadata = self.skill / "agents/openai.yaml"
        self.metadata.write_text('version: 1\ninterface:\n  display_name: 审阅规则\n'
                                 '  short_description: 核对规则\n  default_prompt: 查看规则\n'
                                 '  icon_small: "./assets/code.png"\n'
                                 '  icon_large: "./assets/code.png"\npolicy:\n  allow_implicit_invocation: true\n'
                                 'metadata:\n  icon_small: "./assets/other.png"\n',
                                 encoding="utf-8")
        self.icon = self.skill / "assets/code.png"
        self.icon.symlink_to(os.path.relpath(self.library / "code.png", self.icon.parent))
        for name in ("code", "health-card"):
            shutil.copy2(SCRIPTS.parent / "templates/code.png", self.library / f"{name}.png")
        self.catalog = self.library / "catalog.json"
        self.catalog.write_text(json.dumps({
            "code": dict(name="代码", description="初始化占位图。", aliases=["scaffold"]),
            "health-card": dict(name="家用档案", description="心形与随访图。", aliases=["健康随访", "health records"]),
        }, ensure_ascii=False), encoding="utf-8")

    def test_agent_can_find_and_bind_from_bilingual_purpose(self):
        candidates = find_candidates(self.skill, ["家庭健康", "health records"])
        self.assertEqual(candidates["cursor"][0]["id"], "cross-medical")
        self.assertEqual(candidates["codex"][0]["file"], str(self.library / "health-card.png"))
        self.assertIn("health records", candidates["codex"][0]["matched"])
        old_metadata = self.metadata.read_bytes()
        bind(self.skill, "cross-medical", "health-card", "green")
        self.assertFalse(self.icon.is_symlink())
        self.assertEqual((self.icon.parent / "health-card.png").resolve(), self.library / "health-card.png")
        self.assertIn('"icon": cross-medical # keep\ncolor: green\n---\n正文\n', self.entry.read_text())
        self.assertEqual(self.metadata.read_bytes(), old_metadata.replace(b"./assets/code.png", b"./assets/health-card.png"))

    def test_lists_full_catalog_without_a_keyword(self):
        response = subprocess.check_output([
            sys.executable, str(SCRIPTS / "skill_icon_catalog.py"), "list", "--skill", str(self.skill),
        ], text=True)
        catalog = json.loads(response)
        self.assertEqual(catalog["cursor"], sorted(cursor_names()))
        self.assertEqual([icon["id"] for icon in catalog["codex"]], ["code", "health-card"])
        self.assertEqual(catalog["codex"][1]["description"], "心形与随访图。")
        self.assertEqual(Path(catalog["codex"][1]["file"]), self.library / "health-card.png")

    def test_replaces_removed_name_and_recovers_if_a_host_field_is_invalid(self):
        self.entry.write_text(self.entry.read_text().replace("code # keep", "deleted-icon # keep"))
        bind(self.skill, "cross-medical", "health-card", "green")
        old_entry = self.entry.read_bytes()
        selected = self.icon.parent / "health-card.png"
        old_icon = os.readlink(selected)
        self.metadata.write_text(self.metadata.read_text().replace("allow_implicit_invocation: true",
                                                                  "allow_implicit_invocation: false"))
        old_metadata = self.metadata.read_bytes()
        with self.assertRaisesRegex(ValueError, "互为相反"):
            bind(self.skill, "heart", "code", "red")
        self.assertEqual(self.entry.read_bytes(), old_entry)
        self.assertEqual(self.metadata.read_bytes(), old_metadata)
        self.assertEqual(os.readlink(selected), old_icon)
        self.assertFalse(self.icon.is_symlink())

    def test_codex_pngs_and_semantic_records_stay_in_sync(self):
        (self.library / "health-card.png").unlink()
        with self.assertRaisesRegex(ValueError, "缺图"):
            load_codex_catalog(self.library)
        shutil.copy2(self.library / "code.png", self.library / "health-card.png")
        self.catalog.write_text(self.catalog.read_text().replace('["健康随访", "health records"]', '[]'))
        with self.assertRaisesRegex(ValueError, "同义词"):
            load_codex_catalog(self.library)


if __name__ == "__main__":
    unittest.main()
