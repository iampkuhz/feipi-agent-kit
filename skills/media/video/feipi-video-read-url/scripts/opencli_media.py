#!/usr/bin/env python3
"""通过 OpenCLI 搜索、确认站点身份与单条资源，明确请求时独立下载。"""

import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
from urllib.error import HTTPError

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS / "lib"))
from content_manifest import external_output, platform, public_env, ytdlp_binary
from opencli_bridge import Failure, classify, diagnosis, identity, note_scripts, read, visible_note
from video_identity import youtube_single_video_id
from xiaohongshu_url import NOTE_PATH, resolve, SourceError

SITES = ("xiaohongshu", "youtube", "bilibili", "douyin")


def site_for(url):
    parsed = urlsplit(url)
    if (parsed.scheme not in ("https", "http") or parsed.username is not None
            or parsed.port not in (None, 80, 443) or "\\" in url or any(c.isspace() for c in url)):
        raise Failure("invalid_url")
    if parsed.hostname in ("douyin.com", "www.douyin.com", "v.douyin.com", "www.iesdouyin.com"):
        return "douyin"
    site = platform(url)
    if site not in SITES:
        raise Failure("unsupported_site")
    return site


def search(site, query):
    if not query.strip() or query.lstrip().startswith("-"):
        raise Failure("invalid_query")
    rows = read(site, "search", query, "--limit", "10")
    if not isinstance(rows, list):
        raise Failure("opencli_invalid_response")
    candidates = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("url"), str):
            continue
        url = row["url"]
        try:
            if site_for(url) != site:
                continue
        except ValueError:
            continue
        candidates.setdefault(url, {"title": row.get("title") or row.get("desc"),
                                    "author": row.get("author") or row.get("channel"), "url": url})
    if not candidates:
        raise Failure("empty_result")
    return {"site": site, "candidates": list(candidates.values())}


def fields(rows):
    result = {}
    if not isinstance(rows, list):
        raise Failure("opencli_invalid_response")
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("field"), str) or row["field"] in result:
            raise Failure("opencli_invalid_response")
        result[row["field"]] = row.get("value")
    return result


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def bilibili_target(url):
    # 适配器解析短链时只返回 BV 号，须先从跳转目标保留分 P。
    address = urlsplit(url)
    if address.hostname in ("b23.tv", "www.b23.tv"):
        if not re.fullmatch(r"/[a-zA-Z0-9]+/?", address.path):
            raise Failure("invalid_short_link")
        try:
            with build_opener(NoRedirect()).open("https://b23.tv" + address.path, timeout=15):
                raise Failure("short_link_unresolved")
        except HTTPError as e:
            if e.code not in (301, 302, 303, 307, 308):
                raise Failure(classify("", str(e.code), 0)) from None
            target = e.headers.get("Location", "")
            if site_for(target) != "bilibili":
                raise Failure("short_link_unresolved")
            address = urlsplit(target)
        except OSError:
            raise Failure("network_request_failed") from None
    match = re.fullmatch(r"/video/(BV[a-zA-Z0-9]{10})/?", address.path)
    pages = parse_qs(address.query, keep_blank_values=True).get("p", ["1"])
    if (not match or address.hostname not in ("www.bilibili.com", "bilibili.com", "m.bilibili.com")
            or len(pages) != 1 or not re.fullmatch("[1-9][0-9]*", pages[0])):
        raise Failure("unsupported_bilibili_target")
    return match[1], pages[0]


def detail(site, url):
    if site == "youtube":
        key = youtube_single_video_id(url)
        if not key:
            raise Failure("single_video_required")
        url = "https://www.youtube.com/watch?v=" + key
        info = fields(read(site, "video", url))
        if info.get("playabilityStatus") == "LOGIN_REQUIRED":
            raise Failure(classify("AUTH_REQUIRED", info.get("playabilityReason"), 77))
        if info.get("videoId") != key:
            raise Failure("video_identity_mismatch")
        if info.get("playabilityStatus") != "OK" or info.get("membersOnly") == "true":
            raise Failure("resource_access_unconfirmed")
        if info.get("isLive") == "true":
            raise Failure("live_unsupported")
        title, duration = info.get("title"), str(info.get("duration", "")).removesuffix("s")
    elif site == "bilibili":
        key, page = bilibili_target(url)
        info = fields(read(site, "video", key, "--page", page))
        if info.get("bvid") != key or info.get("page") != page:
            raise Failure("video_identity_mismatch")
        if info.get("requires_payment") != "false" or info.get("pay_preview") == "true" or info.get("redirect_url"):
            raise Failure("resource_access_unconfirmed")
        title, duration = info.get("title"), info.get("duration_sec")
        url = f"https://www.bilibili.com/video/{key}?p={page}"
        key += "_p" + page
    elif site == "douyin":
        address = urlsplit(url)
        direct = re.fullmatch(r"/(?:share/)?video/([0-9]{16,20})/?", address.path)
        short = address.hostname == "v.douyin.com" and re.fullmatch(r"/[A-Za-z0-9_-]+/?", address.path)
        if address.scheme != "https" or not (direct or short):
            raise Failure("single_video_required")
        rows = read(site, "detail", url)
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise Failure("opencli_invalid_response")
        info = rows[0]
        key = info.get("aweme_id")
        if not isinstance(key, str) or not re.fullmatch("[0-9]{16,20}", key) or (direct and key != direct[1]):
            raise Failure("video_identity_mismatch")
        if info.get("images") or not info.get("play_url"):
            raise Failure("not_a_video")
        url = "https://www.douyin.com/video/" + key
        title, duration = info.get("desc"), info.get("duration_s")
    else:
        url = resolve(url)
        key = NOTE_PATH.fullmatch(urlsplit(url).path)[1]
        js = note_scripts() / "xiaohongshu_visible_note.js"
        if not js.is_file():
            raise Failure("missing_dependency_feipi_xiaohongshu_read_note")
        data = visible_note(url, js)
        note = data["note"]
        if note.get("type") != "video":
            raise Failure("not_a_video")
        title, duration = note.get("title"), (data.get("video") or {}).get("duration")
    return {"site": site, "id": key, "title": title, "duration": duration, "downloader": "unchecked"}, url


