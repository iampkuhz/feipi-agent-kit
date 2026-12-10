#!/usr/bin/env python3
"""检查 YouTube Cookie 文件结构，只返回本地配置状态。"""

import math
import os
from pathlib import Path
import re
import sys


def cookie_file_text(reference):
    if not reference:
        raise ValueError("youtube_cookie_file_not_configured")
    source = Path(reference).expanduser()
    if not source.is_file():
        raise ValueError("youtube_cookie_file_unavailable")
    try:
        data = source.read_text(encoding="utf-8")
    except OSError:
        raise ValueError("youtube_cookie_file_unavailable") from None
    except UnicodeError:
        raise ValueError("youtube_cookie_file_invalid_format") from None

    header, _, records = data.partition("\n")
    if header not in ("# Netscape HTTP Cookie File", "# HTTP Cookie File"):
        raise ValueError("youtube_cookie_file_invalid_format")
    for row in records.split("\n"):
        if not row.strip() or (row.startswith("#") and not row.startswith("#HttpOnly_")):
            continue
        fields = row.split("\t")
        if len(fields) != 7 or fields[1] not in ("TRUE", "FALSE") or fields[3] not in ("TRUE", "FALSE"):
            raise ValueError("youtube_cookie_file_invalid_format")
        domain = fields[0].removeprefix("#HttpOnly_")
        if not domain or domain.startswith(".") != (fields[1] == "TRUE"):
            raise ValueError("youtube_cookie_file_invalid_format")
        expires = fields[4]
        if expires and (not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", expires) or not math.isfinite(float(expires))):
            raise ValueError("youtube_cookie_file_invalid_format")
    return data


if __name__ == "__main__":
    try:
        cookie_file_text(os.environ.get("AGENT_YOUTUBE_COOKIE_FILE"))
    except ValueError as error:
        sys.exit(str(error))
    print("youtube_cookie_file_ready=1")
