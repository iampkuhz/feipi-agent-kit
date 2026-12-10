#!/usr/bin/env python3
"""字幕/ASR + 按需关键帧，输出统一 extraction manifest。"""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from urllib.parse import urlsplit

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS / "lib"))
from content_manifest import (artifact, channel, diagnostic, finish, new_manifest, platform,
                              prepare_output, public_env, resolve_media, run_logged, safe_path, write_json)
from extract_frames import extract_frames
from validate_extraction import validate


def collect_text(text_source, root, manifest, mode="auto", env=None):
    log = root / "text-extraction.log"
    args = ["bash", str(SCRIPTS / "extract_video_text.sh"), text_source, str(root / "text"), mode]
    code, output = run_logged(args, log, timeout=1800, env=env)
    (root / "text-entrypoint.txt").write_bytes(output)
    fields = dict(line.split("=", 1) for line in output.decode(errors="replace").splitlines() if "=" in line)
    text = Path(fields.get("text_path", root / "missing"))
    if code == 0 and text.is_file() and text.resolve().is_relative_to(root):
        kind = "asr" if fields.get("mode") == "whisper" else "subtitles"
        target = root / f"{kind}.txt"
        shutil.copyfile(text, target)
        anchor = {"type": "time_range", "start_seconds": 0,
                  "end_seconds": manifest["metadata"].get("duration_seconds"), "timestamps": "inline"}
        artifact(manifest, root, kind, kind, target, anchor, source_url=manifest["canonical_url"])
        channel(manifest, kind, "complete", provenance="omlx" if kind == "asr" else "platform_subtitles",
                **({"model": fields.get("asr_model"), "timestamp_source": "audio_chunk",
                    "timestamp_precision_seconds": 30} if kind == "asr" else {}))
        if kind == "asr":
            channel(manifest, "subtitles", "unavailable", "subtitles_unavailable_used_asr")
        title = fields.get("video_title")
        if title and manifest["metadata"]["title"] is None:
            manifest["metadata"]["title"] = title
        return None
    else:
        reason = diagnostic(log)
        if manifest["platform"] == "youtube" and reason in ("youtube_auth_required", "youtube_rate_limited"):
            channel(manifest, "subtitles", "unavailable", reason)
            channel(manifest, "asr", "unavailable", reason)
            if reason == "youtube_auth_required":
                language = (os.environ if env is None else env).get("AGENT_VIDEO_LANGUAGE") or "zh"
                manifest["continuation"] = {"action": "authorize_youtube", "language": language}
            return reason
        subtitle_logs = list((root / "text").glob("*/logs/*subtitle*.log"))
        whisper_logs = list((root / "text").glob("*/logs/*whisper*.log"))
        sub_reason = diagnostic(subtitle_logs[-1]) if subtitle_logs else reason
        asr_reason = diagnostic(whisper_logs[-1]) if whisper_logs else reason
        if whisper_logs and "Requested format is not available" in whisper_logs[-1].read_text(errors="replace"):
            asr_reason = "independent_audio_stream_unavailable"
        channel(manifest, "subtitles", "unavailable", sub_reason)
        previous_reasons = manifest["channels"]["asr"]["reasons"]
        channel(manifest, "asr", "unavailable", *previous_reasons, asr_reason, "audio_only_required_no_full_video_fallback")
        return reason


def collect_video(url, root, manifest, times=None, media_info=None, audio_path=None):
    info = media_info
    try:
        info = info or resolve_media(url, SCRIPTS, root)
        source = root / "video-source.json"
        write_json(source, info)
        artifact(manifest, root, "video-source", "source", source, {"type": "metadata"})
        manifest["content_id"] = manifest["content_id"] or info.get("id")
        if manifest["metadata"]["title"] is None:
            manifest["metadata"]["title"] = info.get("title")
        manifest["metadata"]["duration_seconds"] = info.get("duration")
        if manifest["platform"] != "xiaohongshu":
            manifest["canonical_url"] = info.get("webpage_url") or url
        channel(manifest, "source", "complete")
    except ValueError as error:
        if manifest["channels"]["source"]["status"] != "complete":
            channel(manifest, "source", "unavailable", str(error))
    mode = "whisper" if audio_path is not None else "auto"
    reason = collect_text(str(audio_path) if audio_path is not None else url, root, manifest, mode)
    if reason == "youtube_rate_limited" or (reason == "youtube_auth_required" and info is None):
        channel(manifest, "frames", "unavailable", reason)
        return
    finish(manifest, root)
    extract_frames(url, root, manifest, SCRIPTS, info=info, times=times)


