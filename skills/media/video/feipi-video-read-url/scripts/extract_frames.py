#!/usr/bin/env python3
"""远程输入端 seek 抽帧。仅允许 Range 媒体或 HLS；不缓存完整原视频。"""

import argparse
import copy
import json
from pathlib import Path
import re
import shutil
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from content_manifest import (artifact, channel, finite_seconds, new_manifest, prepare_output,
                              resolve_media, run_logged, visual_pending, finish, write_json, safe_path)
from validate_extraction import validate
from frame_plan import MAX_EXTRA, POLICY, validate_plan


def frame_times(duration, requested=None):
    values = sorted(set(finite_seconds(v) for v in (requested if requested is not None else [0])))
    if len([t for t in values if t > 0]) > MAX_EXTRA:
        raise ValueError("extra_frame_budget_exceeded")
    if duration and any(t >= duration for t in values):
        raise ValueError("timestamp_outside_duration")
    return sorted(set([0.0] + values))


def media_candidates(info):
    candidates = info.get("formats") or [info]
    valid = [f for f in candidates if f.get("url") and f.get("vcodec") != "none"
             and urlsplit(f["url"]).scheme in ("http", "https")
             and f.get("ext") in ("mp4", "webm", "m3u8")
             and f.get("protocol") in (None, "https", "http", "m3u8_native", "m3u8")]
    if not valid:
        raise ValueError("on_demand_video_stream_unavailable")
    # 优先足够读字的分辨率，避免选择纯音频或分片专有协议。
    return sorted(valid, key=lambda f: (abs((f.get("height") or 720) - 720), f.get("tbr") or 0))


def media_candidate(info):
    return media_candidates(info)[0]


def seekable_media(info, platform):
    """在同一视频的可用格式中选择支持按需读取的线路，不跨视频或分集。"""
    formats = media_candidates(info)
    # 不重复探测同一地址。其他平台保留原有选流和授权行为。
    unique = {}
    for item in formats:
        unique.setdefault(item["url"], item)
    options = list(unique.values())[:4 if platform == "bilibili" else 1]
    for index, media in enumerate(options):
        headers = request_headers(info, media)
        try:
            return media, headers, check_seekable(media, headers)
        except (OSError, ValueError) as exc:
            if isinstance(exc, HTTPError) and exc.code not in (500, 502, 503, 504):
                raise
            if isinstance(exc, ValueError) and str(exc) != "http_range_not_supported":
                raise
            if index + 1 == len(options):
                raise


