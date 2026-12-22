#!/usr/bin/env python3
"""目标身份、正文缺失、图片失败、浏览器取证与视频复用回归。"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("extract_note", SKILL / "scripts/extract_note.py")
note = importlib.util.module_from_spec(spec); spec.loader.exec_module(note)
note.load_video_skill()
import extract_content
import opencli_bridge
from validate_extraction import validate

NOTE_ID = "6adc39ca000000002a0381a5"
URL = "https://www.xiaohongshu.com/explore/" + NOTE_ID
PNG = b"\x89PNG\r\n\x1a\nfixture-original"

def html(data):
    return '<script>window.__INITIAL_STATE__=' + json.dumps({"note": {"noteDetailMap": {NOTE_ID: {"note": data}}}}, ensure_ascii=False) + '</script>'

class NoteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.base = {"noteId": NOTE_ID, "type": "normal", "title": "测试笔记", "desc": "独立文案",
                     "user": {"nickname": "测试作者"}, "time": 1792800000000, "imageList": []}

    def run_note(self, data, fetch_image=None):
        def fetch(url, limit, image=False):
            if image and fetch_image: return fetch_image(url)
            return html(data).encode(), URL, "text/html"
        with patch.object(note, "fetch", side_effect=fetch):
            return note.extract(URL, self.root)

    def test_parser_undefined_preserves_strings(self):
        source = html(self.base).replace('"imageList": []', '"imageList": undefined')
        self.assertEqual(note.parse_note(source, NOTE_ID)["desc"], "独立文案")
        self.base["desc"] = "undefined : undefined"
        self.assertEqual(note.parse_note(html(self.base), NOTE_ID)["desc"], "undefined : undefined")

    def test_wrong_identity_and_title_only_rejected(self):
        self.base["noteId"] = "other"
        self.assertIsNone(note.parse_note(html(self.base), NOTE_ID))
        self.assertIsNone(note.parse_note('<title>标题不是内容</title>', NOTE_ID))

    def test_confirmed_empty_body(self):
        self.base["desc"] = ""
        code, m = self.run_note(self.base)
        self.assertEqual(code, 0)
        self.assertEqual(m["channels"]["body"]["status"], "complete")
        self.assertEqual((self.root / "body.txt").read_text(), "")
        validate(self.root)

    def test_missing_body_not_asserted_empty(self):
        self.base.pop("desc")
        code, m = self.run_note(self.base)
        self.assertNotEqual(code, 0)
        self.assertEqual(m["channels"]["body"]["reasons"], ["body_not_exposed"])
        self.assertFalse((self.root / "body.txt").exists())

    def test_partial_images_preserve_original_bytes_and_indices(self):
        self.base["imageList"] = [{"urlDefault": f"https://sns-webpic-qc.xhscdn.com/{i}"} for i in (1,2,3)]
        def fetch_image(url):
            if url.endswith("/2"): raise note.FetchError("network_request_failed")
            return PNG, url, "image/png"
        code, m = self.run_note(self.base, fetch_image)
        self.assertEqual(code, 2)
        images = [a for a in m["artifacts"] if a["kind"] == "image"]
        self.assertEqual([a["anchor"]["index"] for a in images], [1,3])
        self.assertEqual((self.root / images[0]["path"]).read_bytes(), PNG)
        self.assertEqual(m["channels"]["images"]["failures"], [{"index":2,"reason":"network_request_failed"}])
        self.assertEqual(m["channels"]["ocr"]["status"], "pending")
        validate(self.root)

    def test_video_caption_separate_and_delegates(self):
        self.base["type"] = "video"
        with patch.object(extract_content, "collect_video") as collect:
            code, m = self.run_note(self.base)
        collect.assert_called_once()
        self.assertEqual(m["content_type"], "video_note")
        self.assertIn("video_text_unavailable", m["reasons"])
        self.assertEqual([a["kind"] for a in m["artifacts"] if a["kind"] in ("body","asr")], ["body"])

    def test_login_captcha_deleted_app_shell_distinguished(self):
        for page, final, reason in [("", "https://www.xiaohongshu.com/login", "login_required"),
                ("<title>安全验证</title>", URL, "verification_required"),
                ("笔记不存在", URL, "note_unavailable"), ("<title>首页</title>", URL, "note_data_unavailable")]:
            self.assertEqual(note.missing_note_reason(page, final), reason)

    def test_blocked_preserves_source_without_fake_body(self):
        with patch.object(note, "fetch", return_value=(b"<title>app</title>", "https://www.xiaohongshu.com/login", "text/html")):
            code, m = note.extract(URL, self.root)
        self.assertEqual(code, 1)
        self.assertEqual(m["status"], "blocked")
        self.assertEqual(m["reasons"], ["login_required"])
        self.assertFalse((self.root / "body.txt").exists())
        validate(self.root)

    def test_platform_image_boundary_and_invalid_payload(self):
        private_file_url = "file://" + os.path.sep + "private"
        for url in ("https://example.invalid/private", "https://xhscdn.com.evil.invalid/a", private_file_url, "https://u:p@xhscdn.com/a"):
            with self.assertRaises(ValueError): note.public_url(url, image=True)
        with self.assertRaises(note.FetchError): note.image_extension(b"<html>login</html>")

    def test_archive_public_attribution_and_distinct_dates(self):
        self.base.update(user={"userId": "a"*24, "nickname": "作者", "xsecToken": "omit"},
                         lastUpdateTime=1792886400000)
        _, m = self.run_note(self.base)
        meta = m["metadata"]
        self.assertEqual(meta["author"], {"nickname":"作者", "userId":"a"*24,
            "profile_url":"https://www.xiaohongshu.com/user/profile/"+"a"*24})
        self.assertNotEqual(meta["published_at"], meta["updated_at"])
        self.assertTrue(meta["captured_at"].endswith("+00:00"))

    def test_edited_display_is_never_publication_or_an_invented_date(self):
        self.base.pop("time")
        self.base.update(timeDisplay="编辑于 昨天 上海", user={"userId":"../other","nickname":"甲"})
        _, m = self.run_note(self.base)
        meta = m["metadata"]
        self.assertIsNone(meta["published_at"])
        self.assertIsNone(meta["updated_at"])
        self.assertNotIn("published_at_display", meta)
        self.assertEqual(meta["updated_at_display"], "编辑于 昨天 上海")
        self.assertEqual(meta["author"], {"nickname":"甲"})

    def test_text_only_skips_all_images_even_with_visible_urls(self):
        self.base["imageList"] = [{"urlDefault": "https://example.invalid/image.jpg"}]
        rendered = {"schema":"feipi-xiaohongshu-rendered-note-v1","source_url":URL,"note":self.base}
        with patch.object(note, "fetch", side_effect=AssertionError("不应下载图片")):
            code, m = note.extract(URL, self.root, rendered=rendered, text_only=True)
        self.assertEqual(code, 0)
        self.assertEqual(m["evidence_scope"], "text_only")
        self.assertFalse((self.root / "images").exists())
        self.assertEqual([a["kind"] for a in validate(self.root)["artifacts"]], ["source", "source", "body"])

    def test_video_only_transcript_skips_cover_and_frame(self):
        self.base.update(type="video", imageList=[{"urlDefault": "https://example.invalid/cover.jpg"}])
        rendered = {"schema":"feipi-xiaohongshu-rendered-note-v1","source_url":URL,"note":self.base,
                    "video":{"duration":45}}
        with patch.object(note, "fetch", side_effect=AssertionError("不应下载封面")), \
             patch.object(extract_content, "collect_text", return_value="unavailable"), \
             patch.object(extract_content, "extract_frames") as frames:
            code, m = note.extract(URL, self.root, rendered=rendered, text_only=True)
        frames.assert_not_called()
        self.assertEqual(code, 2)
        self.assertIn("video_text_unavailable", m["reasons"])

    def test_rendered_package_keeps_visible_body_provenance(self):
        rendered = {"schema":"feipi-xiaohongshu-rendered-note-v1","source_url":URL,"note":self.base}
        with patch.object(note, "fetch", side_effect=AssertionError("must not fetch login shell")):
            code, m = note.extract(URL, self.root, rendered=rendered)
        self.assertEqual(code, 0)
        self.assertEqual(m["artifacts"][0]["provenance"], "browser_dom")
        self.assertEqual((self.root / "body.txt").read_text(), "独立文案")

    def test_rendered_package_wrong_note_rejected(self):
        rendered = {"schema":"feipi-xiaohongshu-rendered-note-v1","source_url":URL.replace(NOTE_ID,"f"*24),"note":self.base}
        code, m = note.extract(URL, self.root, rendered=rendered)
        self.assertEqual(code, 1)
        self.assertIn("rendered_note_identity_mismatch", m["reasons"])

    def test_rendered_split_streams_pass_only_verified_audio_to_transcription(self):
        self.base["type"] = "video"
        audio_url = "https://sns-video-v6.xhscdn.com/stream/1/clip.m4a"
        frame_url = "https://sns-video-v6.xhscdn.com/stream/1/clip.m4s"
        rendered = {"schema": "feipi-xiaohongshu-rendered-note-v1", "source_url": URL, "note": self.base,
                    "video": {"url": frame_url, "audio_url": audio_url, "duration": 45}}
        with patch.object(note, "fetch", return_value=(b"\x00\x00\x00\x20ftypiso5", audio_url, "audio/mp4")) as fetch, \
             patch.object(note.subprocess, "run") as probe, patch.object(extract_content, "collect_video") as collect:
            probe.return_value.returncode = 0
            probe.return_value.stdout = "audio\n"
            note.extract(URL, self.root, rendered=rendered)
        fetch.assert_called_once_with(audio_url, 64 * 1024 * 1024, audio=True)
        self.assertEqual(collect.call_args.kwargs["audio_path"], self.root / "rendered-audio.m4a")
        self.assertEqual(collect.call_args.kwargs["media_info"]["formats"][0]["url"], frame_url)
        for invalid in (frame_url, "https://example.com/stream/1/clip.m4a"):
            with self.assertRaises(note.FetchError):
                note.audio_stream_url(invalid)


    def test_opencli_short_link_same_note_and_session_closed(self):
        data = {"schema": "feipi-xiaohongshu-rendered-note-v1", "source_url": URL, "note": self.base}
        signed = URL + "?xsec_token=sample"
        self.base["imageList"] = [{"url": "https://sns-webpic-qc.xhscdn.com/1"}, None,
                                  {"url": "https://sns-webpic-qc.xhscdn.com/3"}]
        def command(*args):
            if args[1] == "open":
                self.assertEqual(args[2], signed)
            if args[1] == "eval":
                self.assertIn(".note-container", args[2])
                return data
        with patch("xiaohongshu_url.resolve", return_value=signed), patch.object(opencli_bridge, "bridge"), \
                patch.object(opencli_bridge, "invoke", side_effect=command) as calls, \
                patch.object(note, "fetch", return_value=(PNG, URL, "image/png")):
            code, m = note.extract("https://xhslink.com/example", self.root, opencli=True)
        self.assertEqual(code, 2)
        self.assertEqual(m["content_id"], NOTE_ID)
        self.assertEqual((self.root / "body.txt").read_text(), self.base["desc"])
        self.assertEqual(m["artifacts"][0]["provenance"], "opencli_browser_dom")
        self.assertEqual([a["anchor"]["index"] for a in m["artifacts"] if a["kind"] == "image"], [1, 3])
        self.assertEqual(m["channels"]["images"]["expected_count"], 3)
        self.assertEqual([c.args[1] for c in calls.call_args_list], ["open", "eval", "close"])
        self.assertEqual(len({c.args[-1] for c in calls.call_args_list}), 1)
        validate(self.root)

    def test_background_session_released_after_timeout_without_foreground_retry(self):
        ok = subprocess.CompletedProcess([], 0, '{"ok":true,"data":{}}')
        with patch.dict(os.environ, {}, clear=True), patch.object(opencli_bridge, "bridge"), \
                patch.object(opencli_bridge.shutil, "which", return_value="opencli"), \
                patch.object(subprocess, "run", side_effect=[ok, subprocess.TimeoutExpired("eval", 60), ok]) as run:
            code, m = note.extract(URL, self.root, opencli=True)
            self.assertNotIn("OPENCLI_WINDOW", os.environ)
        self.assertEqual(code, 1)
        self.assertEqual(m["opencli"]["reason"], "network_request_failed")
        self.assertEqual([c.args[0][2] for c in run.call_args_list], ["open", "eval", "close"])
        self.assertEqual(len({c.args[0][-1] for c in run.call_args_list}), 1)
        for call in run.call_args_list:
            env = call.kwargs["env"]
            self.assertEqual(env["OPENCLI_WINDOW"], "background")
            self.assertEqual(env["OPENCLI_CLOSE_OWNED_TAB"], "1")
            self.assertNotIn("OPENCLI_PROFILE", env)
            self.assertNotIn("--profile", call.args[0])

    def test_opencli_refuses_other_note_and_does_not_repeat_on_block(self):
        with patch.object(opencli_bridge, "bridge"), patch.object(opencli_bridge, "invoke",
                side_effect=[{}, {"schema": "feipi-xiaohongshu-rendered-note-v1", "source_url": URL,
                                  "note": dict(self.base, noteId="b"*24)}, {}]):
            code, m = note.extract(URL, self.root, opencli=True)
        self.assertEqual(code, 1)
        self.assertIn("rendered_note_identity_mismatch", m["reasons"])
        self.assertFalse((self.root / "body.txt").exists())
        with patch.object(opencli_bridge, "bridge", side_effect=opencli_bridge.Failure("bridge_disconnected")), \
                patch.object(opencli_bridge, "invoke") as command:
            code, m = note.extract(URL, self.root, opencli=True)
        command.assert_not_called()
        self.assertEqual(m["status"], "blocked")
        self.assertEqual(m["opencli"]["recheck"], "opencli doctor")
        self.assertNotIn("manual_login", m["opencli"])


if __name__ == "__main__":
    unittest.main()
