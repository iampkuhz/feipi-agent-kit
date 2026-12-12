#!/usr/bin/env python3
"""Read a project's Skill release entry and check it against an installed release."""
import argparse
from datetime import date
import json
from pathlib import Path
import re


def release_for(skill, changelog):
    metadata = (skill / "agents/openai.yaml").read_text(encoding="utf-8")
    versions = re.findall(r"^version:[ \t]*([0-9]+)[ \t]*$", metadata, re.M)
    if len(versions) != 1 or int(versions[0]) < 1:
        raise ValueError("agents/openai.yaml 需有一个正整数 version")
    version = int(versions[0])
    entry = re.compile(rf"^- {re.escape(skill.name)} v([0-9]+)[：:][ \t]*(\S.*)$")
    heading = re.compile(r"^## (\d{4}-\d{2}-\d{2})$")
    entries = {}
    day = None
    for line in changelog.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            found = heading.fullmatch(line)
            day = date.fromisoformat(found[1]).isoformat() if found else None
        found = entry.fullmatch(line)
        if found:
            if day is None:
                raise ValueError("CHANGELOG.md 版本记录需在 YYYY-MM-DD 标题下")
            entries.setdefault(day, []).append(
                {"version": int(found[1]), "date": day, "note": found[2].strip()})
    latest = entries[max(entries)] if entries else []
    if len(latest) != 1 or latest[0]["version"] != version:
        raise ValueError(f"CHANGELOG.md 最新日期必须有且仅有一条 {skill.name} v{version} 记录")
    return latest[0]


def require_new_release(current, installed):
    previous = json.loads(installed.read_text(encoding="utf-8")).get("release")
    if previous is None:
        return  # Earlier installations had no release receipt.
    if current.get("runtimeSha256") and current["runtimeSha256"] == previous.get("runtimeSha256"):
        return  # Restore the approved bytes if the installed copy drifted.
    if current["version"] > previous["version"] and current["date"] >= previous["date"]:
        return
    if (current["version"] == previous["version"] and current["date"] == previous["date"]
            and current["note"] != previous["note"]):
        return
    raise ValueError("运行内容已变化。请升级版本并更新 CHANGELOG.md，同日同版本须更新对应记录")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill", type=Path)
    parser.add_argument("changelog", type=Path)
    parser.add_argument("--runtime-sha256", help="安装包字节指纹")
    parser.add_argument("--installed-origin", type=Path,
                        help="仅在替换已安装的运行内容时传入")
    args = parser.parse_args()
    try:
        release = release_for(args.skill, args.changelog)
        if args.runtime_sha256:
            if not re.fullmatch(r"[0-9a-f]{64}", args.runtime_sha256):
                raise ValueError("安装包 SHA-256 格式无效")
            release["runtimeSha256"] = args.runtime_sha256
        if args.installed_origin and args.installed_origin.is_file():
            require_new_release(release, args.installed_origin)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"[FAIL] {args.skill.name}：{error}\n")
    print(json.dumps(release, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
