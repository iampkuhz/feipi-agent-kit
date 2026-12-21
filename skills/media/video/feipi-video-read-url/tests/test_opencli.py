"""隔离站点调用，核对浏览器、单条资源与下载的独立边界。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import opencli_media as media
import opencli_bridge as bridge

YOUTUBE = "https://youtu.be/BaW_jenozKc"
BILI = "https://www.bilibili.com/video/BV1Q5411x7LJ?p=2"
XHS = "https://www.xiaohongshu.com/explore/" + "a" * 24
DOUYIN = "https://www.douyin.com/video/1234567890123456789"


def rows(**fields):
    return [{"field": name, "value": value} for name, value in fields.items()]


class OpenCli(unittest.TestCase):
    def test_bridge_and_login(self):
        with patch.object(bridge, "invoke", return_value={"daemonRunning": True, "extensionConnected": False}):
            with self.assertRaisesRegex(bridge.Failure, "bridge_disconnected"):
                bridge.bridge()
        with patch.object(bridge, "read", return_value={"site": "youtube", "logged_in": True, "name": "private"}):
            report = bridge.identity("youtube")
            self.assertNotIn("private", str(report))
            self.assertEqual(report["downloader"], "unchecked")
            self.assertNotIn("manual_login", bridge.diagnosis("youtube", "login_required"))
        for site in media.SITES:
            with patch.object(bridge, "read", return_value={"site": site, "logged_in": False}), \
                    patch.object(bridge, "capabilities", return_value={site + " login": "write"}):
                report = bridge.diagnosis(site, "login_required")
                self.assertEqual(report["manual_login"], f"opencli {site} login --window foreground")
                self.assertEqual(report["recheck"], f"opencli {site} whoami --window background")
            with patch.object(bridge, "capabilities", return_value={}):
                self.assertNotIn("manual_login", bridge.diagnosis(site, "login_required", checking=True))

    def test_read_only_sites_use_background_without_changing_user_settings(self):
        def reply(data):
            return subprocess.CompletedProcess([], 0, json.dumps({"ok": True, "data": data}))

        ready = reply({"daemonRunning": True, "extensionConnected": True, "connectivity": {"ok": True}})
        for site in media.SITES:
            commands = reply({"commands": [{"command": site + " whoami", "access": "read"}]})
            user = reply({"site": site, "logged_in": True})
            with self.subTest(site=site), patch.dict(os.environ, OPENCLI_WINDOW="foreground",
                                                      OPENCLI_PROFILE="selected"), \
                    patch.object(bridge.shutil, "which", return_value="opencli"), \
                    patch.object(subprocess, "run", side_effect=[commands, ready, user]) as run:
                self.assertEqual(bridge.identity(site)["identity"], "logged_in")
                self.assertEqual(os.environ["OPENCLI_WINDOW"], "foreground")
                self.assertEqual([c.args[0][1] for c in run.call_args_list], ["list", "doctor", site])
                for call in run.call_args_list:
                    env = call.kwargs["env"]
                    self.assertEqual(env["OPENCLI_WINDOW"], "background")
                    self.assertEqual(env["OPENCLI_PROFILE"], "selected")
                    self.assertNotIn("--profile", call.args[0])

    def test_error_classes_and_no_raw_output(self):
        for code, message, reason in [
            ("AUTH_REQUIRED", "HTTP 429", "rate_limited"), ("BROWSER_CONNECT", "", "bridge_disconnected"),
            ("AUTH_REQUIRED", "captcha", "verification_required"), ("AUTH_REQUIRED", "", "login_required"),
            ("TIMEOUT", "", "network_request_failed"), ("", "403", "access_denied"),
            ("LOGIN_WALL", "", "access_unknown"), ("", "404", "content_unavailable")]:
            with self.subTest(code=code, message=message):
                self.assertEqual(bridge.classify(code, message, 77), reason)
        payload = {"ok": False, "error": {"code": "AUTH_REQUIRED", "message": "private"}}
        with patch.object(bridge.shutil, "which", return_value="opencli"), \
                patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 77, json.dumps(payload))):
            with self.assertRaisesRegex(bridge.Failure, "^login_required$"):
                bridge.invoke("youtube", "whoami")

    def test_search_is_read_only_and_deduplicated(self):
        for site, url in zip(media.SITES, (XHS, YOUTUBE, BILI, DOUYIN)):
            items = [{"url": url, "title": "候选"}, {"url": url}, {"url": "https://example.invalid/"}]
            with patch.object(media, "read", return_value=items) as command:
                self.assertEqual(len(media.search(site, "测试")["candidates"]), 1)
                command.assert_called_once_with(site, "search", "测试", "--limit", "10")
        with patch.object(bridge, "capabilities", return_value={"youtube search": "write"}):
            with self.assertRaisesRegex(bridge.Failure, "unsupported_command"):
                bridge.read("youtube", "search", "词")

    def test_xhs_search_link_reaches_detail_with_same_identity_and_query(self):
        query = "?xsec_token=test%2Bvalue"
        link = XHS.replace("/explore/", "/search_result/") + query
        with patch.object(media, "read", return_value=[{"url": link}]):
            candidate = media.search("xiaohongshu", "测试")["candidates"][0]
        with patch.object(media, "visible_note", return_value={"note": {"type": "normal"}}) as visible:
            with self.assertRaisesRegex(bridge.Failure, "not_a_video"):
                media.detail("xiaohongshu", candidate["url"])
            self.assertEqual(visible.call_args.args[0], XHS + query)

    def test_youtube_does_not_download_or_forward_playlist(self):
        with patch.object(media, "read", return_value=rows(videoId="BaW_jenozKc", playabilityStatus="OK",
                                                         title="标题", duration="15s")) as cmd:
            data, url = media.detail("youtube", YOUTUBE + "?list=other")
            self.assertEqual(data["id"], "BaW_jenozKc")
            self.assertNotIn("list=", url)
            cmd.assert_called_once_with("youtube", "video", url)
        with patch.object(media, "read", return_value=rows(videoId="other")):
            with self.assertRaisesRegex(bridge.Failure, "identity_mismatch"):
                media.detail("youtube", YOUTUBE)
        with patch.object(media, "read", return_value=rows(videoId="BaW_jenozKc", playabilityStatus="LOGIN_REQUIRED")):
            with self.assertRaisesRegex(bridge.Failure, "login_required"):
                media.detail("youtube", YOUTUBE)

    def test_bili_parts_and_douyin_gallery(self):
        with patch.object(media, "read", return_value=rows(bvid="BV1Q5411x7LJ", page="2",
                                                         requires_payment="false", duration_sec="30")) as cmd:
            info, url = media.detail("bilibili", BILI)
            self.assertEqual(url, BILI)
            self.assertTrue(info["id"].endswith("_p2"))
            cmd.assert_called_once_with("bilibili", "video", "BV1Q5411x7LJ", "--page", "2")
            with self.assertRaisesRegex(bridge.Failure, "identity_mismatch"):
                media.detail("bilibili", BILI[:-1] + "1")
        with patch.object(media, "read", return_value=[{"aweme_id": DOUYIN.split("/")[-1], "images": ["图"]}]):
            with self.assertRaisesRegex(bridge.Failure, "not_a_video"):
                media.detail("douyin", DOUYIN)
        for url in ["BaW_jenozKc", "a"*24, "https://douyin.com.invalid/video/1", "https://user@youtu.be/test"]:
            with self.assertRaises(ValueError):
                media.site_for(url)

    def test_downloader_auth_and_wrong_id(self):
        info = {"site": "youtube", "id": "BaW_jenozKc", "duration": 2}
        for code, out, err, reason in [(1, b"", b"Sign in", "downloader_auth_required"),
                                       (0, b'{"id":"wrong"}', b"", "downloader_identity_mismatch")]:
            with tempfile.TemporaryDirectory() as tmp, patch.object(media, "ytdlp_binary", return_value="yt-dlp"), \
                    patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], code, out, err)) as call:
                with self.assertRaisesRegex(bridge.Failure, reason):
                    media.download(info, YOUTUBE, tmp)
                args = call.call_args.args[0]
                self.assertIn("--ignore-config", args)
                self.assertNotIn("--cookies-from-browser", args)
                self.assertEqual(list(Path(tmp).iterdir()), [])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 ffmpeg 和 ffprobe")
    def test_real_container_and_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "media.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64",
                            "-f", "lavfi", "-i", "sine", "-t", "2", "-c:v", "mpeg4", path], check=True)
            media.verify_media(path, 2)
            with self.assertRaisesRegex(bridge.Failure, "media_incomplete"):
                media.verify_media(path, 10)
            path.write_bytes(path.read_bytes()[:300])
            with self.assertRaisesRegex(bridge.Failure, "media_incomplete"):
                media.verify_media(path, 2)


if __name__ == "__main__":
    unittest.main()
