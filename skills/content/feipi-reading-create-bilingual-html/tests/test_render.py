"""从正式命令检查内嵌图像、语义结构和失败回执。"""

import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


RENDER = Path(__file__).resolve().parents[1] / "scripts/render.py"
PIXEL = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jfZkAAAAASUVORK5CYII="


class ReadingPageTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.data = self.root / "reading.json"
        self.output = self.root / "对照阅读.html"
        self.document = {
            "title": {"en": "Example & notes", "zh": "示例与笔记"},
            "source": {"kind": "article", "scope": "full", "url": "https://example.org/read"},
            "blocks": [{"type": "paragraph", "en": "An example.", "zh": "一个示例。"}],
        }

    def render(self):
        self.data.write_text(json.dumps(self.document, ensure_ascii=False), encoding="utf-8")
        return subprocess.run([sys.executable, str(RENDER), str(self.data), str(self.output)],
                              capture_output=True, text=True, timeout=10)

    def test_article_escapes_content_and_retains_structure(self):
        self.document["blocks"] += [
            {"type": "heading", "level": 2, "en": "Method", "zh": "方法"},
            {"type": "list", "ordered": True, "items": [
                {"en": ["Run ", {"kind": "code", "text": "make"}], "zh": "运行 make。"},
            ]},
            {"type": "table", "headers": [{"en": "Rate", "zh": "流量"}],
             "rows": [[{"en": "5 L/min", "zh": "5 升/分钟"}]]},
            {"type": "code", "text": 'x < 10 && y > 0'},
            {"type": "heading", "level": 2, "en": "Results", "zh": "结果"},
            {"type": "quote", "en": "<script>text</script>", "zh": "原文中的标签"},
            {"type": "paragraph", "en": ["Read the ", {"kind": "link", "text": "source",
                                                       "url": "https://example.org/?a=1&b=2"}],
             "zh": "查看来源。"},
        ]
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text(encoding="utf-8")
        self.assertIn('href="#section-2">方法', page)
        self.assertIn("<ol><li>Run <code>make</code></li></ol>", page)
        self.assertIn("<th scope=\"col\">流量</th>", page)
        self.assertEqual(page.count("x &lt; 10 &amp;&amp; y &gt; 0"), 1)
        self.assertIn("&lt;script&gt;text&lt;/script&gt;", page)
        self.assertNotIn("<script>", page)
        self.assertIn('href="https://example.org/?a=1&amp;b=2"', page)
        self.assertIn("lang=\"zh-CN\">", page)
        self.assertLess(page.index("一个示例。"), page.index("查看来源。"))

    def test_video_embeds_keyframe_and_label_fallback_at_real_anchor(self):
        (self.root / "frame.png").write_bytes(base64.b64decode(PIXEL))
        self.document["source"] = {"kind": "video", "scope": "partial", "label": "测试视频",
                                   "text_origin": "语音转写", "note": "只取得前两分钟。"}
        self.document["blocks"] = [
            {"type": "transcript", "en": "Five liters per minute.", "zh": "每分钟五升。",
             "start_ms": 80_125, "end_ms": 83_000, "url": "https://example.org/watch?t=80"},
            {"type": "figure", "original": "frame.png", "alt": {"en": "Diagram", "zh": "流量图"},
             "at_ms": 80_500, "labels": [{"en": "Input", "zh": "输入"}],
             "note": "底部小字无法确认。"},
        ]
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text(encoding="utf-8")
        self.assertIn('href="https://example.org/watch?t=80">01:20.125–01:23', page)
        self.assertIn("01:20.500", page)
        self.assertIn("只取得前两分钟。", page)
        self.assertIn('<dt lang="en">Input</dt><dd>输入</dd>', page)
        self.assertIn("底部小字无法确认。", page)
        self.assertEqual(page.count(f'src="data:image/png;base64,{PIXEL}"'), 1)
        self.assertIn(f'href="data:image/png;base64,{PIXEL}" download="frame.png"', page)
        self.assertNotIn('<div class="timed-illustration">', page)

    def test_figure_renders_one_original_with_chinese_explanation(self):
        (self.root / 'diagram & notes.png').write_bytes(base64.b64decode(PIXEL))
        self.document["blocks"].append({
            "type": "figure", "original": "diagram & notes.png", "alt": {"en": "Chart", "zh": "统计图"},
            "caption": {"en": "The source caption", "zh": "来源图注"},
            "explanation": ["先看 ", {"kind": "strong", "text": "<右边>"}],
            "labels": [{"en": "Rate", "zh": "速率"}],
        })
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text(encoding="utf-8")
        self.assertEqual(page.count("<img "), 1)
        self.assertIn('<img src="data:image/png;base64,', page)
        self.assertIn(f'href="data:image/png;base64,{PIXEL}" download="diagram &amp; notes.png"', page)
        self.assertIn('<p class="figure-explanation">先看 <strong>&lt;右边&gt;</strong></p>', page)
        self.assertIn('<figcaption><p lang="en">The source caption</p><p>来源图注</p>', page)
        self.assertIn('<dt lang="en">Rate</dt><dd>速率</dd>', page)
        self.assertIn('<details class="figure-controls">', page)

    def test_existing_explicit_translation_keeps_both_images(self):
        for name in ("original.png", "translated.png"):
            (self.root / name).write_bytes(base64.b64decode(PIXEL))
        self.document["blocks"].append({
            "type": "figure", "original": "original.png", "translated": "translated.png",
            "alt": {"en": "Chart", "zh": "统计图"},
        })
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text(encoding="utf-8")
        self.assertEqual(page.count("<img "), 2)
        self.assertIn('lang="en" alt="Chart"', page)
        self.assertIn('alt="统计图"', page)
        self.assertIn("英文原图", page)
        self.assertIn("中文译图", page)

    def test_frame_within_adjacent_transcript_can_share_a_reading_group(self):
        (self.root / "frame.png").write_bytes(base64.b64decode(PIXEL))
        self.document["source"] = {
            "kind": "video", "scope": "full", "label": "测试视频", "text_origin": "字幕",
        }
        transcript = {"type": "transcript", "en": "An example.", "zh": "示例。", "start_ms": 10_000, "end_ms": 20_000}
        keyframe = {"type": "figure", "original": "frame.png", "alt": {"en": "Chart", "zh": "统计图"},
                    "url": "https://example.org/watch?t=15"}
        for at_ms, end, grouped in ((10_000, 20_000, True), (15_000, 20_000, True),
                                    (20_000, 20_000, False), (15_000, None, False)):
            with self.subTest(at_ms=at_ms, end=end):
                text = dict(transcript, end_ms=end) if end is not None else {
                    key: value for key, value in transcript.items() if key != "end_ms"
                }
                self.document["blocks"] = [text, dict(keyframe, at_ms=at_ms)]
                result = self.render()
                self.assertEqual(result.returncode, 0, result.stderr)
                page = self.output.read_text(encoding="utf-8")
                self.assertEqual('<div class="timed-illustration">' in page, grouped)
                self.assertIn('href="https://example.org/watch?t=15"', page)
                self.assertLess(page.index("An example."), page.index("<img "))

    def test_explanation_does_not_replace_bilingual_body(self):
        (self.root / "diagram.png").write_bytes(base64.b64decode(PIXEL))
        self.document["blocks"] = [{
            "type": "figure", "original": "diagram.png", "alt": {"en": "Chart", "zh": "统计图"}, "explanation": "对照两条曲线。",
        }]
        result = self.render()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("需要含有英文与中文的正文块", result.stderr)
        self.assertFalse(self.output.exists())

    def test_bad_image_invalid_links_and_missing_fields_preserve_existing_html(self):
        self.output.write_text("既有阅读页", encoding="utf-8")
        figure = {"type": "figure", "original": "../outside.png", "alt": {"en": "Map", "zh": "地图"}}
        for bad_block, message in (
            (figure, "图片必须是任务目录内"),
            ({**figure, "original": "https://example.org/img.png"}, "图片必须是任务目录内"),
            ({"type": "paragraph", "en": "Missing translation"}, "缺少字段 zh"),
            ({"type": "quote", "en": "Untrusted link",
              "zh": [{"kind": "link", "text": "不安全", "url": "javascript:alert(1)"}]}, "HTTP(S)"),
            ({"type": "table", "headers": [{"en": "x", "zh": "甲"}],
              "rows": [[{"en": "x", "zh": "甲"}, {"en": "y", "zh": "乙"}]]}, "表头一致"),
        ):
            with self.subTest(message=message):
                self.document["blocks"][0] = bad_block
                result = self.render()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("blocks[0]", result.stderr)
                self.assertIn(message, result.stderr)
                self.assertEqual(self.output.read_text(encoding="utf-8"), "既有阅读页")

    def test_video_rejects_incomplete_scope_and_invalid_time(self):
        self.document["source"] = {"kind": "video", "scope": "partial", "label": "video.mp4",
                                   "text_origin": "用户字幕"}
        result = self.render()
        self.assertIn("需要 source.note", result.stderr)
        self.document["source"]["note"] = "字幕截断。"
        self.document["blocks"] = [
            {"type": "transcript", "en": "First", "zh": "第一句", "start_ms": 1, "end_ms": 12},
            {"type": "transcript", "en": "Second", "zh": "第二句", "start_ms": 0, "end_ms": 35},
        ]
        result = self.render()
        self.assertIn("blocks[1]", result.stderr)
        self.assertIn("按起点排序", result.stderr)
        self.assertFalse(self.output.exists())
