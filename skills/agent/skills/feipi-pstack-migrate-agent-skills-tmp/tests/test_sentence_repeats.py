from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from scan_sentence_repeats import read_sentences, report


class SentenceRepeatTests(unittest.TestCase):
    def test_real_review_paraphrase_is_recalled(self):
        source = (
            "- 已获条件式创建授权时，满足条件后进入 Governance。\n\n"
            "- 任务已经授权条件式创建时，满足约定条件再进入治理。\n"
        )
        pair, = report(source.encode())["pairs"]
        self.assertEqual(pair["relation"], "similar")
        self.assertEqual((pair["left"]["first_line"], pair["right"]["first_line"]), (1, 3))

    def test_distinct_stop_conditions_are_flagged_for_human_review(self):
        source = "有创建授权时在证据核对后写入草案。仅有复盘授权时在证据核对后交提案。\n"
        pair, = report(source.encode())["pairs"]
        self.assertEqual(pair["relation"], "similar")
        self.assertNotEqual(pair["left"]["text"], pair["right"]["text"])
        self.assertNotEqual(pair["left"]["id"], pair["right"]["id"])

    def test_first_pass_groups_low_overlap_read_only_rules_from_authoring(self):
        source = (
            "# 职责、入口与停点\n\n"
            "只读时交审计与改法，停在写回前。\n\n"
            "# 结构来源与职责交接\n\n"
            "仅获复盘授权停在提案。已获创建授权且条件满足时走治理。\n"
        )
        result = report(source.encode())
        self.assertEqual(result["pairs"], [])
        group, = result["rule_groups"]
        self.assertEqual(group["cue"], "read_only_boundary")
        self.assertEqual([item["first_line"] for item in group["sentences"]], [3, 7])
        self.assertNotIn("已获创建授权", group["sentences"][-1]["text"])

    def test_groups_reauthorization_with_the_controlled_action(self):
        source = (
            "移交后的推送需要再次明确放行。\n\n"
            "重新授权后才能写回候选。\n\n"
            "审计时列出授权依据。\n"
        )
        group, = report(source.encode())["rule_groups"]
        self.assertEqual(group["cue"], "authorized_action")
        self.assertEqual([item["first_line"] for item in group["sentences"]], [1, 3])

    def test_containment_is_recalled_when_extra_details_make_the_sentence_longer(self):
        source = "在实际宿主读取唯一 Skill 入口。若仓库中存在多个副本，先定位当前工作区再在实际宿主读取唯一 Skill 入口。"
        pair, = report(source.encode())["pairs"]
        self.assertEqual(pair["relation"], "contained")

    def test_tracks_quote_wrapped_prose_and_ignores_code_and_headings(self):
        source = (
            "# 保留实际入口的校验记录\n\n"
            "先核对 `agents/Foo.md`，\n再保留实际入口的校验记录。\n\n"
            "> 先核对 `agents/Foo.md`，再保留实际入口的校验记录。\n\n"
            "```md\n先核对 `agents/Foo.md`，再保留实际入口的校验记录。\n```\n"
        )
        pair, = report(source.encode())["pairs"]
        self.assertEqual(pair["relation"], "exact")
        self.assertEqual((pair["left"]["first_line"], pair["left"]["last_line"]), (3, 4))
        self.assertEqual((pair["right"]["first_line"], pair["right"]["kind"]), (6, "quote"))

    def test_description_and_table_cells_keep_their_sources(self):
        source = (
            "---\nname: task-review\ndescription: >-\n  核对当前任务的入口和权限。\n---\n"
            "| 路线 | 工作 |\n| --- | --- |\n| 交付 | 核对当前任务的入口和权限。 |\n"
        )
        pair, = report(source.encode())["pairs"]
        self.assertEqual((pair["left"]["kind"], pair["right"]["kind"]), ("description", "table"))
        self.assertEqual((pair["left"]["first_line"], pair["right"]["first_line"]), (4, 8))

    def test_periods_in_inline_markup_and_english_abbreviations(self):
        sentences = list(read_sentences(
            "Start with [the entry](https://example.com/rules.md) e.g. in `doc. md`. Use its real path.\n"
        ))
        self.assertEqual(len(sentences), 2)
        self.assertEqual(sentences[1].text, "Use its real path.")

    def test_cli_is_repeatable_and_binds_raw_bytes(self):
        raw = "\ufeff先获取实际入口才能验证。\r\n\r\n先获取实际入口才能验证。\r\n".encode()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "draft.md"
            path.write_bytes(raw)
            command = [sys.executable, str(SCRIPTS / "scan_sentence_repeats.py"), str(path)]
            first = subprocess.check_output(command)
            self.assertEqual(first, subprocess.check_output(command))
        self.assertEqual(json.loads(first)["input_sha256"], sha256(raw).hexdigest())
        self.assertEqual(json.loads(first)["pairs"][0]["relation"], "exact")


if __name__ == "__main__":
    unittest.main()
