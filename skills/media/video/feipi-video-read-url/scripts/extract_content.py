#!/usr/bin/env python3
"""字幕/ASR + 按需关键帧，输出统一 extraction manifest。"""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS / "lib"))
from content_manifest import (artifact, channel, diagnostic, finish, new_manifest, platform,
                              prepare_output, public_env, resolve_media, run_logged, safe_path, write_json)
from extract_frames import extract_frames
from transcription_audio import transcription
from validate_extraction import validate
from video_identity import youtube_single_video_id
from youtube_credentials import cookie_file_text


def collect_text(text_source, root, manifest, mode="auto", env=None):
    log = root / "text-extraction.log"
    args = ["bash", str(SCRIPTS / "extract_video_text.sh"), text_source, str(root / "text"), mode]
    with transcription(root, text_source, manifest["platform"]):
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
                video_id = youtube_single_video_id(manifest["original_url"])
                if video_id and manifest["content_id"] in (None, video_id):
                    manifest["content_id"] = video_id
                    language = (os.environ if env is None else env).get("AGENT_VIDEO_LANGUAGE") or "zh"
                    manifest["continuation"] = {"action": "authorize_youtube", "language": language}
            return reason
        subtitle_logs = list((root / "text").glob("*/logs/*subtitle*.log"))
        whisper_logs = list((root / "text").glob("*/logs/*whisper*.log"))
        sub_reason = diagnostic(subtitle_logs[-1]) if subtitle_logs else reason
        asr_reason = diagnostic(whisper_logs[-1]) if whisper_logs else reason
        audio_log = whisper_logs[-1].read_text(errors="replace") if whisper_logs else ""
        if (manifest["platform"] == "bilibili" and "pipeline_stage=transcription" not in audio_log
                and ("UNEXPECTED_EOF_WHILE_READING" in audio_log or "Connection reset by peer" in audio_log)):
            asr_reason = "bilibili_audio_connection_failed"
        elif "Requested format is not available" in audio_log:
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
    if manifest.get("evidence_scope") == "text_only":
        return
    if reason == "youtube_rate_limited" or (reason == "youtube_auth_required" and info is None):
        channel(manifest, "frames", "unavailable", reason)
        return
    finish(manifest, root)
    extract_frames(url, root, manifest, SCRIPTS, info=info, times=times)


def resume_youtube(url, base_dir, output_dir):
    base = Path(base_dir).expanduser().resolve()
    manifest = validate(base)
    continuation = manifest.get("continuation", {})
    video_id = youtube_single_video_id(url)
    if (not video_id or manifest["platform"] != "youtube" or manifest["original_url"] != url
            or manifest["content_id"] != video_id or continuation.get("action") != "authorize_youtube"):
        raise ValueError("youtube_resume_source_or_state_mismatch")
    cookie = cookie_file_text(os.environ.get("AGENT_YOUTUBE_COOKIE_FILE"))
    # yt-dlp 会写回 Cookie 文件。只把本轮副本交给它，公开元数据和抽帧继续使用匿名环境。
    with tempfile.TemporaryDirectory(prefix="feipi-youtube-cookie-") as private_dir:
        temporary_cookie = Path(private_dir) / "cookies.txt"
        temporary_cookie.touch(mode=0o600)
        temporary_cookie.write_text(cookie, encoding="utf-8")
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
        collect_text(f"https://www.youtube.com/watch?v={video_id}", root, manifest, env=env)
    return root, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("output_dir")
    parser.add_argument("--opencli", action="store_true", help="小红书使用 OpenCLI 后台读取可见页面")
    media = parser.add_mutually_exclusive_group()
    media.add_argument("--text-only", action="store_true", help="仅取正文、字幕或转写，跳过原图、封面及所有视频帧")
    media.add_argument("--frame-times", help="仅兼容首帧0；提取后用字幕选帧计划追加0至24帧")
    parser.add_argument("--resume-from", help="同一 YouTube 视频的待授权清单目录，使用本机 AGENT_YOUTUBE_COOKIE_FILE")
    args = parser.parse_args()
    source = platform(args.url)
    if args.opencli and source != "xiaohongshu":
        parser.error("--opencli 取证仅用于小红书。视频详情查询用 opencli_media.py")
    if args.resume_from:
        if args.frame_times or args.text_only or source != "youtube":
            parser.error("--resume-from 只恢复同一 YouTube 视频的文字提取")
        root, manifest = resume_youtube(args.url, args.resume_from, args.output_dir)
    elif source == "xiaohongshu":
        # 图文/视频判断、文案证据和登录诊断均复用笔记入口。
        from opencli_bridge import note_scripts
        entry = note_scripts() / "extract_note.py"
        if not entry.is_file():
            parser.error("小红书请同时安装 feipi-xiaohongshu-read-note")
        import subprocess
        command = [sys.executable, str(entry), args.url, args.output_dir]
        if args.opencli:
            command.append("--opencli")
        if args.text_only:
            command.append("--text-only")
        if args.frame_times:
            command += ["--frame-times", args.frame_times]
        return subprocess.call(command)
    elif source == "unknown":
        parser.error("通用 manifest 入口当前支持 YouTube/Bilibili/小红书；其他既有来源继续使用原入口")
    else:
        root = prepare_output(args.output_dir)
        manifest = new_manifest(args.url, source, "video")
        if args.text_only:
            manifest["evidence_scope"] = "text_only"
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
