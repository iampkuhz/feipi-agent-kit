#!/usr/bin/env python3
"""Commit exactly the Feiteto files bound by the verified approval manifest."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess


PACKAGE = Path("skills/engineering/feipi-engineering-feiteto-mode")


def git(*args, check=True):
    return subprocess.run(["git", *args], capture_output=True, check=check)


def blob_digest(revision):
    result = git("show", revision, check=False)
    return sha256(result.stdout).hexdigest() if result.returncode == 0 else None


def commit_approved(manifest):
    manifest = manifest.resolve(strict=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    files = data.get("files")
    if data.get("status") != "approved" or not isinstance(files, dict) or not files:
        raise ValueError("需要已核对的批准文件清单")
    package = PACKAGE.resolve(strict=True)
    validated = {}
    for name, record in files.items():
        relative = Path(name)
        target = PACKAGE / relative
        if (relative.is_absolute() or relative.as_posix() != name or ".." in relative.parts
                or target.resolve() != package / relative or not target.is_file()):
            raise ValueError(f"批准路径不在正式目录或不是普通文件：{name}")
        evidence = (manifest.parent / record["approval"]).resolve()
        if not evidence.is_file() or not evidence.stat().st_size:
            raise ValueError(f"找不到同版批准依据：{name}")
        path = target.as_posix()
        digest = record["sha256"]
        if sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError(f"工作树文件与获批摘要不符：{name}")
        staged = git("diff", "--cached", "--name-only", "--", path).stdout
        if staged and blob_digest(f":{path}") != digest:
            raise ValueError(f"暂存区已有不同版本：{name}")
        validated[path] = digest

    paths = [path for path, digest in validated.items() if blob_digest(f"HEAD:{path}") != digest]
    if paths:
        git("add", "--", *paths)
        if any(blob_digest(f":{path}") != validated[path] for path in paths):
            raise ValueError("暂存内容与获批文件不一致")
        git("commit", "--only", "-m", "Commit approved Feiteto migration files", "--", *paths)
        committed = git("diff-tree", "--no-commit-id", "--name-only", "-r", "-z", "HEAD").stdout
        if set(committed.decode().split("\0")) - {""} != set(paths):
            raise ValueError("提交内容超出本批批准路径")
    if any(blob_digest(f"HEAD:{path}") != digest for path, digest in validated.items()):
        raise ValueError("提交版本与获批摘要不符")
    return {"commit": git("rev-parse", "HEAD").stdout.decode().strip(), "committed": paths}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(commit_approved(args.manifest), ensure_ascii=False))
    except subprocess.CalledProcessError as error:
        parser.exit(1, f"[FAIL] Git 操作失败：{error.stderr.decode(errors='replace').strip()}\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"[FAIL] {error}\n")


if __name__ == "__main__":
    main()
