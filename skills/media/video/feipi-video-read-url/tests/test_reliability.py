#!/usr/bin/env python3
"""运行真实公共函数；外部程序用隔离替身，不访问站点。"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


TESTS = Path(__file__).resolve().parent
SKILL = TESTS.parent
SCRIPTS = SKILL / "scripts"
LIB = SCRIPTS / "lib/yt_dlp_common.sh"


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.formula = self.root / "formula"
        (self.formula / "bin").mkdir(parents=True)
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.defpath,
                        AGENT_CHROME_PROFILE="", AGENT_YOUTUBE_COOKIE_FILE="")
        for name in ("python3", "grep"):
            (self.bin / name).symlink_to(shutil.which(name))
        self.program(self.bin / "brew", 'echo "{}"'.format(self.formula))

    def program(self, path, body):
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o755)

    def shell(self, command, *args, env=None):
        return subprocess.run(["/bin/bash", "-c", 'source "$1"; shift; ' + command,
                               "test", str(LIB)] + [str(a) for a in args],
                              env=env or self.env, capture_output=True, text=True,
                              errors="replace", timeout=30)

    def select(self):
        return self.shell('yt_common_select_ytdlp || exit 1; echo "$YT_DLP_BIN|$YT_DLP_VERSION"')

    def test_install_upgrades_selected_formula_only_and_check_is_read_only(self):
        log = self.root / 'updates'
        self.program(self.formula / 'bin/yt-dlp', 'echo 2026.08.19')
        self.program(self.bin / 'ffmpeg', 'exit 0')
        (self.bin / 'python3').unlink()
        self.program(self.bin / 'python3', 'exit 0')
        self.program(self.bin / 'brew', f'''
if [[ "$1" == --prefix ]]; then echo "{self.formula}"; exit 0; fi
echo "$*" >> "{log}"
''')
        command = ['/bin/bash', SCRIPTS / 'install_deps.sh']
        subprocess.run([*command, '--check'], env=self.env, capture_output=True, check=True)
        self.assertFalse(log.exists())
        result = subprocess.run(command, env=self.env, capture_output=True, text=True, errors="replace")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(log.read_text().splitlines(), ['update', 'upgrade --formula yt-dlp'])

    def test_skip_broken_and_unrecognized_candidates(self):
        good = self.formula / "bin/yt-dlp"
        self.program(good, "echo 2026.08.19")
        for body in ("echo custom-build", "echo 2027.01.01; exit 1", "exit 127",
                     "echo '2027.01.01 extra output'"):
            with self.subTest(body=body):
                self.program(self.bin / "yt-dlp", body)
                result = self.select()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(str(good) + "|2026.08.19", result.stdout)

    def test_equal_version_keeps_path_priority(self):
        for path in (self.bin / "yt-dlp", self.formula / "bin/yt-dlp"):
            self.program(path, "echo 2026.08.19")
        self.assertIn(str(self.bin / "yt-dlp") + "|", self.select().stdout)

    def test_nightly_and_packaging_suffix(self):
        self.program(self.bin / "yt-dlp", "echo 2026.08.19+package99")
        self.program(self.formula / "bin/yt-dlp", "echo 2026.08.19.120000")
        self.assertIn("|2026.08.19.120000", self.select().stdout)

    def test_only_invalid_candidates_fail_and_clear_state(self):
        self.program(self.bin / "yt-dlp", "exit 127")
        result = self.shell('YT_DLP_BIN=previous; if yt_common_select_ytdlp; then exit 9; fi; '
                            'test -z "$YT_DLP_BIN"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.select().returncode, 0)

    def test_dependency_check_uses_formula_without_path_command(self):
        self.program(self.formula / "bin/yt-dlp", "echo 2026.08.19")
        result = subprocess.run(["/bin/bash", str(SCRIPTS / "install_deps.sh"), "--check"],
                                env=self.env, capture_output=True, text=True, timeout=30)
        # 不依赖宿主转写模型是否存在，只核对 yt-dlp 的依赖结果。
        self.assertIn("[OK] yt-dlp", result.stdout)
        self.assertNotIn("[MISS] yt-dlp", result.stdout)
        self.assertIn("yt_dlp_path=" + str(self.formula / "bin/yt-dlp"), result.stderr)

    def convert(self, content):
        source, target = self.root / "source.srt", self.root / "target.txt"
        source.write_bytes(content)
        result = self.shell('yt_common_subtitle_to_text "$1" "$2"', source, target)
        return result, target

    def test_english_subtitles_prefer_original_and_do_not_fall_back_to_chinese(self):
        marker = self.root / "marker"
        marker.touch()
        os.utime(marker, (1, 1))
        chinese = self.root / "video.zh.vtt"
        automatic = self.root / "video.ai-en.vtt"
        english = self.root / "video.en.vtt"
        original = self.root / "video.en-orig.vtt"
        command = 'yt_common_find_new_subtitle_file "$1" "$2"'
        for path in (chinese, automatic, english, original):
            path.touch()
        options = dict(self.env, AGENT_VIDEO_LANGUAGE="en")
        for expected in (original, english, automatic):
            result = self.shell(command, self.root, marker, env=options)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), str(expected))
            expected.unlink()
        result = self.shell(command, self.root, marker, env=options)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        result = self.shell(command, self.root, marker, env=dict(self.env, AGENT_VIDEO_LANGUAGE=""))
        self.assertEqual(result.stdout.strip(), str(chinese))

    def test_youtube_login_handoff_resumes_same_video_with_local_cookie(self):
        self.program(self.bin / "curl", "echo 204")
        self.program(self.bin / "yt-dlp", r'''if [[ "$1" == --version ]]; then echo 2026.10.26; exit 0; fi
cookie=""
output=""
languages=""
request=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --cookies) cookie="$2"; shift ;;
    --output) output="$2"; shift ;;
    --sub-langs) languages="$2"; shift ;;
    --cookies-from-browser) exit 6 ;;
    https://*) request="$1" ;;
  esac
  shift
done
if [[ -z "$cookie" ]]; then
  echo 'ERROR: [youtube] Sign in to confirm you are not a bot' >&2
  exit 1
fi
printf '%s\n' "$cookie" >> "$AUTH_CALLS"
[[ "$languages" == 'en.*' ]] || exit 7
[[ "$request" == 'https://www.youtube.com/watch?v=example0001' ]] || exit 8
if ! grep -q 'fixture-private-value' "$cookie"; then
  echo 'ERROR: [youtube] Login required' >&2; exit 1
fi
cat > "${output%/*}/demo.en.vtt" <<'EOF'
WEBVTT

00:01.000 --> 00:02.000
A recovered English line.
EOF
printf '%s\n' 'simulated yt-dlp writeback' >> "$cookie"
''')
        cookie = self.root / "input-cookie.txt"
        original = "# Netscape HTTP Cookie File\n#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t2147483647.5\tSID\tfixture-private-value\n"
        cookie.write_text(original)
        trace = self.root / "auth-calls"
        options = dict(self.env, AUTH_CALLS=str(trace), AGENT_YOUTUBE_COOKIE_FILE=str(cookie),
                       AGENT_CHROME_PROFILE="unused-profile", AGENT_VIDEO_PROXY_PORT="", AGENT_VIDEO_LANGUAGE="en")
        url = "https://www.youtube.com/watch?v=example0001&list=fixture"
        base = self.root / "blocked"

        def invoke(source, output, *args, **overrides):
            return subprocess.run([sys.executable, str(SCRIPTS / "extract_content.py"), source, str(output), *args],
                                  env=dict(options, **overrides), capture_output=True, text=True, timeout=30)

        def manifest(root):
            return json.loads((root / "extraction_manifest.json").read_text())

        blocked = invoke(url, base)
        self.assertEqual(blocked.returncode, 1, blocked.stderr)
        self.assertIn("status=blocked", blocked.stdout)
        self.assertEqual(manifest(base)["content_id"], "example0001")
        self.assertEqual(manifest(base)["continuation"], {"action": "authorize_youtube", "language": "en"})
        self.assertIn("youtube_auth_required", manifest(base)["reasons"])
        self.assertFalse(trace.exists())

        recovered = self.root / "recovered"
        playlist_url = "https://www.youtube.com/playlist?list=fixture&v=example0001"
        playlist = self.root / "playlist"
        result = invoke(playlist_url, playlist)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("continuation", manifest(playlist))
        rejected = invoke(playlist_url, recovered, "--resume-from", str(playlist))
        self.assertIn("youtube_resume_source_or_state_mismatch", rejected.stderr)
        self.assertFalse(trace.exists())
        wrong = invoke(url + "2", recovered, "--resume-from", str(base))
        self.assertIn("youtube_resume_source_or_state_mismatch", wrong.stderr)
        missing = invoke(url, recovered, "--resume-from", str(base), AGENT_YOUTUBE_COOKIE_FILE="")
        self.assertIn("youtube_cookie_file_not_configured", missing.stderr)
        self.assertFalse(recovered.exists())

        bad_cookie = self.root / "bad-cookie.txt"
        bad_records = (
            ".youtube.com\tTRUE\t/\tTRUE\tSID\tprivate-malformed-value",
            ".youtube.com\tFALSE\t/\tTRUE\t2147483647\tSID\tprivate-malformed-value",
        )
        for record in bad_records:
            bad_cookie.write_text("# Netscape HTTP Cookie File\n" + record + "\n")
            malformed = invoke(url, recovered, "--resume-from", str(base), AGENT_YOUTUBE_COOKIE_FILE=str(bad_cookie))
            self.assertIn("youtube_cookie_file_invalid_format", malformed.stderr)
            self.assertNotIn("private-malformed-value", malformed.stdout + malformed.stderr)
            self.assertFalse(trace.exists())
            self.assertFalse(recovered.exists())
            check = subprocess.run(["bash", str(SCRIPTS / "setup_youtube_cookies.sh"), "--check"],
                                   env=dict(options, AGENT_YOUTUBE_COOKIE_FILE=str(bad_cookie)),
                                   capture_output=True, text=True, timeout=10)
            self.assertNotEqual(check.returncode, 0)
            self.assertEqual(check.stderr.strip(), "youtube_cookie_file_invalid_format")

        result = invoke(url, recovered, "--resume-from", str(base), AGENT_VIDEO_LANGUAGE="zh")
        self.assertEqual(result.returncode, 2, result.stderr)
        data = manifest(recovered)
        self.assertNotIn("continuation", data)
        self.assertEqual(data["channels"]["subtitles"]["status"], "complete")
        self.assertEqual(data["channels"]["frames"]["reasons"], ["youtube_public_frames_unavailable"])
        self.assertIn("[00:01] A recovered English line.", (recovered / "subtitles.txt").read_text())
        self.assertEqual(cookie.read_text(), original)
        calls = trace.read_text().splitlines()
        self.assertEqual(len(calls), 1)
        self.assertNotEqual(Path(calls[0]), cookie)
        self.assertFalse(Path(calls[0]).exists())
        self.assertTrue(all("fixture-private-value" not in item.read_text(errors="replace")
                            for item in recovered.rglob("*") if item.is_file()))
        self.assertEqual(manifest(base)["status"], "blocked")

        expired = self.root / "expired"
        cookie.write_text("# Netscape HTTP Cookie File\n")
        result = invoke(url, expired, "--resume-from", str(base))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("status=blocked", result.stdout)
        self.assertEqual(manifest(expired)["continuation"], manifest(base)["continuation"])
        self.assertEqual(cookie.read_text(), "# Netscape HTTP Cookie File\n")

    def test_youtube_cookie_warnings_hide_rejected_record(self):
        log = self.root / "auth.log"
        log.write_text("WARNING: skipping cookie file entry due to invalid length 6: 'private-cookie-value'\n"
                       "http.cookiejar.LoadError: invalid Netscape format cookies file: 'private-cookie-value'\n"
                       "ERROR: [youtube] Sign in to confirm your age\n")
        result = self.shell('yt_common_print_diagnostic "$1"', log)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("youtube_cookie_file_invalid_format"), 2)
        self.assertIn("Sign in to confirm your age", result.stdout)
        self.assertNotIn("private-cookie-value", result.stdout)

    def test_youtube_terminal_error_separates_login_rate_limit_and_historical_warning(self):
        log = self.root / "yt-dlp.log"
        command = 'yt_common_report_youtube_failure "$1"'
        cases = (
            ("subtitle_download", "ERROR: [youtube] Sign in to confirm your age", "youtube_auth_required"),
            ("media_download", "ERROR: HTTP Error 429: Too Many Requests", "youtube_rate_limited"),
            ("media_download", "ERROR: HTTP Error 403: Forbidden", "youtube_media_download_blocked"),
            ("transcription", "ERROR: [youtube] Sign in to confirm your age", "youtube_text_extraction_failed"),
        )
        for stage, terminal, expected in cases:
            with self.subTest(stage=stage, expected=expected):
                log.write_text(f"pipeline_stage={stage}\nWARNING: HTTP Error 429\n{terminal}\n")
                result = self.shell(command, log)
                self.assertEqual(result.returncode, 0)
                self.assertIn(f"diagnostic_code={expected}\n", result.stderr)

    def test_bad_utf8_keeps_last_cue(self):
        result, target = self.convert(
            b"1\n00:00:00,000 --> 00:00:01,000\nfirst\n\n"
            b"2\n00:53:01,000 --> 00:53:02,000\nbad \xff byte\n\n"
            b"3\n02:33:38,620 --> 02:33:39,180\nlast\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("\ufffd", target.read_text())
        self.assertIn("[02:33:38] last", target.read_text())
        self.assertIn("subtitle_encoding_replaced_bytes=1", result.stderr)
        self.assertIn("subtitle_cue_count=3", result.stderr)

    def test_malformed_last_cue_preserves_existing_target(self):
        target = self.root / "target.txt"
        target.write_text("previous complete result")
        result, _ = self.convert(b"1\n00:00:00,000 --> 00:00:01,000\nfirst\n\n"
                                 b"2\nbroken --> timestamp\nlast\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(target.read_text(), "previous complete result")
        self.assertFalse(list(self.root.glob(".subtitle-text-*")))

    def test_empty_transcript_does_not_publish(self):
        result, target = self.convert(b"WEBVTT\n\nNOTE no subtitles\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(target.exists())

    def test_vtt_ids_tags_and_numeric_body(self):
        result, target = self.convert(
            b"WEBVTT\n\nNOTE ignore me\n\ncue-id\n00:01.000 --> 00:02.000 align:start\n"
            b"<c>hello</c>\n42\n\nsecond-id\n00:02.000 --> 00:03.000\nlast\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(target.read_text(), "- [00:01] hello\n  42\n- [00:02] last\n")

    def test_reuse_rebuilds_partial_text_and_propagates_failure(self):
        self.program(self.bin / "uname", "echo Darwin")
        import wave
        with wave.open(str(self.root / "video.whisper.wav"), "wb") as audio:
            audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            audio.writeframes(b"\x00\x00" * (31 * 16000))
        srt = self.root / "video.srt"
        target = self.root / "video.txt"
        target.write_text("old partial result")
        import hashlib
        import json
        import sys
        from importlib.util import spec_from_file_location, module_from_spec
        from unittest.mock import patch
        spec = spec_from_file_location("omlx", SCRIPTS / "lib/omlx_transcribe.py")
        client = module_from_spec(spec)
        with patch.object(sys, "path", [str(SCRIPTS / "lib"), *sys.path]):
            spec.loader.exec_module(client)
        chunks = [{"start_frame": 0, "end_frame": 480000, "start": 0, "end": 30,
                   "text": "", "cut_reason": "pause"},
                  {"start_frame": 480000, "end_frame": 496000, "start": 30, "end": 31,
                   "text": "last", "cut_reason": "end"}]
        srt_data, txt_data = client.transcript_outputs(chunks)
        srt.write_text(srt_data)
        record = dict(client.fingerprint(self.root / "video.whisper.wav", "zh"),
                      timestamp_source="audio_chunk", duration_seconds=31,
                      chunks=chunks, srt_sha256=hashlib.sha256(srt.read_bytes()).hexdigest(),
                      text_sha256=hashlib.sha256(txt_data.encode()).hexdigest())
        (self.root / "video.asr.json").write_text(json.dumps(record))
        call = 'yt_common_run_whisper_mode_from_url url "$1" zh'
        result = self.shell(call, self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("[00:00:30]", target.read_text())
        srt.write_text("no timestamp")
        result = self.shell(call, self.root)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("text_file=", result.stdout)

    # 容器中两次创建可能落在同一时间刻度。固定同一时间，模拟 yt-dlp 的真实目标行，
    # 这样三个用例都必须进入转写阶段，不能靠文件时间差碰巧选中音频。
    audio_fixture = '''
        emit_audio() {
            touch -r "$marker" "$TEST_ROOT/audio.mp3" || return 1
            echo "[ExtractAudio] Destination: $TEST_ROOT/audio.mp3"
        }
    '''

    def test_recovered_download_then_transcription_failure(self):
        self.program(self.bin / "uname", "echo Darwin")
        helper = self.root / "helper"
        self.program(helper, 'echo "missing model"; exit 1')
        log = self.root / "attempt.log"
        result = self.shell(self.audio_fixture + '''
            download() { echo 'ERROR: HTTP Error 403: Forbidden'; emit_audio; }
            ffmpeg() { touch "${!#}"; }
            TEST_ROOT="$1"
            python3() {
              if [[ "$1" == */omlx_transcribe.py ]]; then bash "$ASR_HELPER" "${@:2}"; else command python3 "$@"; fi
            }
            ASR_HELPER="$2"
            if yt_common_run_whisper_mode_from_url url "$1" zh download >"$3" 2>&1; then exit 9; fi
            yt_common_report_youtube_failure "$3"
        ''', self.root, helper, log)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("failure_stage=transcription", result.stderr)
        self.assertNotIn("youtube_media_download_blocked", result.stderr)

    def test_unknown_freshness_is_not_zero(self):
        log = self.root / "last.log"
        log.write_text("pipeline_stage=media_download\nERROR: HTTP Error 403\n"
                       "WARNING: GVS PO Token\n")
        result = self.shell('yt_common_report_youtube_failure "$1"', log)
        self.assertIn("yt_dlp_stale=unknown", result.stderr)
        self.assertIn("gvs_po_token_observed=1", result.stderr)
        self.assertNotIn("gvs_po_token_required", result.stderr)

    def test_metadata_survives_bad_bytes_in_transcription_log(self):
        self.program(self.bin / "uname", "echo Darwin")
        helper = self.root / "helper"
        self.program(helper, '''
            printf '\\377\\n'
            printf 'model=test-model\\ndevice=test-device\\n'
            printf '1\\n00:00:00,000 --> 00:00:01,000\\nlast\\n' > "$2.srt"
        ''')
        result = self.shell(self.audio_fixture + '''
            download() { emit_audio; }
            ffmpeg() { touch "${!#}"; }
            TEST_ROOT="$1"
            python3() {
              if [[ "$1" == */omlx_transcribe.py ]]; then bash "$ASR_HELPER" "${@:2}"; else command python3 "$@"; fi
            }
            ASR_HELPER="$2"
            yt_common_run_whisper_mode_from_url url "$1" zh download
        ''', self.root, helper)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("model=test-model", result.stdout)
        self.assertNotIn("illegal byte sequence", result.stderr)

    def test_fresh_conversion_failure_does_not_return_text_path(self):
        self.program(self.bin / "uname", "echo Darwin")
        helper = self.root / "helper"
        self.program(helper, 'echo malformed > "$2.srt"')
        result = self.shell(self.audio_fixture + '''
            download() { emit_audio; }
            ffmpeg() { touch "${!#}"; }
            TEST_ROOT="$1"
            python3() {
              if [[ "$1" == */omlx_transcribe.py ]]; then bash "$ASR_HELPER" "${@:2}"; else command python3 "$@"; fi
            }
            ASR_HELPER="$2"
            if yt_common_run_whisper_mode_from_url url "$1" zh download; then exit 9; else exit 7; fi
        ''', self.root, helper)
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertIn("pipeline_stage=transcription", result.stderr)
        self.assertNotIn("text_file=", result.stdout)
        self.assertFalse((self.root / "audio.txt").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
