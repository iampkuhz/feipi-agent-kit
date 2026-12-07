#!/usr/bin/env python3
"""Reserve places in the batch's Git-tracked review window."""

import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


DEFAULT_LIMIT = 5
MARKER = re.compile(r"^```json pstack-review-window\n(.*?)\n```$", re.M | re.S)
DIGEST = re.compile(r"[a-f0-9]{64}")
STATES = {"reserved", "claimed", "blocked", "review_ready", "approved"}


def read_window(text):
    blocks = list(MARKER.finditer(text))
    if len(blocks) != 1:
        raise ValueError("需要唯一的 pstack-review-window 台账区块")
    block = blocks[0]
    window = json.loads(block[1])
    if not isinstance(window, dict) or not isinstance(window.get("batch"), str):
        raise ValueError("审阅窗口缺有效批次")
    if type(window.get("paused")) is not bool or not isinstance(window.get("files"), dict):
        raise ValueError("审阅窗口缺暂停状态或文件清单")
    limit = window.get("limit", DEFAULT_LIMIT)
    if type(limit) is not int or limit < 1:
        raise ValueError("审阅窗口上限须为正整数")
    for name, item in window["files"].items():
        if (not name or not isinstance(item, dict) or item.get("status") not in STATES
                or item["status"] in {"review_ready", "approved"}
                and not DIGEST.fullmatch(str(item.get("sha256", "")))):
            raise ValueError(f"无效的窗口项：{name}")
    return block, window


def report(window):
    groups = {name: [] for name in sorted(STATES - {"approved"})}
    for file, item in sorted(window["files"].items()):
        if item["status"] != "approved":
            groups[item["status"]].append(file)
    occupied = sum(map(len, groups.values()))
    limit = window.get("limit", DEFAULT_LIMIT)
    return {
        "batch": window["batch"],
        "paused": window["paused"],
        "limit": limit,
        "occupied": occupied,
        "available": 0 if window["paused"] else max(0, limit - occupied),
        **groups,
    }


def reserve(window, file):
    if window["paused"] or not report(window)["available"]:
        raise ValueError("批次已暂停或未审完窗口已满")
    path = Path(file)
    if path.is_absolute() or ".." in path.parts or path.as_posix() != file or file in ("", "."):
        raise ValueError("派工必须使用包内文件路径")
    if file in window["files"]:
        raise ValueError("已有派工记录，继续原预约及原配对")
    window["files"][file] = {"status": "reserved"}
    return True


def record_receipt(window, path):
    receipt = json.loads(path.read_text(encoding="utf-8"))
    task = receipt.get("task", {})
    file = task.get("file")
    status, digest = receipt.get("status"), receipt.get("sha256")
    item = window["files"].get(file)
    if task.get("batch") != window["batch"] or item is None:
        raise ValueError("回执不属于现行批次已预约文件")
    if status not in STATES - {"reserved"} or not DIGEST.fullmatch(str(digest)):
        raise ValueError("回执缺状态或摘要")
    if item == {"status": status, "sha256": digest}:
        return False
    if item["status"] == "approved":
        raise ValueError("文件已按同版批准，历史回执不得重新占位")
    if status == "approved":
        if item != {"status": "review_ready", "sha256": digest}:
            raise ValueError("批准须对应窗口中实际交审的同版候选")
        evidence = receipt.get("evidence")
        if not isinstance(evidence, str) or not evidence.strip():
            raise ValueError("批准回执缺实际用户确认定位")
        proof = (path.parent / evidence).resolve()
        if not proof.is_file() or not proof.stat().st_size:
            raise ValueError("批准回执的用户确认证据不可读")
    elif item["status"] == "review_ready" and status == "claimed":
        raise ValueError("旧领取回执不得覆盖已交审状态")
    window["files"][file] = {"status": status, "sha256": digest}
    return True


def save(register, text, block, window):
    updated = text[:block.start(1)] + json.dumps(window, ensure_ascii=False, indent=2, sort_keys=True) + text[block.end(1):]
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=register.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            os.fchmod(output.fileno(), register.stat().st_mode & 0o777)
            output.write(updated)
            output.close()
            temporary.replace(register)
        finally:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("register", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("status")
    actions.add_parser("reserve").add_argument("file")
    actions.add_parser("record").add_argument("receipt", type=Path)
    args = parser.parse_args()
    try:
        register = args.register.resolve(strict=True)
        checkout = next(
            (directory for directory in register.parents if (directory / ".git").exists()),
            register.parent,
        )
        locks = checkout / "tmp" / "pstack-review-window"
        locks.mkdir(parents=True, exist_ok=True)
        with (locks / (sha256(os.fsencode(register)).hexdigest() + ".lock")).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            text = register.read_text(encoding="utf-8")
            block, window = read_window(text)
            if args.action == "reserve":
                changed = reserve(window, args.file)
            elif args.action == "record":
                changed = record_receipt(window, args.receipt)
            else:
                changed = False
            if changed:
                save(register, text, block, window)
            print(json.dumps(report(window), ensure_ascii=False))
    except (OSError, ValueError) as error:
        parser.exit(1, f"[FAIL] {error}\n")


if __name__ == "__main__":
    main()
