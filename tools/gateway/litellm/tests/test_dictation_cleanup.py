"""使用 LiteLLM 的 Python 环境回归听写文本与请求隔离。"""

import asyncio
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config"))
from dictation_cleanup import HEADER, TranscriptionResponse, callback, clean_dictation


class DictationCleanupTest(unittest.TestCase):
    def test_removes_fillers_and_repairs_adjacent_restarts(self):
        cases = [
            ("嗯，就是说，我们我们明天验证语音转写，验证一下语音转写效果。", "我们明天验证语音转写效果。"),
            ("就是说我们我们明天验证语音转写。", "我们明天验证语音转写。"),
            ("嗯，就是说我们我们明天验证语音转写。", "我们明天验证语音转写。"),
            ("这个拆分的，这个拆分的方案可行。", "这个拆分的方案可行。"),
            ("把配置备份一下，把配置备份一下，再发布。", "把配置备份一下，再发布。"),
            ("Um, I I want to read the, the full report.", "I want to read the full report."),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(clean_dictation(raw), expected)

    def test_preserves_meaning(self):
        cases = [
            "这件事非常非常重要。看看接口，试一试。",
            "这次务必检查配置，这次务必检查配置。",
            "执行一次配置检查，执行一次配置检查。",
            "我们和他们，他们明天走。",
            "不能检查接口，检查一下接口进度。",
            "他说：“嗯，我们我们试试。”",
            "金额为1,000.25，编号 HTTP 404。",
            "我们先检查 A，再检查 B。",
            "也就是说，昨天是周二。",
            "嗯。",
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                self.assertEqual(clean_dictation(raw), raw)

    def test_only_polishes_opted_in_local_transcriptions(self):
        cases = [
            ("local_asr", {}, TranscriptionResponse(text="嗯，我们走。"), None),
            ("other_asr", {HEADER: "on"}, TranscriptionResponse(text="嗯，我们走。"), None),
            ("local_asr", {HEADER: "on"}, {"text": "嗯，我们走。"}, None),
            ("local_asr", {HEADER: "on"}, TranscriptionResponse(text="嗯，我们走。"), "applied"),
            ("local_asr", {HEADER: "on"}, TranscriptionResponse(text="我们走。"), "unchanged"),
        ]
        for model, headers, response, status in cases:
            with self.subTest(model=model, headers=headers, status=status):
                original = response.get("text")
                result = asyncio.run(callback.async_post_call_response_headers_hook(
                    {"model": model}, None, response, headers
                ))
                self.assertEqual(result, {HEADER: status} if status else None)
                self.assertEqual(response.get("text"), "我们走。" if status == "applied" else original)


if __name__ == "__main__":
    unittest.main()