def verify_media(path, expected):
    try:
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                "stream=codec_type,duration:format=duration", "-of", "json", path],
                               capture_output=True, timeout=45, check=True)
        info = json.loads(probe.stdout)
        duration = float(info["format"]["duration"])
        tracks = {s["codec_type"]: float(s.get("duration", duration)) for s in info["streams"]
                  if s["codec_type"] in ("audio", "video")}
        if set(tracks) != {"audio", "video"} or any(
                not math.isfinite(n) or n <= 0 or abs(n - expected) > max(1, expected * 0.02)
                for n in (duration, *tracks.values())):
            raise Failure("media_incomplete")
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", path,
                        "-map", "0:v:0", "-map", "0:a:0", "-c", "copy", "-f", "null", "-"],
                       check=True, capture_output=True, timeout=600)
    except FileNotFoundError:
        raise Failure("ffmpeg_required") from None
    except (subprocess.SubprocessError, KeyError, TypeError, ValueError):
        raise Failure("media_incomplete") from None


def download(info, url, folder):
    root = external_output(folder)
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        work = Path(scratch)
        binary = ytdlp_binary(SCRIPTS, work / "selection.log")
        result = subprocess.run([binary, "--ignore-config", "--no-playlist", "--abort-on-unavailable-fragments",
                                 "--no-progress", "--retries", "1", "--format", "bv*+ba/b",
                                 "--merge-output-format", "mp4", "--print", "after_move:%(.{id,duration,filepath})j",
                                 "-o", "media.%(ext)s", url], cwd=work, capture_output=True,
                                timeout=3600, env=public_env())
        if result.returncode:
            reason = classify("", result.stderr.decode(errors="replace"), 0)
            if reason == "login_required":
                raise Failure("downloader_auth_required")
            raise Failure(reason if reason != "opencli_command_failed" else "downloader_failed")
        try:
            record = json.loads(result.stdout)
        except ValueError:
            raise Failure("downloader_metadata_invalid") from None
        valid_ids = {info["id"]}
        if info["site"] == "bilibili" and info["id"].endswith("_p1"):
            valid_ids.add(info["id"][:-3])
        if not isinstance(record, dict) or record.get("id") not in valid_ids:
            raise Failure("downloader_identity_mismatch")
        path = work / record["filepath"]
        if (path.parent.resolve() != work.resolve() or not path.is_file()
                or path.is_symlink() or not re.fullmatch(r"media\.(mp4|mkv|webm|mov)", path.name)):
            raise Failure("media_missing")
        expected = float(info["duration"] or record.get("duration") or 0)
        if not math.isfinite(expected) or expected <= 0:
            raise Failure("duration_unknown")
        verify_media(path, expected)
        target = root / (info["site"] + "-" + info["id"] + path.suffix)
        try:
            os.link(path, target)
        except FileExistsError:
            raise Failure("destination_exists") from None
        return dict(info, downloader="verified", path=str(target))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("check", "search", "detail", "download"):
        cmd = commands.add_parser(action)
        if action in ("search", "check"):
            cmd.add_argument("site", choices=SITES)
        else:
            cmd.add_argument("url")
        if action == "search":
            cmd.add_argument("query")
        if action == "download":
            cmd.add_argument("output_dir")
    args = parser.parse_args()
    site = getattr(args, "site", "unknown")
    try:
        if args.action == "check":
            result = identity(site)
        elif args.action == "search":
            result = search(site, args.query)
        else:
            site = site_for(args.url)
            result, url = detail(site, args.url)
            if args.action == "download":
                result = download(result, url, args.output_dir)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except subprocess.TimeoutExpired:
        reason = "network_request_failed"
    except (Failure, SourceError) as e:
        reason = str(e)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, AttributeError):
        reason = "media_operation_failed"
    print(json.dumps(diagnosis(site, reason, args.action == "check")), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
