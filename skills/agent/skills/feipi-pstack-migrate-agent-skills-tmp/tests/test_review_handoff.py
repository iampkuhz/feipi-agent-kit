from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_review_handoff import (
    MIGRATION_SKILL, check_record, check_route, current_rule_inputs, review_context, review_impact,
)
from codex_review_queue import routes


THREAD = "00000000-0000-0000-0000-000000000001"
OTHER_THREAD = "00000000-0000-0000-0000-000000000002"
FILE = "playbooks/shipping.md"
REVISION = "1" * 40
SCANNER = Path(__file__).resolve().parents[1] / "scripts" / "scan_upstream_terms.py"


class ReviewHandoffTests(unittest.TestCase):
    def test_dispatch_requires_reservation_in_the_active_window(self):
        block = "\n```json pstack-review-window\n{}\n```\n"
        ledger = self.register.read_text(encoding="utf-8")
        self.register.write_text(ledger + block.format(json.dumps({
            "batch": "fixture", "paused": False, "files": {},
        })), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "审阅窗口未预约"):
            self.check("dispatch")
        self.register.write_text(ledger + block.format(json.dumps({
            "batch": "fixture", "paused": False, "files": {FILE: {"status": "reserved"}},
        })), encoding="utf-8")
        self.check("dispatch")

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.register = self.root / "register.md"
        self.packet = self.root / "handoff.json"
        self.register.write_text(
            f"# 台账\n\n## 单文件会话配对\n\n"
            f"| `{FILE}` | `local` | `{THREAD}` | 整理中 |\n"
            f"| `playbooks/other.md` | `local` | `{OTHER_THREAD}` | 整理中 |\n",
            encoding="utf-8",
        )
        artifacts = {
            "original": self.artifact("original.md", "fixed source"),
            "interpretation": self.artifact("interpretation.md", "source reading"),
            "candidate": self.artifact(f"final/{FILE}", "candidate"),
            "review": self.artifact("review.md", "首个缺有效独立判定的 PR 划定本轮边界"),
        }
        hashes = {name: item["sha256"] for name, item in artifacts.items()}
        consumer = self.artifact("consumer.md", "actual caller")
        self.record = {
            "file": FILE, "host": "local", "thread": THREAD,
            "rule_inputs": current_rule_inputs(),
            "upstream": f"{REVISION}:pstack/skills/poteto-mode/{FILE}",
            "plan": {
                "author": "author", "writer": "author", "shared_checker": "checker",
                "mode": "parallel",
                "groups": [{"id": "first", "owner": "reviewer-a"}, {"id": "second", "owner": "reviewer-b"}],
                "first_draft": {
                    "original": artifacts["original"], "interpretation": artifacts["interpretation"],
                    "candidate": self.artifact(f"first/{FILE}", "first draft"),
                },
            },
            "artifacts": artifacts,
            "consumers": {"caller": consumer},
            "group_runs": {
                "first": self.run_record("reviewer-a", "12:00", "12:05"),
                "second": self.run_record("reviewer-b", "12:04", "12:08"),
            },
            "checks": {
                "readthrough": self.receipt("independent-reader", deepcopy(hashes)),
                "delivery": self.receipt("checker", deepcopy(hashes)),
                "entry": self.receipt("runner", {"candidate": hashes["candidate"], "caller": consumer["sha256"]}),
            },
            "sentence_review": {
                "status": "passed",
                "reports": {name: self.sentence_report(name, hashes[name])
                            for name in ("candidate", "interpretation", "review")},
                "evidence": self.artifact("sentence-review.md", "复核句对和 Token 准出")["path"],
            },
        }
        self.set_skill_audit([], [])
        self.record["reference_review"] = {
            **self.receipt("reference-reviewer", self.record["skill_calls"]["inputs"].copy()),
            "calls": [], "mentions": [], "remaining_restatements": [],
        }
        self.set_growth_report()

    def artifact(self, path, value):
        actual = self.root / path
        actual.parent.mkdir(parents=True, exist_ok=True)
        actual.write_text(value, encoding="utf-8")
        return {"path": path, "sha256": sha256(actual.read_bytes()).hexdigest()}

    def receipt(self, owner, inputs):
        evidence = self.artifact(f"{owner}.md", "observations")["path"]
        return {"owner": owner, "evidence": evidence, "status": "passed", "inputs": inputs}

    def sentence_report(self, name, digest, scanner="a" * 64):
        return self.artifact(f"{name}-sentences.json", json.dumps({
            "check": "sentence-repeats", "input_sha256": digest, "scanner_sha256": scanner,
            "sentence_count": 1, "pairs": [],
        }))

    def run_record(self, owner, start, end):
        evidence = self.artifact(f"{owner}.md", "group result")["path"]
        return {"owner": owner, "evidence": evidence, "started_at": f"2026-11-30T{start}:00+08:00",
                "finished_at": f"2026-11-30T{end}:00+08:00"}

    def check(self, stage):
        self.packet.write_text(json.dumps(self.record), encoding="utf-8")
        check_record(self.register, self.packet, stage)

    def set_growth_report(self, english=100, chinese=100, groups=None, shorter=None):
        artifacts = self.record["artifacts"]
        spans = {name: [1, len((self.root / artifacts[name]["path"]).read_text().splitlines())]
                 for name in ("original", "candidate")}
        report = {
            "encoding": "o200k_base", "tiktoken_version": "0.12.0",
            "input_sha256": {name: artifacts[name]["sha256"] for name in spans},
            "total": {"english": english, "chinese": chinese},
            "groups": groups if groups is not None else [{
                "title": "正文", "english": english, "chinese": chinese,
                "english_lines": spans["original"], "chinese_lines": spans["candidate"],
            }],
        }
        if shorter is not None:
            report["shorter"] = shorter
        growth = {"owner": "independent-reader", "additions": [],
                  "counts": self.artifact("counts.json", json.dumps(report))}
        self.record["sentence_review"]["growth"] = growth
        return growth

    def growth_case(self):
        return {"scenario": "在有待定输入和授权的真实入口延续已有任务",
                "alternative": "只保留原来会打开的简报文件入口",
                "outcome": "同一输入下新稿与旧稿都核对回执，新稿在不读简报文件时仍能正确停步",
                "evidence": self.artifact("growth-evidence.md", "同入口记录和实际读链")}

    def test_growth_requires_each_added_group_even_when_the_file_shrank(self):
        self.set_reference_example("核对回执。\n需要确认时保留检查点。")
        self.record["reference_review"]["calls"] = []
        growth = self.set_growth_report(chinese=80, groups=[
            {"title": "原动作", "english": 100, "chinese": 60,
             "english_lines": [1, 1], "chinese_lines": [1, 1]},
            {"title": "停点", "english": 0, "chinese": 20,
             "english_lines": None, "chinese_lines": [2, 2]},
        ])
        with self.assertRaisesRegex(ValueError, "新增组 停点 缺必要性证据"):
            self.check("review")
        growth["additions"] = [{"lines": [2, 2], **self.growth_case()}]
        self.check("review")
        self.artifact("growth-evidence.md", "证据已变化")
        with self.assertRaisesRegex(ValueError, "新增条款 指纹不符"):
            self.check("review")

    def test_growth_thresholds_require_explanations_and_a_measured_shorter_candidate(self):
        self.set_growth_report(chinese=124)
        self.check("review")
        growth = self.set_growth_report(chinese=125)
        with self.assertRaisesRegex(ValueError, "增长达到 25%"):
            self.check("review")
        growth["positive_groups"] = {"正文": "原文两项例外在中文中分别写出，省略第二项会在回执过期时误执行"}
        self.check("review")

        for percentage, shorter in ((150, None), (150, 110), (200, 125)):
            with self.subTest(percentage=percentage, shorter=shorter):
                alternative = (None if shorter is None else
                               {**self.artifact("shorter.md", "保留回执入口并缩减说明"), "tokens": shorter})
                growth = self.set_growth_report(chinese=percentage, shorter=alternative)
                growth["positive_groups"] = {"正文": "验证简案后仍需要说明缺回执时的停点"}
                if shorter is None:
                    with self.assertRaisesRegex(ValueError, "增长达到 50%"):
                        self.check("review")
                    continue
                with self.assertRaisesRegex(ValueError, "更短候选对照须说明"):
                    self.check("review")
                growth["comparison"] = self.growth_case()
                with self.assertRaisesRegex(ValueError, "须指出更短候选"):
                    self.check("review")
                growth["comparison"]["disadvantage"] = "lost-behavior"
                if percentage == 200:
                    with self.assertRaisesRegex(ValueError, "增长达到 100% 的相邻场景"):
                        self.check("review")
                    growth["comparison"]["adjacent"] = {
                        **self.growth_case(), "scenario": "已持有有效回执的普通接续",
                        "evidence": self.artifact("growth-adjacent.md", "普通接续走原决策路径"),
                    }
                self.check("review")

    def test_review_context_surfaces_growth_before_the_final_gate(self):
        growth = self.set_growth_report(chinese=150)
        growth["positive_groups"] = {"正文": "先说明两处停点，避免无回执失去检查点"}
        self.packet.write_text(json.dumps(self.record))
        result = review_context(self.register, self.packet)["growth"]
        self.assertEqual(result["status"], "pending")
        self.assertIn("更短候选", result["reason"])

    def set_skill_audit(self, lines, occurrences, source_hash=None):
        inputs = {name: self.record["artifacts"][name]["sha256"] for name in ("original", "candidate")}
        scan = self.artifact("skill-scan.json", json.dumps({
            "check": "upstream-terms",
            "input_sha256": source_hash if source_hash is not None else inputs["original"],
            "scanner_sha256": sha256(SCANNER.read_bytes()).hexdigest(),
            "revision": REVISION,
            "blobs": 2,
            "entry_count": 5,
            "lines": lines,
        }))
        self.record["skill_calls"] = {
            "version": 1, "status": "passed", "owner": "independent-reader", "inputs": inputs, "scan": scan,
            "evidence": self.artifact("skill-calls.md", "复核目标身份、执行处和流程边界")["path"],
            "occurrences": occurrences,
        }

    def set_skill_example(self, candidate, source="Use architect.", hits=None, occurrences=None):
        original = self.artifact("new-original.md", source)
        self.record["artifacts"]["original"] = original
        self.record["plan"]["first_draft"]["original"] = original
        self.record["artifacts"]["candidate"] = self.artifact(f"final/{FILE}", candidate)
        if hits is None:
            hits = [{"column": 5, "form": "architect", "targets": [
                {"kind": "skill-id", "label": "architect", "path": "pstack/skills/architect/SKILL.md"},
            ]}]
        if occurrences is None:
            occurrences = [{
                "source_line": 1, "source_column": 5, "source_text": "architect",
                "kind": "independent", "reason": "设计 Skill 维护比较方法，调用者承接交付前置",
                "candidate": [{"line": 1, "id": "feipi-engineering-design", "state": "reserved"}],
            }]
        self.set_skill_audit([{"line": 1, "hits": hits}], occurrences)

    def test_verified_handoff_passes_all_stages(self):
        for stage in ("dispatch", "plan", "review"):
            self.check(stage)

    def test_same_evidence_can_be_used_under_a_different_registered_path(self):
        for file in ("SKILL.md", "references/decision.md"):
            with self.subTest(file=file):
                self.register.write_text(
                    f"# 台账\n\n## 单文件会话配对\n\n| `{file}` | `local` | `{THREAD}` | 整理中 |\n",
                    encoding="utf-8",
                )
                self.record["file"] = file
                self.record["plan"]["first_draft"]["candidate"] = self.artifact(f"first/{file}", "first draft")
                self.record["artifacts"]["candidate"] = self.artifact(f"final/{file}", "candidate")
                for stage in ("dispatch", "plan", "review"):
                    self.check(stage)

    def test_dispatch_rejects_another_files_session(self):
        self.record["thread"] = OTHER_THREAD
        with self.assertRaisesRegex(ValueError, "必须由台账配对"):
            self.check("dispatch")

    def test_dispatch_rejects_duplicate_session_pair(self):
        with self.register.open("a", encoding="utf-8") as register:
            register.write(f"| `playbooks/duplicate.md` | `local` | `{THREAD}` | 整理中 |\n")
        with self.assertRaisesRegex(ValueError, "重复配对"):
            self.check("dispatch")

    def test_plan_rejects_parallel_claim_with_one_owner(self):
        self.record["plan"]["groups"][1]["owner"] = "reviewer-a"
        with self.assertRaisesRegex(ValueError, "须有不同执行者"):
            self.check("plan")

    def test_plan_rejects_unfrozen_interpretation(self):
        self.artifact("interpretation.md", "later interpretation")
        with self.assertRaisesRegex(ValueError, "首稿冻结 指纹不符"):
            self.check("plan")

    def test_parallel_requires_actual_overlap_and_serial_requires_a_reason(self):
        self.record["group_runs"]["second"]["started_at"] = "2026-11-30T12:05:00+08:00"
        with self.assertRaisesRegex(ValueError, "未显示.*实际重叠"):
            self.check("review")
        self.record["plan"]["mode"] = "serial"
        with self.assertRaisesRegex(ValueError, "缺少实际原因"):
            self.check("review")
        self.record["plan"]["serial_reason"] = "两组对同一必读引用的修改需要先后核对"
        self.check("review")

    def test_review_rejects_missing_group_receipt(self):
        del self.record["group_runs"]["second"]
        with self.assertRaisesRegex(ValueError, "回执与派工范围不一致"):
            self.check("review")

    def test_review_does_not_allow_rebinding_a_different_source_after_freeze(self):
        self.record["artifacts"]["original"] = self.artifact("rewritten-source.md", "new source")
        self.set_skill_audit([], [])
        self.check("skill-calls")
        with self.assertRaisesRegex(ValueError, "交审原件与首稿冻结的原件指纹不一致"):
            self.check("review")

    def test_changed_review_conclusion_requires_a_new_readthrough(self):
        edit = self.artifact("review.md", "首个未取得有效独立通过结论的 PR 划定本轮边界")
        self.record["artifacts"]["review"] = edit
        self.record["checks"]["delivery"]["inputs"]["review"] = edit["sha256"]
        with self.assertRaisesRegex(ValueError, "readthrough 证据未绑定当前版本"):
            self.check("review")
        self.record["checks"]["readthrough"]["inputs"]["review"] = edit["sha256"]
        with self.assertRaisesRegex(ValueError, "句级查重报告未绑定终稿：review"):
            self.check("review")
        self.record["sentence_review"]["reports"]["review"] = self.sentence_report("review", edit["sha256"])
        self.check("review")

    def test_review_requires_sentence_review_and_plan_still_passes(self):
        del self.record["sentence_review"]
        self.check("plan")
        with self.assertRaisesRegex(ValueError, "缺少单文件句级查重"):
            self.check("review")

    def test_review_requires_skill_call_audit_but_plan_does_not(self):
        del self.record["skill_calls"]
        self.check("plan")
        with self.assertRaisesRegex(ValueError, "缺少 v1 跨 Skill 引用审计"):
            self.check("review")

    def test_skill_calls_requires_named_owner_on_standalone_audit(self):
        del self.record["skill_calls"]["owner"]
        with self.assertRaisesRegex(ValueError, "缺少复核人"):
            self.check("skill-calls")

    def test_skill_calls_owner_cannot_be_the_author_or_writer(self):
        self.record["plan"]["writer"] = "writer"
        for stage, owner in (("review", "author"), ("review", " writer "),
                             ("skill-calls", "author"), ("skill-calls", "writer")):
            with self.subTest(stage=stage, owner=owner):
                self.record["skill_calls"]["owner"] = owner
                with self.assertRaisesRegex(ValueError, "独立核验者"):
                    self.check(stage)

    def test_skill_calls_can_check_a_pair_without_route_or_other_receipts(self):
        self.set_skill_example("用 `$feipi-engineering-design` 定下设计。")
        for field in ("host", "thread", "plan", "group_runs", "checks", "sentence_review"):
            del self.record[field]
        self.packet.write_text(json.dumps(self.record), encoding="utf-8")
        check_record(None, self.packet, "skill-calls")

    def test_independent_skill_missing_marker_or_inline_migration_status_fails(self):
        for candidate, line, message in (
            ("先用 architect 确定设计。", 1, "缺少单反引号"),
            ("先用 $feipi-engineering-design（待接通）。", 1, "缺少单反引号"),
            ("先用 ``$feipi-engineering-design``（待接通）。", 1, "缺少单反引号"),
            ("示例 `` 内部展示 `$feipi-engineering-design`，待接通 ``。", 1, "缺少单反引号"),
            ("<!-- `$feipi-engineering-design`（待接通） -->", 1, "缺少单反引号"),
            ("~~~md\n`$feipi-engineering-design`（待接通）\n~~~", 2, "正文行号"),
            ("先用 `$feipi-engineering-design`（待接通）确定设计。", 1, "应记入审阅证据"),
            ("先用 `$feipi-engineering-design`（尚未接通）确定设计。", 1, "应记入审阅证据"),
        ):
            with self.subTest(candidate=candidate):
                self.set_skill_example(candidate)
                self.record["skill_calls"]["occurrences"][0]["candidate"][0]["line"] = line
                with self.assertRaisesRegex(ValueError, message):
                    self.check("skill-calls")

    def test_available_and_canonical_upstream_search_markers(self):
        self.set_skill_example("先调用 `$architect`。")
        reference = self.record["skill_calls"]["occurrences"][0]["candidate"][0]
        reference.update(id="architect", state="available")
        self.check("skill-calls")
        self.set_skill_example("先调用 `$architect`（上游 Skill，待接通）。")
        reference = self.record["skill_calls"]["occurrences"][0]["candidate"][0]
        reference.update(id="architect", state="upstream-search")
        with self.assertRaisesRegex(ValueError, "应记入审阅证据"):
            self.check("skill-calls")
        reference.update(id="arena", state="upstream-search")
        with self.assertRaisesRegex(ValueError, "须使用对应独立 Skill 的准确名称"):
            self.check("skill-calls")
        self.set_skill_example("先调用 `$architect`。")
        self.record["skill_calls"]["occurrences"][0]["candidate"][0].update(id="architect", state="upstream-search")
        self.check("skill-calls")

    def test_candidate_and_source_changes_invalidate_skill_audit(self):
        self.set_skill_example("先用 `$feipi-engineering-design`（待接通）。")
        self.record["artifacts"]["candidate"] = self.artifact(f"final/{FILE}", "换一版候选")
        with self.assertRaisesRegex(ValueError, "未绑定实际原件和候选"):
            self.check("skill-calls")
        original_hash = self.record["artifacts"]["original"]["sha256"]
        self.record["artifacts"]["original"] = self.artifact("new-original.md", "A changed source.")
        self.set_skill_audit([], [], source_hash=original_hash)
        with self.assertRaisesRegex(ValueError, "扫描未绑定实际原件"):
            self.check("skill-calls")

    def test_possible_call_must_be_classified_even_when_report_claims_no_calls(self):
        self.set_skill_example("普通提及。", occurrences=[])
        with self.assertRaisesRegex(ValueError, "尚未分类.*architect"):
            self.check("skill-calls")
        for kind, source in (("mention", "The architect reviewed the plan."),
                             ("mention", "She improved her **architect** skill."),
                             ("mention", "The **architect** skill was listed in the old guide."),
                             ("internal", "Read `playbooks/architect.md`.")):
            with self.subTest(kind=kind, source=source):
                column = source.index("architect") + 1
                self.set_skill_example("保留对应的来源或包内读取。", source=source, hits=[{
                    "column": column, "form": "architect", "targets": [{
                        "kind": "skill-id", "label": "architect", "path": "pstack/skills/architect/SKILL.md",
                    }],
                }], occurrences=[{
                    "source_line": 1, "source_column": column, "source_text": "architect",
                    "kind": kind, "reason": "同名命中在原句指向包内路径或普通名词",
                }])
                self.check("skill-calls")

    def test_explicit_skill_cannot_be_reclassified_to_drop_its_marker(self):
        identity = "principle-sequence-verifiable-units"
        for source, term in (
            ("One PR is one change with its own evidence (the **sequence-verifiable-units** principle skill).",
             "sequence-verifiable-units"),
            ("Check each item per the `sequence-verifiable-units`\nprinciple skill.", "sequence-verifiable-units"),
            ("Apply the sequence-verifiable-units principle skill.", "sequence-verifiable-units"),
            ("Consult the skill **sequence-verifiable-units**.", "sequence-verifiable-units"),
            ("Vet the plan with the **sequence-verifiable-units** skill.", "sequence-verifiable-units"),
            (f"Apply `${identity}` before continuing.", f"${identity}"),
        ):
            with self.subTest(source=source):
                column = source.index(term) + 1
                hit = {"column": column, "form": term, "targets": [{
                    "kind": "skill-short" if term.startswith("sequence-") else "skill-id",
                    "label": term.removeprefix("$"), "path": f"pstack/skills/{identity}/SKILL.md",
                }]}
                occurrence = {"source_line": 1, "source_column": column, "source_text": term,
                              "reason": "原句点名独立 Skill，但本地条目也覆盖部分行为"}
                for kind in ("mention", "internal"):
                    with self.subTest(kind=kind):
                        self.set_skill_example("先读本地原则条目。", source=source, hits=[hit],
                                               occurrences=[dict(occurrence, kind=kind)])
                        with self.assertRaisesRegex(ValueError, "原件 L1:.*明确指向独立 Skill"):
                            self.check("skill-calls")

                occurrence.update(kind="independent", candidate=[{
                    "line": 1, "id": identity, "state": "upstream-search",
                }])
                self.set_skill_example("先读本地原则条目。", source=source, hits=[hit], occurrences=[occurrence])
                with self.assertRaisesRegex(ValueError, "缺少单反引号"):
                    self.check("skill-calls")
                self.set_skill_example(f"调用 `${identity}`。",
                                       source=source, hits=[hit], occurrences=[occurrence])
                self.check("skill-calls")

    def test_full_principle_id_and_short_alias_at_same_place_need_one_classification(self):
        path = "pstack/skills/principle-model-the-domain/SKILL.md"
        self.set_skill_example(
            "调用 `$principle-model-the-domain`。",
            source="Use principle-model-the-domain.",
            hits=[
                {"column": 5, "form": "principle-model-the-domain", "targets": [
                    {"kind": "skill-id", "label": "principle-model-the-domain", "path": path},
                ]},
                {"column": 15, "form": "model-the-domain", "targets": [
                    {"kind": "skill-short", "label": "model-the-domain", "path": path},
                ]},
            ],
            occurrences=[{
                "source_line": 1, "source_column": 5, "source_text": "principle-model-the-domain",
                "kind": "independent", "reason": "独立原则声明及调用已核",
                "candidate": [{"line": 1, "id": "principle-model-the-domain", "state": "upstream-search"}],
            }],
        )
        self.check("skill-calls")

    def test_review_rejects_mixed_scanner_versions(self):
        digest = self.record["artifacts"]["candidate"]["sha256"]
        self.record["sentence_review"]["reports"]["candidate"] = self.sentence_report("candidate", digest, "b" * 64)
        with self.assertRaisesRegex(ValueError, "同一版扫描器"):
            self.check("review")

    def test_scan_alone_does_not_pass_sentence_review(self):
        del self.record["sentence_review"]["status"]
        with self.assertRaisesRegex(ValueError, "Token 准出还未通过"):
            self.check("review")

    def set_reference_example(self, text, target=True):
        candidate = self.artifact(f"final/{FILE}", text)
        self.record["artifacts"]["candidate"] = candidate
        for check in self.record["checks"].values():
            check["inputs"]["candidate"] = candidate["sha256"]
        self.record["sentence_review"]["reports"]["candidate"] = self.sentence_report("candidate", candidate["sha256"])
        self.set_growth_report()
        self.set_skill_audit([], [])
        call = {"line": 1, "ref": "playbooks/prototype.md", "caller_rule": "有未决问题才读目标",
                "active": "读 Prototype 第 1–2 行后才定方案", "inactive": "改法明确，直接结束",
                "added_basis": "本地测试确立独立原型入口"}
        if target:
            call.update(target=self.artifact("final/playbooks/prototype.md",
                        "### Prototype\n先在独占目录制作两种一次性原型并用真实入口比较两者输出。\n"),
                        lines=[[1, 2]])
        else:
            call["missing"] = "报告缺 Prototype 并停在选型前"
        self.record["reference_review"] = {
            **self.receipt("reference-reviewer", self.record["skill_calls"]["inputs"].copy()),
            "calls": [call], "mentions": [], "remaining_restatements": [],
        }
        if target:
            self.set_read_cost(call, "playbooks/prototype.md")
        return call

    def set_review_text(self, text):
        review = self.artifact("review.md", text)
        self.record["artifacts"]["review"] = review
        for key in ("readthrough", "delivery"):
            self.record["checks"][key]["inputs"]["review"] = review["sha256"]
        self.record["sentence_review"]["reports"]["review"] = self.sentence_report("review", review["sha256"])

    def set_read_cost(self, call, target, *, source=FILE):
        reason = "普通路径可直接结束，命中当前决定时才查目标；改前与改后读链见回执。"
        self.set_review_text(reason)

        def trace(name, reads):
            return {
                "evidence": self.artifact(f"{name}-trace.json", json.dumps({"reads": reads})),
                "reads": reads, "tokens": 35 * len(reads), "serial_reads": len(reads) - 1, "kind": "fixture",
            }

        call["read_cost"] = {
            "scenario": "需要确定下一步", "review_line": 1, "reason": reason,
            "sample": {"basis": "从已加载当前文件的三条正常任务选样",
                       "tasks": {"需要确定下一步": True, "只汇报已确认范围": False, "检查已有结果": False}},
            "trigger": (self.root / self.record["artifacts"]["candidate"]["path"]).read_text().splitlines()[0]
            .split("`", 1)[0].split("[", 1)[0].strip(),
            "before": trace("before", [source]),
            "after": trace("after", [source, target]),
            "inactive": {"scenario": "只汇报已确认范围", **trace("inactive", [source])},
        }
        return call["read_cost"]

    def set_reference_origin(self, text):
        original = self.artifact("original.md", text)
        self.record["artifacts"]["original"] = original
        self.record["plan"]["first_draft"]["original"] = original
        for key in ("readthrough", "delivery"):
            self.record["checks"][key]["inputs"]["original"] = original["sha256"]
        self.set_skill_audit([], [])
        self.set_growth_report()
        self.record["reference_review"]["inputs"] = self.record["skill_calls"]["inputs"].copy()

    def test_review_context_shows_pending_stale_and_bounded_checks(self):
        intake = f"{MIGRATION_SKILL}/references/intake.md"
        self.record["rule_inputs"][intake] = "0" * 64
        del self.record["checks"]["delivery"]
        readthrough = self.record["checks"]["readthrough"]
        readthrough["inputs"]["review"] = "0" * 64
        (self.root / readthrough["evidence"]).unlink()
        entry = self.record["checks"]["entry"]
        entry["status"] = "bounded"
        entry["limit"] = "只覆盖本地夹具"
        self.packet.write_text(json.dumps(self.record), encoding="utf-8")

        result = review_context(self.register, self.packet)
        self.assertEqual(result["candidate_sha256"], self.record["artifacts"]["candidate"]["sha256"])
        self.assertEqual(result["changed_rules"], [intake])
        self.assertEqual(result["checks"]["delivery"], {"status": "pending"})
        self.assertFalse(result["checks"]["readthrough"]["inputs_match"])
        self.assertFalse(result["checks"]["readthrough"]["evidence_available"])
        self.assertTrue(result["checks"]["entry"]["inputs_match"])
        self.assertTrue(result["checks"]["entry"]["evidence_available"])
        self.assertEqual(result["checks"]["entry"]["status"], "bounded")
        self.assertEqual(result["checks"]["entry"]["limit"], "只覆盖本地夹具")
        self.assertNotIn("observations", json.dumps(result))
        self.assertNotIn("approval", result)

    def test_review_context_requires_the_current_file_pairing(self):
        self.record["thread"] = OTHER_THREAD
        self.packet.write_text(json.dumps(self.record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "须由台账配对"):
            review_context(self.register, self.packet)

    def test_review_impact_only_reopens_bindings_that_changed(self):
        previous = self.root / "previous.json"
        previous.write_text(json.dumps(self.record), encoding="utf-8")
        intake = f"{MIGRATION_SKILL}/references/intake.md"
        for change, expected in (
            ("intake", ([], [], [intake], [])),
            ("candidate", (["candidate"], [], [], ["readthrough", "entry", "delivery"])),
            ("consumer", ([], ["caller"], [], ["entry"])),
            ("review", (["review"], [], [], ["readthrough", "delivery"])),
        ):
            with self.subTest(change=change):
                packet = deepcopy(self.record)
                if change == "intake":
                    packet["rule_inputs"][intake] = "0" * 64
                elif change == "consumer":
                    packet["consumers"]["caller"] = self.artifact("next/consumer.md", "changed caller")
                else:
                    name = f"next/{FILE}" if change == "candidate" else "next/review.md"
                    packet["artifacts"][change] = self.artifact(name, "changed content")
                self.packet.write_text(json.dumps(packet), encoding="utf-8")
                impact = review_impact(previous, self.packet)
                self.assertEqual(tuple(impact[key] for key in (
                    "changed_artifacts", "changed_consumers", "changed_rules", "rebind_checks"
                )), expected)
                self.assertEqual(set(impact["unchanged_check_inputs"]),
                                 {"readthrough", "entry", "delivery"} - set(expected[-1]))

    def test_review_impact_rejects_stale_artifact_hashes(self):
        previous = self.root / "previous.json"
        previous.write_text(json.dumps(self.record), encoding="utf-8")
        self.artifact(f"final/{FILE}", "candidate changed after freeze")
        with self.assertRaisesRegex(ValueError, "指纹不符"):
            review_impact(previous, previous)

    def test_normal_stages_reject_a_stale_migration_skill_or_workflow(self):
        for relative in ("SKILL.md", "agents/openai.yaml", "references/intake.md", "references/candidate.md",
                         "references/handoff.md", "references/batch.md"):
            path = f"{MIGRATION_SKILL}/{relative}"
            with self.subTest(path=path):
                self.record["rule_inputs"] = current_rule_inputs()
                self.record["rule_inputs"][path] = "0" * 64
                for stage in ("dispatch", "plan", "review"):
                    with self.assertRaisesRegex(ValueError, "规约指纹已过期"):
                        self.check(stage)

    def test_project_register_pairs_work_for_queue_and_handoff(self):
        main = "00000000-0000-0000-0000-000000000003"
        self.register.write_text(
            self.register.read_text(encoding="utf-8").replace(
                "## 单文件会话配对\n\n", f"## 单文件会话配对\n\n本机总控会话为 `{main}`\n\n"
            ),
            encoding="utf-8",
        )
        with patch("codex_review_queue.REGISTER", self.register):
            coordinator, children = routes()
        self.assertEqual(coordinator, main)
        self.assertEqual(children, {THREAD: FILE, OTHER_THREAD: "playbooks/other.md"})
        for thread, file in children.items():
            with self.subTest(file=file):
                check_route(self.register, file, "local", thread)

    def test_rule_inputs_bind_verification_rules_without_binding_live_project_state(self):
        inputs = current_rule_inputs()
        self.assertIn(f"{MIGRATION_SKILL}/references/verification.md", inputs)
        self.assertIn(f"{MIGRATION_SKILL}/references/glossary.csv", inputs)
        self.assertIn(f"{MIGRATION_SKILL}/scripts/load_glossary_terms.py", inputs)
        self.assertNotIn("docs/maintenance/pstack/skill-migration-followups.md", inputs)
        self.assertNotIn("docs/maintenance/pstack/file-review-register.md", inputs)

    def test_reference_review_preserves_source_sql_identity_and_rejects_deletion(self):
        ref = "sql/reconcile.sql"
        call = self.set_reference_example(f"金额待核对时，先读 `{ref}`。")
        self.set_reference_origin("When reconciliation is needed, read sql/reconcile.sql.")
        call.update(ref=ref, source_line=1, source_ref=ref, lines=[[1, 1]],
                    target=self.artifact(f"final/{ref}", "SELECT 1;\n"))
        self.check("review")
        self.set_reference_example("金额待核对时，按原渠道查询。")
        self.record["reference_review"]["calls"] = []
        with self.assertRaisesRegex(ValueError, "原件 L1 sql/reconcile.sql 缺候选引用"):
            self.check("review")

    def test_reference_scope_keeps_whole_document_and_preserves_a_source_section(self):
        ref = "playbooks/prototype.md"
        call = self.set_reference_example(f"先读 `{ref}` L1 核对「Prototype」，只读第 3–5 步。")
        self.set_reference_origin(f"Settle open questions by prototype, per `{ref}`.")
        call.update(source_line=1, source_ref=ref)
        with self.assertRaisesRegex(ValueError, "整份引用缩窄"):
            self.check("review")
        self.set_reference_origin(f"Use steps 3–5 of `{ref}`.")
        self.check("review")

    def test_project_sql_read_only_trigger_keeps_original_target(self):
        ref = "queries/report.sql"
        call = self.set_reference_example(f"核对报表时，只读项目根的 `{ref}`。")
        self.set_reference_origin(f"When checking the report, only read `{ref}`.")
        call.update(ref=ref, source_line=1, source_ref=ref, lines=[[1, 1]],
                    project_root="demo", target=self.artifact(f"demo/{ref}", "SELECT 1;\n"))
        self.check("review")
        call["source_ref"] = "queries/another.sql"
        self.set_reference_origin("When checking the report, only read `queries/another.sql`.")
        with self.assertRaisesRegex(ValueError, "目标定位变更缺少迁移依据"):
            self.check("review")

    def test_external_component_uses_exact_marker_and_leaves_target_method_in_docs(self):
        ref = "example-render"
        method = "先生成隔离输入再调用逐页导出并逐份确认结果。"
        call = self.set_reference_example(f"需要出图时调用 `{ref}`。\n{method}")
        self.set_reference_origin(f"When export is needed, use {ref}.")
        call.update(ref=ref, kind="external", source_line=1, source_ref=ref, lines=[[1, 1]],
                    target=self.artifact("external/render-help.md", method))
        with self.assertRaisesRegex(ValueError, "复述执行引用目标"):
            self.check("review")
        call = self.set_reference_example(f"需要出图时调用 `{ref}`。")
        self.set_reference_origin(f"When export is needed, use {ref}.")
        call.update(ref=ref, kind="external", source_line=1, source_ref=ref, lines=[[1, 1]],
                    target=self.artifact("external/render-help.md", method))
        self.check("review")

    def test_source_sql_as_plain_mention_requires_a_reason_but_not_a_call(self):
        ref = "sql/reconcile.sql"
        self.set_reference_origin(f"Release notes mention the retired {ref}.")
        self.record["reference_review"]["mentions"] = [
            {"source_line": 1, "source_ref": ref, "reason": "历史版本说明，当前没有读取或执行条件"},
        ]
        self.check("review")

    def test_review_requires_delete_trial_for_nested_playbook(self):
        self.set_reference_example("有未决问题先读 `playbooks/prototype.md` 的「Prototype」再定方案。")
        self.check("review")
        del self.record["reference_review"]
        with self.assertRaisesRegex(ValueError, "缺少通过的执行引用删项复核"):
            self.check("review")

    def test_review_requires_read_cost_for_an_outsourced_principle_index(self):
        ref = "references/principles.md"
        call = self.set_reference_example(f"需要指导本轮权限决定时读 `{ref}` 选择原则。")
        self.set_reference_origin("Read the leaf skill in full for any principle you apply. Each entry names when it applies.")
        call.update(ref=ref, target=self.artifact(f"final/{ref}", "## 原则\n完成前验证实际产物。\n"))
        cost = self.set_read_cost(call, ref)
        self.check("review")

        for omitted, expected in (
            ("reason", "缺本版审阅稿中的拆分理由"),
            ("before", "改前 缺实际读链"),
            ("after", "改后 缺实际读链"),
            ("trigger", "缺当前文件中的分支触发条件"),
        ):
            with self.subTest(omitted=omitted):
                call["read_cost"] = {key: value for key, value in cost.items() if key != omitted}
                with self.assertRaisesRegex(ValueError, expected):
                    self.check("review")
        call["read_cost"] = {**cost, "trigger": "未写进实际稿件的适用条件"}
        with self.assertRaisesRegex(ValueError, "缺当前文件中的分支触发条件"):
            self.check("review")
        self.set_review_text(f"索引移到 {ref}。")
        call["read_cost"] = cost
        with self.assertRaisesRegex(ValueError, "缺本版审阅稿中的拆分理由"):
            self.check("review")
        del call["read_cost"]
        with self.assertRaisesRegex(ValueError, "references/principles.md 缺拆分理由和实际读链"):
            self.check("review")

    def test_review_checks_each_read_path_and_its_evidence(self):
        ref = "references/principles.md"
        call = self.set_reference_example(f"作决定前读 `{ref}` 选择原则。")
        call.update(ref=ref, target=self.artifact(f"final/{ref}", "## 原则\n完成前验证实际产物。\n"))
        cost = self.set_read_cost(call, ref)
        cost["after"]["reads"] = [FILE, "references/benchmark.md"]
        with self.assertRaisesRegex(ValueError, "改后读链未到达本条目标"):
            self.check("review")
        cost["after"]["reads"] = [FILE, ref]
        cost["after"]["kind"] = "observed"
        with self.assertRaisesRegex(ValueError, "须按同一实跑或夹具口径"):
            self.check("review")
        cost["after"]["kind"] = "fixture"
        cost["inactive"]["reads"] += ["./references/principles.md"]
        with self.assertRaisesRegex(ValueError, "未命中场景仍读取本条目标"):
            self.check("review")
        cost["inactive"]["reads"] = [FILE]
        cost["sample"]["tasks"]["检查已有结果"] = True
        with self.assertRaisesRegex(ValueError, "至少一半的任务需要"):
            self.check("review")
        cost["sample"]["tasks"]["检查已有结果"] = False
        self.artifact(cost["after"]["evidence"]["path"], "frozen trace was replaced")
        with self.assertRaisesRegex(ValueError, "指纹不符"):
            self.check("review")

    def test_read_cost_allows_majority_and_tie_inline(self):
        call = self.set_reference_example("方案未定时读 `playbooks/prototype.md`。")
        cost = self.set_read_cost(call, "playbooks/prototype.md")
        cost["sample"]["tasks"]["检查已有结果"] = True
        cost["line"] = 1
        self.set_reference_example("方案未定时先核对真实限制。", target=False)
        self.record["reference_review"].update(calls=[], inline_read_cost=[cost])
        self.check("review")
        del cost["sample"]["tasks"]["检查已有结果"]
        self.check("review")
        cost["sample"]["tasks"]["检查已有结果"] = False
        with self.assertRaisesRegex(ValueError, "低于一半的任务需要"):
            self.check("review")

    def test_all_investigations_can_read_a_verified_shared_contract(self):
        ref = "references/project-context.md"
        call = self.set_reference_example(f"取证前整读 `{ref}`。")
        call.update(ref=ref, target=self.artifact(f"final/{ref}", "## 目标项目\n按当前 checkout 核取证路径。\n"))
        cost = self.set_read_cost(call, ref)
        cost["sample"]["tasks"] = {"可识别的调查": True, "入口有歧义的调查": True}
        cost["scenario"] = "可识别的调查"
        del cost["trigger"], cost["inactive"]
        with self.assertRaisesRegex(ValueError, "至少一半的任务需要"):
            self.check("references")

        reason = "项目身份和证据路径由不同路线共享维护。"
        self.set_review_text(cost["reason"] + reason)
        consumer = self.artifact("final/SKILL.md", f"确认 checkout 前读 `{ref}`。\n")
        cost["shared"] = {"reason": reason, "consumer": consumer, "line": 1}
        self.check("references")
        self.check("review")
        cost["shared"]["consumer"] = self.artifact("final/SKILL.md", "确认 checkout 后继续。\n")
        with self.assertRaisesRegex(ValueError, "没有引用同一实际目标"):
            self.check("references")

    def test_reference_gate_runs_before_requiring_final_check_receipts(self):
        self.set_reference_example("方案不明时先读 `playbooks/prototype.md`。")
        del self.record["checks"], self.record["sentence_review"]
        self.check("references")
        with self.assertRaisesRegex(ValueError, "缺少终稿试读、入口或交付检查"):
            self.check("review")

    def test_review_rejects_copied_target_prose_even_with_a_pass_receipt(self):
        self.set_reference_example("先读 `playbooks/prototype.md`。\n先在独占目录制作两种一次性原型并用真实入口比较两者输出。")
        with self.assertRaisesRegex(ValueError, "候选 L2 复述执行引用目标 playbooks/prototype.md L2"):
            self.check("review")
        self.set_reference_example("读 `playbooks/prototype.md` 的「先在独占目录制作两种一次性原型并用真实入口比较两者输出」。")
        self.check("review")

    def test_reference_review_rejects_unresolved_paraphrase_and_unbound_target_range(self):
        call = self.set_reference_example("方案未定先读 `playbooks/prototype.md`。在隔离处试两条路线并比较结果。")
        receipt = self.record["reference_review"]
        receipt["remaining_restatements"] = ["候选 L1 后句复述同一实验方法"]
        with self.assertRaisesRegex(ValueError, "仍有目标流程复述"):
            self.check("review")
        receipt["remaining_restatements"] = []
        call["lines"] = [[1, 3]]
        with self.assertRaisesRegex(ValueError, "目标行段无效"):
            self.check("review")

    def test_missing_target_keeps_only_the_stopping_branch_and_requires_independent_result(self):
        call = self.set_reference_example("先读 `playbooks/prototype.md`，缺入口时停在选型前。", target=False)
        self.check("review")
        del call["missing"]
        with self.assertRaisesRegex(ValueError, "缺入口停点缺证"):
            self.check("review")
        self.record["reference_review"]["owner"] = "author"
        with self.assertRaisesRegex(ValueError, "执行引用删项须由独立核验者"):
            self.check("review")

    def test_relative_package_link_resolves_from_candidate(self):
        call = self.set_reference_example("先读 [原型](../playbooks/prototype.md#prototype) 再决定。")
        call["ref"] = "../playbooks/prototype.md"
        self.check("review")

    def test_nested_playbook_reads_root_skill_entry(self):
        call = self.set_reference_example("写回执前，从 Skill 根读 `SKILL.md` 的「交付」。")
        root_entry = self.artifact("final/SKILL.md", "### 交付\n按实跑证据给出结论。\n")
        nested_entry = self.artifact("final/playbooks/SKILL.md", "### 交付\n同名的旁支说明。\n")
        call.update(ref="SKILL.md", target=root_entry)
        self.set_read_cost(call, "SKILL.md")
        self.check("review")
        call["target"] = nested_entry
        with self.assertRaisesRegex(ValueError, "未绑定按实际路径解析的目标"):
            self.check("review")

    def test_missing_root_skill_entry_requires_a_stopping_branch(self):
        call = self.set_reference_example("写回执前，从 Skill 根读 `SKILL.md` 的「交付」。", target=False)
        call.update(ref="SKILL.md", missing="报告缺根入口并停在写回执前")
        self.check("review")
        del call["missing"]
        with self.assertRaisesRegex(ValueError, "缺入口停点缺证"):
            self.check("review")

    def test_existing_sibling_is_checked_without_treating_future_outputs_as_references(self):
        call = self.set_reference_example("读 `prototype.md` 再决定，最后写入 `plan.md`。")
        call["ref"] = "prototype.md"
        self.check("review")
        del self.record["reference_review"]
        with self.assertRaisesRegex(ValueError, "缺少通过的执行引用删项复核"):
            self.check("review")

    def test_nested_skill_review_checks_target_identity_and_copied_method(self):
        marker = "$feipi-example"
        method = "先在独占目录制作两种一次性原型并用真实入口比较两者输出。"
        for text, name, error in (
            (f"确有未决分歧时读 `{marker}` 再定方案。", "feipi-example", None),
            (f"确有未决分歧时读 `{marker}` 再定方案。", "feipi-other", "实际 Skill 入口身份不符"),
            (f"读 `{marker}`。\n{method}", "feipi-example", "候选 L2 复述执行引用目标"),
        ):
            with self.subTest(text=text, name=name):
                call = self.set_reference_example(text)
                self.set_skill_audit([], [{
                    "source_line": 1, "source_column": 7, "source_text": "source", "kind": "independent",
                    "reason": "固定源此处指独立设计 Skill", "candidate": [
                        {"line": 1, "id": marker[1:], "state": "available"},
                    ],
                }])
                call.update(ref=marker, lines=[[4, 4]], target=self.artifact(
                    "installed/SKILL.md", f"---\nname: {name}\n---\n{method}\n",
                ))
                if error:
                    with self.assertRaisesRegex(ValueError, error):
                        self.check("review")
                else:
                    self.check("review")

    def test_changed_consumer_invalidates_entry_evidence(self):
        self.record["consumers"]["caller"] = self.artifact("consumer.md", "changed call")
        with self.assertRaisesRegex(ValueError, "entry 证据未绑定当前版本"):
            self.check("review")

    def test_author_cannot_be_final_independent_reader(self):
        self.record["checks"]["readthrough"]["owner"] = "author"
        with self.assertRaisesRegex(ValueError, "独立核验者"):
            self.check("review")

    def test_empty_proof_does_not_count_as_a_receipt(self):
        self.artifact("independent-reader.md", "")
        with self.assertRaisesRegex(ValueError, "证据不可用"):
            self.check("review")


if __name__ == "__main__":
    unittest.main()
