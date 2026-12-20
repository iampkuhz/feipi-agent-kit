"""集成取证入口只清理本轮音频，保留原件、字幕和失败依据。"""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import extract_content as content


class AudioLifetimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.work = self.root / "text" / "bilibili-sample"
        self.source = self.root / "original.mp3"
        self.source.write_bytes(b"original")
        self.url = "https://www.bilibili.com/video/BVexample"
        self.manifest = content.new_manifest(self.url, "bilibili", "video")

    def generate(self, args, log, **kwargs):
        self.work.mkdir(parents=True, exist_ok=True)
        for name in ("speech.mp3", "speech.whisper.wav", "speech.m4a.part", "speech.webm.part-Frag2"):
            (self.work / name).write_bytes(b"temporary")
        (self.work / "speech.asr.json").write_text("{}")
        (self.work / "speech.srt").write_text("字幕")
        (self.work / "speech.txt").write_text("带时间的转写")
        log.write_text("测试回执")
        return 0, f"mode=whisper\ntext_path={self.work / 'speech.txt'}\n".encode()

    def check_files(self):
        self.assertEqual(sorted(p.name for p in self.work.glob("speech.*")),
                         ["speech.asr.json", "speech.srt", "speech.txt"])
        self.assertEqual(self.source.read_bytes(), b"original")
        self.assertEqual((self.root / "text-extraction.log").read_text(), "测试回执")

    def test_audio_gone_before_frames_even_if_summary_never_runs(self):
        with patch.object(content, "run_logged", side_effect=self.generate), \
             patch.object(content, "extract_frames", side_effect=lambda *a, **kw: self.check_files()) as frames:
            content.collect_video(self.url, self.root, self.manifest, media_info={"duration": 10})
        frames.assert_called_once()
        self.assertEqual((self.root / "asr.txt").read_text(), "带时间的转写")

    def test_failure_timeout_and_interruption(self):
        for code in (1, 124, None):
            with self.subTest(code=code):
                def failed(*args, **kwargs):
                    self.generate(*args, **kwargs)
                    if code is None:
                        raise InterruptedError()
                    return code, b""
                with patch.object(content, "run_logged", side_effect=failed):
                    if code is None:
                        with self.assertRaises(InterruptedError):
                            content.collect_text(self.url, self.root, self.manifest)
                    else:
                        self.assertEqual(content.collect_text(self.url, self.root, self.manifest), "text_extraction_failed")
                self.check_files()

    def test_never_follows_links_or_removes_existing_media(self):
        self.work.mkdir(parents=True)
        (self.work / "old.mp3").write_bytes(b"old")
        (self.work / "link.wav").symlink_to(self.source)
        (self.work / "outside").symlink_to(self.root)
        with patch.object(content, "run_logged", side_effect=self.generate):
            content.collect_text(str(self.source), self.root, self.manifest, "whisper")
        self.check_files()
        self.assertEqual((self.work / "old.mp3").read_bytes(), b"old")
        self.assertTrue((self.work / "link.wav").is_symlink())

    def test_note_extractor_owns_only_its_reserved_audio_input(self):
        self.manifest["platform"] = "xiaohongshu"
        rendered = self.root / "rendered-audio.m4a"
        rendered.write_bytes(b"audio")
        with patch.object(content, "run_logged", side_effect=self.generate), \
             patch.object(content, "extract_frames"):
            content.collect_video(self.url, self.root, self.manifest, media_info={"duration": 10}, audio_path=rendered)
        self.assertFalse(rendered.exists())
        self.check_files()


if __name__ == "__main__":
    unittest.main()
