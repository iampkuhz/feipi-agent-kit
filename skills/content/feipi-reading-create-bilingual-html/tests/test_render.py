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
        self.assertIn('01:20.125–01:23 · <a href="https://example.org/watch?t=80">原视频播放', page)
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

    def test_navigation_and_folded_background_link_to_original_blocks(self):
        self.document['blocks'][0]['id'] = 'intro'
        self.document['sections'] = [{'target': 'intro', 'label': '研究方法'}]
        self.document['guide'] = {'summary': '介绍研究方法。', 'points': [
            {'target': 'intro', 'label': '看原段'},
        ]}
        self.document['background'] = [{
            'target': 'intro', 'term': '术语 <A>', 'kind': 'fact', 'note': '解释 <A>。',
            'sources': [{'label': '数据手册', 'url': 'https://example.org/manual', 'relation': '定义这个术语。'}],
        }]
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text(encoding='utf-8')
        self.assertIn('id="block-intro"', page)
        for label in ('研究方法', '看原段', '术语 &lt;A&gt;', '返回原段'):
            self.assertIn(f'href="#block-intro">{label}', page)
        self.assertIn('<details class="background-note">', page)
        self.assertIn('补充事实', page)
        self.assertIn('href="https://example.org/manual">数据手册', page)
        self.document['background'][0]['target'] = 'absent'
        self.assertIn('absent', self.render().stderr)

    def test_video_topic_label_uses_source_time_and_links_inside_page(self):
        self.document['source'] = {'kind': 'video', 'scope': 'full', 'label': 'video.mp4', 'text_origin': '字幕'}
        self.document['blocks'] = [
            {'type': 'transcript', 'id': 'cause', 'en': 'The cause.', 'zh': '原因。', 'start_ms': 8125},
        ]
        self.document['sections'] = [{'target': 'cause', 'label': '原因'}]
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text(encoding='utf-8')
        self.assertIn('href="#block-cause">00:08.125 · 原因', page)
        self.assertNotIn('原视频播放', page)

    def test_coverage_detects_removed_middle_changed_text_and_forged_ids(self):
        source = [{'id': str(index), 'text': value} for index, value in enumerate(('First.', '5 L/min.', 'Last.'))]
        (self.root / 'source.json').write_text(json.dumps(source), encoding='utf-8')
        self.document['source_snapshot'] = 'source.json'
        blocks = [{'type': 'paragraph', 'en': unit['text'], 'zh': '译文', 'source_ids': [unit['id']]}
                  for unit in source]
        for name, variant, count, diagnostic in (
            ('covered', blocks, 3, ''),
            ('middle missing', [blocks[0], blocks[2]], 2, '缺少源段 1'),
            ('altered', [blocks[0], {**blocks[1], 'en': '5 gal/min.'}, blocks[2]], 2, '原文与源段不符 1'),
            ('reused id', [blocks[0], {**blocks[1], 'source_ids': ['0']}, blocks[2]], 1, '源段重复 0'),
            ('reordered', blocks[::-1], 3, '源段顺序与来源不一致'),
        ):
            with self.subTest(name=name):
                self.document['blocks'] = variant
                result = self.render()
                self.assertEqual(result.returncode, 0, result.stderr)
                page = self.output.read_text(encoding='utf-8')
                self.assertIn(f'源段覆盖 {count}/3', page)
                self.assertIn(diagnostic or '>全文 · ', page)
                self.assertEqual('部分内容' in page, bool(diagnostic))

    def test_missing_source_block_keeps_page_and_valid_references(self):
        units = [{'id': f'source-{i}', 'text': word} for i, word in enumerate(('First.', 'Missing.', 'Last.'))]
        (self.root / 'source.json').write_text(json.dumps(units), encoding='utf-8')
        self.document['source_snapshot'] = 'source.json'
        self.document['blocks'] = [
            {'type': 'paragraph', 'id': anchor, 'en': unit['text'], 'zh': '译文', 'source_ids': [unit['id']]}
            for anchor, unit in (('first', units[0]), ('last', units[2]))
        ]
        self.document['sections'] = [{'target': 'middle', 'label': '缺失目录'}, {'target': 'last', 'label': '末段'}]
        self.document['guide'] = {'summary': '阅读导读。', 'points': [
            {'target': 'first', 'label': '首段'}, {'target': 'middle', 'label': '缺失重点'},
        ]}
        self.document['background'] = [
            {'target': 'middle', 'term': '缺失术语', 'kind': 'unverified', 'note': '待核实。'},
            {'target': 'last', 'term': '末段术语', 'kind': 'unverified', 'note': '待核实。'},
        ]
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text(encoding='utf-8')
        for expected in ('部分内容', '源段覆盖 2/3', '缺少源段 source-1', '阅读导读',
                         'href="#block-first">首段', 'href="#block-last">末段',
                         'href="#block-last">末段术语', 'href="#block-last">返回原段'):
            self.assertIn(expected, page)
        for stale in ('#block-middle', '缺失目录', '缺失重点', '缺失术语'):
            self.assertNotIn(stale, page)

    def test_grouped_subtitle_coverage_enforces_actual_end_precision(self):
        self.document['source'] = {'kind': 'video', 'scope': 'full', 'label': 'video.mp4', 'text_origin': '语音转写'}
        source = [{'id': 'a', 'text': 'One.', 'start_ms': 1000, 'end_ms': 2050},
                  {'id': 'b', 'text': 'Two.', 'start_ms': 2050, 'end_ms': 3200}]
        (self.root / 'source.json').write_text(json.dumps(source), encoding='utf-8')
        self.document['source_snapshot'] = 'source.json'
        self.document['blocks'] = [{'type': 'transcript', 'en': 'One. Two.', 'zh': '一。二。',
                                    'start_ms': 1000, 'end_ms': 3200, 'source_ids': ['a', 'b']}]
        self.assertEqual(self.render().returncode, 0)
        self.assertIn('源段覆盖 2/2', self.output.read_text(encoding='utf-8'))
        self.document['blocks'][0]['end_ms'] = 3150
        self.assertEqual(self.render().returncode, 0)
        page = self.output.read_text(encoding='utf-8')
        self.assertIn('部分内容', page)
        self.assertIn('时标与源段不符 a、b', page)
