#!/usr/bin/env python3
"""证据隔离、远程 Range 抽帧、宿主读图登记与下载边界回归。"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path[:0] = [str(SCRIPTS), str(SCRIPTS / "lib")]
import content_manifest as cm
import extract_content as content
import extract_frames as frames
import record_observations as observations
from validate_extraction import validate


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def test_text_only_entry_never_requests_opening_frame(self):
        url = "https://www.bilibili.com/video/BV1xx411c7mD"
        def extract(source, root, m, mode):
            p = root / "asr.txt"
            p.write_text("- [00:00:00] 开窗时注意气流方向")
            cm.artifact(m, root, "asr", "asr", p, {"type":"time_range"})
            cm.channel(m, "asr", "complete")
        with patch.object(sys, "argv", ["extract_content.py", url, str(self.root), "--text-only"]), \
             patch.object(content, "resolve_media", return_value={"id":"demo", "title":"气流"}), \
             patch.object(content, "collect_text", side_effect=extract), \
             patch.object(content, "extract_frames") as frames_call:
            self.assertEqual(content.main(), 0)
            frames_call.assert_not_called()
        m = validate(self.root)
        self.assertEqual(m["evidence_scope"], "text_only")
        self.assertEqual(m["channels"]["frames"]["status"], "not_applicable")
        self.assertEqual([a["kind"] for a in m["artifacts"]], ["source", "asr"])

        with patch.object(sys, "argv", ["extract_frames.py", "-", str(self.root / "out"),
                                        "--base-dir", str(self.root), "--plan", "unused"]):
            with self.assertRaisesRegex(ValueError, "frame_plan_conflicts"):
                frames.main()

    def test_text_only_does_not_replace_missing_transcript_with_metadata(self):
        m = cm.new_manifest("https://example.invalid", "youtube", "video")
        m["evidence_scope"] = "text_only"
        cm.channel(m, "source", "complete")
        self.assertEqual(cm.finish(m, self.root), 1)
        self.assertIn("video_text_unavailable", m["reasons"])

    def test_output_rejects_skill_directory_and_reuse(self):
        with self.assertRaisesRegex(ValueError, "inside_skill"):
            cm.prepare_output(SCRIPTS.parent / "generated")
        (self.root / "existing").write_text("preserve")
        with self.assertRaisesRegex(ValueError, "not_empty"):
            cm.prepare_output(self.root)

    def test_pending_visual_is_not_complete_and_records_separately(self):
        m = cm.new_manifest("https://example.invalid", "xiaohongshu", "image_note")
        for k in ("source", "body", "images"):
            cm.channel(m, k, "complete")
        body = self.root / "body.txt"; body.write_text("文案")
        cm.artifact(m, self.root, "body", "body", body, {"type": "note"})
        image = self.root / "one.png"; image.write_bytes(b"image-test")
        cm.artifact(m, self.root, "image-001", "image", image, {"type": "image", "index": 1})
        cm.visual_pending(m)
        self.assertEqual(cm.finish(m, self.root), 2)
        self.assertIn("visual_reading_pending", m["reasons"])
        code, result = observations.record(self.root, [{"source_artifact_id": "image-001", "ocr_text": "示例文字",
                            "observation": "示例测试观察", "uncertainties": ["尺寸模糊"]}])
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "complete")
        self.assertEqual([a["kind"] for a in result["artifacts"]], ["body", "image", "ocr", "visual_observation"])
        validate(self.root)
        with self.assertRaises(ValueError):
            observations.record(self.root, [{"source_artifact_id": "not-read"}])

    def test_metadata_and_caption_cannot_count_as_video_transcript(self):
        m = cm.new_manifest("url", "xiaohongshu", "video_note")
        for k in ("source", "body", "frames"):
            cm.channel(m, k, "complete")
        path = self.root / "body.txt"; path.write_text("长文案也不是语音")
        cm.artifact(m, self.root, "body", "body", path, {"type": "note"})
        cm.finish(m, self.root)
        self.assertEqual(m["status"], "partial")
        self.assertIn("video_text_unavailable", m["reasons"])

    def test_manifest_path_escape_rejected(self):
        with self.assertRaises(ValueError):
            cm.safe_path(self.root, "../private.txt")

    def test_public_environment_disables_browser_cookies(self):
        private_path = os.path.sep + "private"
        with patch.dict("os.environ", {"AGENT_CHROME_PROFILE": "chrome", "AGENT_YOUTUBE_COOKIE_FILE": private_path}):
            env = cm.public_env()
        self.assertEqual(env["AGENT_CHROME_PROFILE"], "")
        self.assertEqual(env["AGENT_YOUTUBE_COOKIE_FILE"], "")
        self.assertEqual(env["AGENT_VIDEO_CONTENT_EXTRACTION"], "1")

    def test_audio_only_mode_never_falls_back_to_muxed_video(self):
        code = '\n'.join(['source "$1"',
            'yt_common_run_with_success_log() { printf "%s\\n" "$*"; return 1; }',
            'export AGENT_VIDEO_CONTENT_EXTRACTION=1',
            'yt_common_mode_whisper_audio url || true',
            'yt_common_mode_whisper_audio_with_format_fallback url || true'])
        r = subprocess.run(["bash", "-c", code, "test", str(SCRIPTS / "lib/yt_dlp_common.sh")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("--format 18", r.stdout)
        for line in r.stdout.splitlines():
            self.assertIn("--format bestaudio[abr<=96]/bestaudio --extract-audio", line)

    def test_bilibili_audio_disconnect_is_not_a_subtitle_login_failure(self):
        m = cm.new_manifest("https://www.bilibili.com/video/BVexample", "bilibili", "video")
        logs = self.root / "text" / "sample" / "logs"
        logs.mkdir(parents=True)
        (logs / "bilibili-subtitle.log").write_text("diagnostic_code=bilibili_downloader_auth_required\n")
        (logs / "bilibili-whisper.log").write_text(
            "pipeline_stage=media_download\nUNEXPECTED_EOF_WHILE_READING\nRequested format is not available")
        with patch.object(content, "run_logged", return_value=(1, b"")):
            content.collect_text(m["original_url"], self.root, m)
        self.assertEqual(m["channels"]["subtitles"]["reasons"], ["bilibili_downloader_auth_required"])
        self.assertIn("bilibili_audio_connection_failed", m["channels"]["asr"]["reasons"])

    def test_subtitle_and_asr_provenance_from_entrypoint_output(self):
        text_dir = self.root / "text"; text_dir.mkdir()
        text = text_dir / "voice.txt"; text.write_text("[00:00:01.000 --> 00:00:02.000] 转写证据")
        observed_args = []
        def run(args, log, timeout, env=None):
            observed_args.extend(args)
            return 0, f"mode=whisper\ntext_path={text}\nasr_model=Qwen3-ASR-1.7B-8bit\n".encode()
        m = cm.new_manifest("https://www.bilibili.com/video/BVexample", "bilibili", "video")
        with patch.object(content, "resolve_media", return_value={"id": "BVexample", "title": "元数据", "duration": 2}), \
                patch.object(content, "run_logged", side_effect=run), patch.object(content, "extract_frames"):
            content.collect_video(m["original_url"], self.root, m)
        self.assertEqual(m["channels"]["asr"]["status"], "complete")
        self.assertEqual([a["kind"] for a in m["artifacts"]], ["source", "asr"])
        self.assertIn("00:00:01", (self.root / "asr.txt").read_text())
        self.assertEqual(observed_args[-1], "auto")
        self.assertEqual(m["channels"]["asr"]["provenance"], "omlx")
        self.assertEqual(m["channels"]["asr"]["model"], "Qwen3-ASR-1.7B-8bit")
        self.assertEqual(m["channels"]["asr"]["timestamp_source"], "audio_chunk")


class FrameTests(unittest.TestCase):
    def test_bilibili_network_fallback_does_not_mix_sources_or_forward_credentials(self):
        info = {"formats": [
            {"url": "https://invalid.example/a", "height": 720, "ext": "mp4", "vcodec": "none"},
            {"url": "https://first.example/b", "height": 720, "ext": "mp4"},
            {"url": "https://second.example/c", "height": 720, "ext": "mp4",
             "http_headers":{"Referer":"https://example.org/", "Cookie":"not-forwarded"}}]}
        def probe(media, headers):
            if "first.example" in media["url"]:
                raise OSError("TLS EOF")
            self.assertEqual(headers, {"Referer": "https://example.org/"})
            return "http_range"
        with patch.object(frames, "check_seekable", side_effect=probe) as check:
            media, headers, mode = frames.seekable_media(info, "bilibili")
            self.assertEqual((media["url"], mode), ("https://second.example/c", "http_range"))
            self.assertEqual(check.call_count, 2)
            with self.assertRaises(OSError):
                frames.seekable_media(info, "youtube")
            self.assertEqual(check.call_count, 3)

    def test_bilibili_denial_and_rate_limit_stop_without_retry(self):
        from urllib.error import HTTPError
        info = {"formats":[{"url":"https://example.org/"+str(n),"ext":"mp4"} for n in range(9)]}
        for code in (403,429):
            with patch.object(frames,"check_seekable",side_effect=HTTPError("",code,"",{},None)) as check:
                with self.assertRaises(HTTPError):
                    frames.seekable_media(info, "bilibili")
                self.assertEqual(check.call_count,1)
        with patch.object(frames,"check_seekable",side_effect=OSError("EOF")) as check:
            with self.assertRaises(OSError):
                frames.seekable_media(info,"bilibili")
            self.assertLessEqual(check.call_count,4)

    def test_bilibili_whisper_checks_only_independent_audio_candidates(self):
        script = (SCRIPTS/"download_bilibili.sh").read_text()
        function = script[script.index("run_whisper_mode() {"):].split("\n}",1)[0] + "\n}"
        code = r'''
source "$1"
OUT_DIR="$2"
export AGENT_VIDEO_CONTENT_EXTRACTION=1
yt_common_run_whisper_mode_from_url(){ yt_common_mode_whisper_audio url; }
yt_common_run_with_success_log(){ printf "%s\n" "${YT_COMMON_ARGS[*]} $*" > "$OUT_DIR/args"; return 1; }
''' + function + "\nrun_whisper_mode || true"
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(["bash","-c",code,"test",str(SCRIPTS/"lib/yt_dlp_common.sh"),folder],check=True)
            args=(Path(folder)/"args").read_text().split()
            self.assertIn("--check-formats",args)
            self.assertEqual(args[args.index("--format")+1],"bestaudio[abr<=96]/bestaudio")
            self.assertEqual(args[args.index("--retries")+1],"1")

    def test_time_plan_and_input_seek(self):
        self.assertEqual(frames.frame_times(60), [0])
        self.assertEqual(frames.frame_times(None), [0])
        for invalid in (["nan"], ["inf"], ["-1"], ["60"]):
            with self.assertRaises(ValueError): frames.frame_times(60, invalid)
        args = frames.ffmpeg_args({"url": "https://example.invalid/video"}, {}, 12, Path("frame.jpg"))
        self.assertLess(args.index("-ss"), args.index("-i"))
        self.assertEqual(args[args.index("-frames:v") + 1], "1")

    def test_reject_non_range_response_without_reading_body(self):
        class Response:
            status = 200
            headers = {}
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, n): raise AssertionError("must not read whole video")
        with self.assertRaisesRegex(ValueError, "http_range_not_supported"):
            frames.check_seekable({"url": "https://example.invalid/a.mp4"}, {}, lambda *a, **k: Response())

    def test_candidate_excludes_audio_and_private_protocol(self):
        with self.assertRaises(ValueError):
            private_url = "file://" + os.path.sep + "private"
            frames.media_candidate({"formats": [{"url": private_url, "ext": "mp4"}]})
        with self.assertRaises(ValueError):
            frames.media_candidate({"formats": [{"url": "https://example.invalid/audio", "ext": "mp4", "vcodec": "none"}]})

    @unittest.skipUnless(shutil.which("ffmpeg"), "需要 ffmpeg")
    def test_real_ffmpeg_remote_range_outputs_frames_only(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            fixture = base / "fixture.mp4"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=duration=4:size=320x240:rate=10", "-c:v", "libx264", "-movflags", "+faststart",
                            str(fixture)], check=True)
            data = fixture.read_bytes(); ranges = []
            class Handler(BaseHTTPRequestHandler):
                def log_message(self, *a): pass
                def do_GET(self):
                    value = self.headers.get("Range", "")
                    ranges.append(value)
                    match = re.fullmatch(r"bytes=(\d+)-(\d*)", value)
                    start = int(match[1]) if match else 0
                    end = min(int(match[2]) if match and match[2] else len(data)-1, len(data)-1)
                    self.send_response(206 if match else 200)
                    if match: self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
                    self.send_header("Content-Length", str(end-start+1)); self.end_headers()
                    self.wfile.write(data[start:end+1])
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                out = base / "out"; out.mkdir()
                url = f"http://127.0.0.1:{server.server_port}/video.mp4"
                m = cm.new_manifest(url, "bilibili", "video")
                info = {"duration": 4, "formats": [{"url": url, "ext": "mp4", "vcodec": "h264", "height": 240}]}
                saved = frames.extract_frames(url, out, m, SCRIPTS, info=info, times=[0])
                self.assertEqual(saved, [0])
                self.assertEqual(m["channels"]["frames"]["status"], "complete")
                self.assertEqual(len(list(out.glob("frames/*.jpg"))), 1)
                self.assertFalse(list(out.rglob("*.mp4")))
                self.assertTrue(ranges and all(r.startswith("bytes=") for r in ranges))
            finally:
                server.shutdown(); server.server_close(); thread.join()


if __name__ == "__main__":
    unittest.main()