def browser_media(root, manifest):
    """从本批已保存的页面读取同一笔记的媒体来源。"""
    if manifest["platform"] != "xiaohongshu":
        return None
    source = next((a for a in manifest["artifacts"] if a["id"] == "video-source" and a["kind"] == "source"), None)
    if source is None:
        return None
    try:
        info = json.loads(safe_path(root, source["path"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (not isinstance(info, dict) or info.get("provenance") != "browser_page_asset"
            or info.get("id") != manifest["content_id"] or not isinstance(info.get("formats"), list)):
        return None
    formats = []
    for entry in info["formats"]:
        url = entry.get("url") if isinstance(entry, dict) else None
        if isinstance(url, str) and re.fullmatch(
                r"https://sns-video(?:-[a-z0-9]+)?\.xhscdn\.com/stream/[^?#\s]+\.(mp4|m4s)(?:\?[^#\s]*)?", url, re.I):
            formats.append({"url": url, "ext": "mp4", "protocol": "https", "vcodec": "unknown"})
    if formats:
        return {"formats": formats, "duration": info.get("duration"),
                "http_headers": {"Referer": "https://www.xiaohongshu.com/"}}
    return None


def request_headers(info, media):
    headers = {**info.get("http_headers", {}), **media.get("http_headers", {})}
    allowed = ("user-agent", "referer", "origin", "accept")
    return {k: str(v) for k, v in headers.items()
            if k.lower() in allowed and not re.search(r"[\r\n]", str(v))}


def check_seekable(media, headers, opener=urlopen):
    url = media["url"]
    if "m3u8" in (media.get("protocol") or "") or urlsplit(url).path.endswith(".m3u8"):
        # ffmpeg 的 HLS demuxer 读取清单后仅 seek 到目标分片。
        return "hls_segments"
    req = Request(url, headers={**headers, "Range": "bytes=0-0"})
    with opener(req, timeout=15) as response:
        if response.status != 206 or not re.fullmatch(r"bytes 0-0/\d+", response.headers.get("Content-Range", "")):
            raise ValueError("http_range_not_supported")
        response.read(1)
    return "http_range"


def ffmpeg_args(media, headers, second, path):
    header_text = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
    args = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-protocol_whitelist", "https,http,httpproxy,tls,tcp,crypto", "-rw_timeout", "15000000"]
    if header_text:
        args += ["-headers", header_text]
    # 必须在 -i 之前；输出端 seek 会从片头顺序读取媒体。
    args += ["-ss", str(second), "-i", media["url"], "-map", "0:v:0",
             "-frames:v", "1", "-an", "-sn", "-vf", "scale=min(1600\\,iw):-2",
             "-q:v", "2", "-update", "1", str(path)]
    return args


def extract_frames(url, root, manifest, scripts, info=None, times=None, plan=None):
    # 在发起媒体请求前校验选帧计划与累计预算。
    if times is not None and any(finite_seconds(t) != 0 for t in times):
        raise ValueError("use_transcript_frame_plan_instead_of_raw_times")
    selected = validate_plan(root, manifest, plan) if plan is not None else []
    previous = [a for a in manifest["artifacts"] if a["kind"] == "frame"]
    old = manifest["channels"]["frames"].get("sampling", {})
    previous_times = {a["anchor"]["seconds"] for a in previous}
    if len(previous_times - {0}) > MAX_EXTRA:
        raise ValueError("legacy_frames_exceed_budget_start_new_extraction")
    requested = frame_times(manifest.get("metadata", {}).get("duration_seconds"), [r["seconds"] for r in selected])
    sample = [t for t in requested if t not in previous_times]
    start = max([int(a["id"].replace("frame-", "", 1)) for a in previous] or [0])
    failures, saved = [], []
    attempted = set(old.get("attempted_extra_times_seconds", [])) | (previous_times - {0})
    attempted.update(t for t in sample if t > 0)
    if len(attempted) > MAX_EXTRA:
        raise ValueError("cumulative_extra_frame_budget_exceeded")
    choices = {r["seconds"]: r for r in old.get("selections", [])}
    choices.update({r["seconds"]: r for r in selected})
    sampling = {"strategy": POLICY, "requested_times_seconds": requested,
                "range_seconds": old.get("range_seconds"), "coverage": "sampled_only",
                "max_extra_frames": MAX_EXTRA, "attempted_extra_times_seconds": sorted(attempted),
                "selection_status": "decided" if plan is not None else old.get("selection_status", "pending"),
                "decision": plan["decision"] if plan is not None else old.get("decision"),
                "selections": list(choices.values()), "failures": failures}
    if plan is not None:
        sampling["transcript_sha256"] = plan["transcript_sha256"]
        if plan.get("mode") == "visual_sampling":
            sampling["selection_mode"] = "visual_sampling"
    try:
        duration = manifest.get("metadata", {}).get("duration_seconds")
        if sample:
            if not shutil.which("ffmpeg"):
                raise ValueError("ffmpeg_unavailable")
            info = info or resolve_media(url, scripts, root)
            duration = finite_seconds(info["duration"]) if info.get("duration") else duration
            sample = [t for t in frame_times(duration, requested) if t not in previous_times]
            sampling["range_seconds"] = [0, duration]
            media, headers, sampling["transport"] = seekable_media(info, manifest["platform"])
            dest = root / "frames"
            dest.mkdir(exist_ok=True)
            for i, second in enumerate(sample, start + 1):
                path = dest / f"{i:03d}-{second:.3f}s.jpg"
                code, _ = run_logged(ffmpeg_args(media, headers, second, path), dest / f"{i:03d}.log", timeout=45)
                if code or not path.is_file() or path.stat().st_size == 0:
                    path.unlink(missing_ok=True)
                    failures.append({"seconds": second, "reason": "frame_decode_timeout" if code == 124 else "frame_decode_failed",
                                     "exit_code": code, "log_path": f"frames/{i:03d}.log"})
                    continue
                artifact(manifest, root, f"frame-{i:03d}", "frame", path,
                         {"type": "time", "seconds": second}, source_url=manifest["canonical_url"])
                saved.append(second)
        # 累计失败点仍未取得图片时，不能因零新增调用而悄悄变为完成。
        missing = ({0} | attempted) - previous_times - set(saved)
        status = "complete" if not missing and duration else "partial" if (saved or previous) else "unavailable"
        reasons = (["frame_sampling_incomplete"] if missing else []) + ([] if duration else ["duration_unknown"])
        channel(manifest, "frames", status, *reasons, sampling=sampling)
    except (ValueError, OSError) as error:
        reason = str(error) if isinstance(error, ValueError) else "frame_stream_request_failed"
        channel(manifest, "frames", "partial" if previous else "unavailable", reason, sampling=sampling)
    visual_pending(manifest)
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("output_dir")
    parser.add_argument("--times", help="仅兼容首帧0；额外帧必须使用 --plan")
    parser.add_argument("--plan", help="字幕依据、选帧理由与0至24个额外时间点的JSON")
    parser.add_argument("--base-dir", help="已验证的同一来源提取目录；复制其证据到新目录后补帧，不重新转写")
    args = parser.parse_args()
    m = new_manifest(args.url, content_type="video")
    if args.base_dir:
        base = Path(args.base_dir).resolve()
        m = copy.deepcopy(validate(base))
        if m.get("evidence_scope") == "text_only":
            raise ValueError("frame_plan_conflicts_with_text_only")
        if args.url not in ("-", m["original_url"], m["canonical_url"]):
            raise ValueError("base_source_url_mismatch")
        if m["content_type"] not in ("video", "video_note") or not args.plan:
            raise ValueError("base_video_and_transcript_plan_required")
    plan = json.loads(Path(args.plan).read_text()) if args.plan else None
    if plan is not None and not args.base_dir:
        raise ValueError("frame_plan_requires_base_transcript")
    if plan is not None:
        validate_plan(base, m, plan)
    root = prepare_output(args.output_dir)
    if args.base_dir:
        for item in m["artifacts"]:
            dest = safe_path(root, item["path"])
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(safe_path(base, item["path"]), dest)
    # 补帧直接读取已验证清单中的原始访问 URL，避免宿主复制日志脱敏后的签名参数。
    source_url = m["original_url"] if args.base_dir else args.url
    info = browser_media(root, m) if args.base_dir else None
    extract_frames(source_url, root, m, Path(__file__).resolve().parent, info=info,
                   times=args.times.split(",") if args.times else None, plan=plan)
    if not args.base_dir:
        channel(m, "source", "complete")
    code = finish(m, root)
    print(f"manifest_path={root / 'extraction_manifest.json'}\nstatus={m['status']}")
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
