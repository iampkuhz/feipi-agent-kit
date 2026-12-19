#!/usr/bin/env python3
"""验证字幕依据、零额外帧、重复复用及跨轮预算，使用临时来源文件。"""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path[:0] = [str(SCRIPTS), str(SCRIPTS / "lib")]
import content_manifest as cm
import extract_frames as frames
from frame_plan import MAX_EXTRA, POLICY, validate_plan, source_hashes, check_policy


class FramePlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.m = cm.new_manifest("https://example.invalid/video", "bilibili", "video")
        self.m["metadata"]["duration_seconds"] = 80
        self.text = self.root / "asr.txt"
        self.lines = [f"[00:00:{t:02d}] 字幕{t}：图中标注尺寸。" for t in range(0, 71, 10)]
        self.text.write_text("\n".join(self.lines))
        cm.artifact(self.m, self.root, "asr", "asr", self.text, {"type": "time_range", "start_seconds": 0, "end_seconds": 80})
        image = self.root / "opening.jpg"; image.write_bytes(b"opening")
        cm.artifact(self.m, self.root, "frame-001", "frame", image, {"type": "time", "seconds": 0})
        cm.channel(self.m, "frames", "complete", sampling={"strategy": POLICY, "selection_status": "pending"})

    def plan(self, times):
        return {"schema": "feipi-frame-plan-v1", "transcript_sha256": source_hashes(self.root, self.m),
            "decision": "读完字幕后核对尺寸，其他片段不需要截图。", "frames": [
                {"seconds": t, "title": "尺寸图", "reason": "核对画面上的尺寸", "evidence": {
                    "artifact_id": "asr", "quote": self.lines[int(t)//10]}} for t in times]}

    def test_visual_sampling_requires_missing_transcript_and_keeps_budget(self):
        plan = {"schema": "feipi-frame-plan-v1", "mode": "visual_sampling",
                "transcript_sha256": source_hashes(self.root, self.m), "decision": "查看各段可见内容",
                "frames": [{"seconds": 40, "title": "画面", "reason": "查看导览中段"}]}
        with self.assertRaisesRegex(ValueError, "visual_sampling_requires_duration_and_no_transcript"):
            validate_plan(self.root, self.m, plan)
        self.m["artifacts"] = [item for item in self.m["artifacts"] if item["kind"] != "asr"]
        plan["transcript_sha256"] = {}
        self.assertEqual(validate_plan(self.root, self.m, plan), plan["frames"])
        plan["frames"][0]["seconds"] = 80
        with self.assertRaisesRegex(ValueError, "duplicate_or_outside_frame_time"):
            validate_plan(self.root, self.m, plan)

    def test_empty_plan_reuses_opening_without_network(self):
        with patch.object(frames, "resolve_media", side_effect=AssertionError("must not request")):
            self.assertEqual(frames.extract_frames("url", self.root, self.m, SCRIPTS, plan=self.plan([])), [])
        check_policy(self.m, require_decision=True)
        self.assertEqual(len([a for a in self.m["artifacts"] if a["kind"] == "frame"]), 1)

    def test_frame_plan_and_extractor_share_budget(self):
        self.assertEqual(MAX_EXTRA, 24)
        times = list(range(1, MAX_EXTRA + 1))
        self.assertEqual(len(validate_plan(self.root, self.m, self.plan(times))), 24)
        self.assertEqual(frames.frame_times(80, times), [0] + times)
        with self.assertRaisesRegex(ValueError, "extra_frame_budget"):
            validate_plan(self.root, self.m, self.plan(times + [25]))
        with self.assertRaisesRegex(ValueError, "extra_frame_budget"):
            frames.frame_times(80, times + [25])

    def test_quote_hash_time_and_decision_are_checked(self):
        mutations = [("quote", "not_found"), ("hash", "changed"), ("time", "window"), ("decision", "decision_required")]
        for key, error in mutations:
            plan = self.plan([11])
            if key == "quote": plan["frames"][0]["evidence"]["quote"] = "编造字幕"
            if key == "hash": plan["transcript_sha256"]["asr"] = "old"
            if key == "time": plan["frames"][0]["seconds"] = 59
            if key == "decision": plan["decision"] = ""
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, error):
                validate_plan(self.root, self.m, plan)

    def test_failed_attempts_consume_cumulative_budget(self):
        self.m["channels"]["frames"]["sampling"]["attempted_extra_times_seconds"] = list(range(1, MAX_EXTRA + 1))
        validate_plan(self.root, self.m, self.plan([11]))
        with self.assertRaisesRegex(ValueError, "cumulative"):
            validate_plan(self.root, self.m, self.plan([51]))

    def test_raw_times_fail_before_network(self):
        with patch.object(frames, "resolve_media", side_effect=AssertionError("must not request")):
            with self.assertRaisesRegex(ValueError, "transcript_frame_plan"):
                frames.extract_frames("url", self.root, self.m, SCRIPTS, times=[1])

    def test_duplicate_times_and_missing_ai_decision_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_plan(self.root, self.m, self.plan([11,11]))
        with self.assertRaisesRegex(ValueError, "submit_frame_plan"):
            check_policy(self.m, require_decision=True)

    def test_same_selected_frame_is_reused_across_rounds(self):
        image = self.root / "extra.jpg"; image.write_bytes(b"extra")
        cm.artifact(self.m, self.root, "frame-002", "frame", image, {"type": "time", "seconds": 11})
        with patch.object(frames, "resolve_media", side_effect=AssertionError("must not request")):
            frames.extract_frames("url", self.root, self.m, SCRIPTS, plan=self.plan([11]))
        self.assertEqual(len([a for a in self.m["artifacts"] if a["kind"] == "frame"]), 2)

    def test_xiaohongshu_browser_frame_source_is_bound_to_the_saved_note(self):
        self.m["platform"] = "xiaohongshu"
        self.m["content_id"] = "0123456789abcdef01234567"
        source = self.root / "video-source.json"
        url = "https://sns-video-v6.xhscdn.com/stream/1/observed.m4s?sign=sample"
        info = {"id": self.m["content_id"], "provenance": "browser_page_asset", "duration": 80,
                "formats": [{"url": url}], "http_headers": {"Cookie": "must-not-copy"}}
        source.write_text(json.dumps(info))
        cm.artifact(self.m, self.root, "video-source", "source", source, {"type": "metadata"})
        saved = frames.browser_media(self.root, self.m)
        self.assertEqual(frames.media_candidate(saved)["url"], url)
        self.assertEqual(saved["http_headers"], {"Referer": "https://www.xiaohongshu.com/"})
        info["id"] = "unrelated"
        source.write_text(json.dumps(info))
        self.assertIsNone(frames.browser_media(self.root, self.m))
        info.update(id=self.m["content_id"], formats=[{"url": 1}])
        source.write_text(json.dumps(info))
        self.assertIsNone(frames.browser_media(self.root, self.m))


if __name__ == "__main__": unittest.main()