def resume_youtube(url, base_dir, output_dir):
    base = Path(base_dir).expanduser().resolve()
    manifest = validate(base)
    continuation = manifest.get("continuation", {})
    address = urlsplit(url)
    if (platform(url) != "youtube" or address.scheme not in ("http", "https") or address.username is not None
            or manifest["platform"] != "youtube" or manifest["original_url"] != url
            or continuation.get("action") != "authorize_youtube"):
        raise ValueError("youtube_resume_source_or_state_mismatch")
    cookie = os.environ.get("AGENT_YOUTUBE_COOKIE_FILE")
    if not cookie:
        raise ValueError("youtube_cookie_file_not_configured")
    cookie_path = Path(cookie).expanduser()
    if not cookie_path.is_file():
        raise ValueError("youtube_cookie_file_unavailable")
    # yt-dlp 会写回 Cookie 文件。只把本轮副本交给它，公开元数据和抽帧继续使用匿名环境。
    with tempfile.TemporaryDirectory(prefix="feipi-youtube-cookie-") as private_dir:
        temporary_cookie = Path(private_dir) / "cookies.txt"
        try:
            with cookie_path.open("rb") as source:
                if source.readline(80).rstrip(b"\r\n") not in (b"# Netscape HTTP Cookie File", b"# HTTP Cookie File"):
                    raise ValueError("youtube_cookie_file_invalid_format")
                source.seek(0)
                temporary_cookie.touch(mode=0o600)
                with temporary_cookie.open("wb") as target:
                    shutil.copyfileobj(source, target)
        except OSError:
            raise ValueError("youtube_cookie_file_unavailable") from None
        root = prepare_output(output_dir)
        for item in manifest["artifacts"]:
            dest = safe_path(root, item["path"])
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(safe_path(base, item["path"]), dest)
        del manifest["continuation"]
        for kind in ("subtitles", "asr"):
            channel(manifest, kind, "not_applicable")
        if manifest["channels"]["frames"]["reasons"] == ["youtube_auth_required"]:
            channel(manifest, "frames", "unavailable", "youtube_public_frames_unavailable")
        env = public_env()
        env["AGENT_YOUTUBE_COOKIE_FILE"] = str(temporary_cookie)
        env["AGENT_VIDEO_LANGUAGE"] = continuation["language"]
        collect_text(address._replace(scheme="https").geturl(), root, manifest, env=env)
    return root, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("output_dir")
    parser.add_argument("--frame-times", help="仅兼容首帧0；提取后用字幕选帧计划追加0至5帧")
    parser.add_argument("--resume-from", help="同一 YouTube 视频的待授权清单目录，使用本机 AGENT_YOUTUBE_COOKIE_FILE")
    args = parser.parse_args()
    source = platform(args.url)
    if args.resume_from:
        if args.frame_times or source != "youtube":
            parser.error("--resume-from 只恢复同一 YouTube 视频的文字提取")
        root, manifest = resume_youtube(args.url, args.resume_from, args.output_dir)
    elif source == "xiaohongshu":
        # 图文/视频判断、文案证据和登录诊断均复用笔记入口。
        entry = SCRIPTS.parent.parent / "feipi-xiaohongshu-read-note/scripts/extract_note.py"
        if not entry.is_file():
            parser.error("小红书请同时安装 feipi-xiaohongshu-read-note")
        import subprocess
        command = [sys.executable, str(entry), args.url, args.output_dir]
        if args.frame_times:
            command += ["--frame-times", args.frame_times]
        return subprocess.call(command)
    elif source == "unknown":
        parser.error("通用 manifest 入口当前支持 YouTube/Bilibili/小红书；其他既有来源继续使用原入口")
    else:
        root = prepare_output(args.output_dir)
        manifest = new_manifest(args.url, source, "video")
        collect_video(args.url, root, manifest, args.frame_times.split(",") if args.frame_times else None)
    code = finish(manifest, root)
    print(f"manifest_path={root / 'extraction_manifest.json'}\nstatus={manifest['status']}")
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
