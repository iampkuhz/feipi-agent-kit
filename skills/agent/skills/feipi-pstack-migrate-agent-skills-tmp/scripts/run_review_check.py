#!/usr/bin/env python3
"""保存核验命令的完整日志，只返回短回执。"""

import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def digest(path):
    with path.open("rb") as stream:
        checksum = sha256()
        for block in iter(lambda: stream.read(65536), b""):
            checksum.update(block)
    return checksum.hexdigest()


def binding(args, command):
    executable = shutil.which(command[0])
    if executable is None:
        raise FileNotFoundError(f"找不到核验命令：{command[0]}")
    return str_fingerprint({
        "scenario": args.deterministic,
        "candidate": args.candidate_sha256,
        "command": command,
        "executable": digest(Path(executable)),
        "runner": digest(Path(__file__)),
        "cwd": str(Path.cwd()),
        "environment": str_fingerprint(dict(os.environ)),
        "inputs": {str(path.resolve(strict=True)): digest(path) for path in args.input},
    })


def str_fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def run_check(args, command, input_sha256=None):
    run_dir = Path(tempfile.mkdtemp(prefix="check-", dir=args.evidence_dir))
    log = run_dir / "command.log"
    with log.open("wb") as stream:
        try:
            result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, check=False)
            code = result.returncode if result.returncode >= 0 else 128 - result.returncode
        except OSError as error:
            stream.write(f"{error}\n".encode("utf-8", errors="replace"))
            code = 127 if isinstance(error, FileNotFoundError) else 126
        if input_sha256 is not None:
            try:
                unchanged = binding(args, command) == input_sha256
            except OSError:
                unchanged = False
            if not unchanged:
                stream.write("核验期间输入发生变化，本次结果须复验。\n".encode())
                code = code or 1
    receipt = {
        "status": "passed" if code == 0 else "failed",
        "candidate_sha256": args.candidate_sha256,
        "scope": args.scope,
        "evidence": str(log),
        "exit_code": code,
    }
    if input_sha256 is not None:
        receipt.update(scenario_id=args.deterministic, input_sha256=input_sha256,
                       log_sha256=digest(log), reused=False)
    (run_dir / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False) + "\n", encoding="utf-8")
    return receipt


def previous_pass(args, index, input_sha256):
    try:
        directory = index.read_text(encoding="utf-8")
        if not re.fullmatch(r"check-[a-z0-9_]+", directory):
            return None
        run_dir = args.evidence_dir / directory
        receipt = json.loads((run_dir / "receipt.json").read_text(encoding="utf-8"))
        log = run_dir / "command.log"
        if (receipt.get("status") == "passed" and receipt.get("exit_code") == 0
                and receipt.get("candidate_sha256") == args.candidate_sha256
                and receipt.get("scenario_id") == args.deterministic
                and receipt.get("input_sha256") == input_sha256
                and receipt.get("evidence") == str(log) and receipt.get("log_sha256") == digest(log)):
            return receipt
    except (OSError, ValueError, AttributeError):
        return None


def run_deterministic(args, command):
    input_sha256 = binding(args, command)
    index_dir = args.evidence_dir / ".check-index"
    index_dir.mkdir(exist_ok=True)
    index = index_dir / input_sha256
    with index.with_suffix(".lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if binding(args, command) != input_sha256:
            raise OSError("等待同输入检查期间绑定发生变化，请按当前输入重试")
        receipt = previous_pass(args, index, input_sha256)
        if receipt is not None:
            return {**receipt, "scope": args.scope, "reused": True}
        receipt = run_check(args, command, input_sha256)
        if receipt["exit_code"] == 0:
            index.write_text(Path(receipt["evidence"]).parent.name, encoding="utf-8")
        return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deterministic", metavar="SCENARIO_ID", help="复用已通过的同输入只读确定性检查")
    parser.add_argument("--input", action="append", type=Path, default=[], help="冻结的输入文件，可重复")
    parser.add_argument("evidence_dir", type=Path)
    parser.add_argument("candidate_sha256")
    parser.add_argument("scope", help="本次核验的场景或门禁")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{64}", args.candidate_sha256):
        parser.error("需要本版候选的 SHA-256")
    if not args.scope.strip() or len(args.scope) > 160 or len(args.scope.splitlines()) != 1:
        parser.error("使用一行不超过 160 字符的场景或门禁名称")
    if args.deterministic is not None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,79}", args.deterministic) or not args.input:
            parser.error("确定性复用须提供场景 ID 和冻结输入文件")
    elif args.input:
        parser.error("--input 须与 --deterministic 一起使用")
    command = args.command
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        parser.error("缺少核验命令")

    try:
        args.evidence_dir = args.evidence_dir.resolve(strict=True)
        receipt = run_deterministic(args, command) if args.deterministic is not None else run_check(args, command)
    except OSError as error:
        parser.exit(1, f"[FAIL] 无法留存核验证据：{error}\n")
    print(json.dumps(receipt, ensure_ascii=False))
    return receipt["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
