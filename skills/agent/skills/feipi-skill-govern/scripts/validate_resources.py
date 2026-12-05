#!/usr/bin/env python3
"""校验 Skill 的宿主元数据、源码维护资料和运行资源边界。"""

import argparse
import os
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from validate_host_metadata import validate_host_metadata


DEVELOPMENT = {"maintenance", "tests", "evals", "node_modules", ".git", "__pycache__"}
MAINTENANCE_REF = re.compile(r"(?<![A-Za-z0-9_-])maintenance[/\\][^\s`'\"<>)]*")
TARGET_PREFIX = re.compile(r"(?:<target_skill>|\$(?:TARGET_DIR|ROOT_DIR)|\$\{(?:TARGET_DIR|ROOT_DIR)\})[/\\]$")


# An explicit project-relative path is resolved by the project's own entry.
PROJECT_DOCS_PREFIX = re.compile(r'(?:<project_root>|\$project_root)/docs/$')


ENTRY_RESOURCE = re.compile(
    r"(?<![\w./-])(?:\./|\.\./[\w.-]+/)?(?:references|assets|scripts|templates)/"
    r"[\w./-]+\.(?:md|txt|ya?ml|json|puml|svg|png|sh|bash|py|[mc]?js)(?![\w./-])"
)
INLINE_CODE = re.compile(r"(?<!`)(`+)(?=[^`])(.*?)\1(?!`)")
FILE_LINK = re.compile(r"(?<!\\)\]\((?:<([^>\n]+)>|([^<>\s)]+))(?=[ \t)]|$)")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def markdown_file_links(text):
    # Only inspect literal inline links in prose. Shell commands in SKILL.md
    # are checked separately, including commands shown inside code fences.
    text = re.sub(r"<!--.*?-->", lambda comment: "\n" * comment[0].count("\n"), text, flags=re.S)
    fence = ""
    for line_number, line in enumerate(text.splitlines(), 1):
        match = FENCE.match(line)
        if match and not fence:
            fence = match[1]
            continue
        if fence:
            if match and match[1].startswith(fence) and not match[2].strip():
                fence = ""
            continue
        for match in FILE_LINK.finditer(INLINE_CODE.sub("", line)):
            link = urlsplit(match[1] or match[2])
            if not (link.scheme or link.netloc) and link.path and not link.path.startswith("/"):
                yield line_number, unquote(link.path)


def validate_document_paths(skill, path, text):
    if path == skill / "SKILL.md":
        for match in ENTRY_RESOURCE.finditer(text):
            if not (skill / match[0]).is_file():
                line = text.count("\n", 0, match.start()) + 1
                raise ValueError(f"{path}:{line} 引用了不存在的路径：{match[0]}")
    for line, link in markdown_file_links(text):
        # Links outside the package can refer to separately managed project docs.
        lexical = Path(os.path.normpath(path.parent / link))
        if lexical.is_relative_to(skill) and not lexical.exists():
            raise ValueError(f"{path}:{line} 引用了不存在的包内文件：{link}")


def validate_resources(skill, require_maintenance=False):
    skill = skill.resolve()
    maintenance = skill / "maintenance"
    if require_maintenance or maintenance.exists():
        readme = maintenance / "README.md"
        if not readme.is_file() or not readme.read_text(encoding="utf-8").strip():
            raise ValueError(f"缺少非空源码维护资料：{readme}")

        terminology = maintenance / "terminology.md"
        if terminology.exists() or terminology.is_symlink():
            if not terminology.is_file() or not terminology.read_text(encoding="utf-8").strip():
                raise ValueError(f"术语表须为非空文件：{terminology}")

    for directory, dirs, files in os.walk(skill):
        for name in dirs + files:
            path = Path(directory) / name
            if name not in DEVELOPMENT and path.is_symlink() and "maintenance" in path.resolve().parts:
                raise ValueError(f"运行内容引用源码维护目录：{path} (资源链接)")
        dirs[:] = [name for name in dirs if name not in DEVELOPMENT]
        for name in files:
            path = Path(directory) / name
            if path.name == "package-lock.json":
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for match in MAINTENANCE_REF.finditer(text):
                prefix = text[:match.start()]
                if PROJECT_DOCS_PREFIX.search(prefix) and ".." not in match.group().split("/"):
                    continue
                if skill.name == "feipi-skill-govern":
                    # 治理规则可说明目录本身、读取目标源码；不得依赖自身被排除的文件。
                    if match.group().rstrip("/\\") == "maintenance":
                        continue
                    if TARGET_PREFIX.search(prefix):
                        continue
                    if path.relative_to(skill).parts[0] == "templates" \
                            and prefix.endswith("$SKILL_DIR/"):
                        continue
                line = text.count("\n", 0, match.start()) + 1
                raise ValueError(f"运行内容引用源码维护目录：{path}:{line} ({match.group()})")
            if path.suffix == ".md" and path.relative_to(skill).parts[0] != "templates":
                validate_document_paths(skill, path, text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill", type=Path)
    parser.add_argument("--require-maintenance", action="store_true")
    args = parser.parse_args()
    try:
        validate_host_metadata(args.skill)
        validate_resources(args.skill, args.require_maintenance)
    except (OSError, ValueError) as error:
        parser.exit(1, f"[FAIL] {error}\n")
    print("[PASS] 宿主元数据、图标和包内资源校验通过")


if __name__ == "__main__":
    main()
