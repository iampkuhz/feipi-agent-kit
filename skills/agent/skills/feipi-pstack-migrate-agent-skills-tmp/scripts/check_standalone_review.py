#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["markdown-it-py==4.0.0"]
# ///
"""检查单文件 Markdown 审阅稿是否依赖本地跳转或资源。"""

import argparse
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit


class LocalReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.targets = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name not in {"href", "src", "poster"}:
                continue
            target = value or ""
            url = urlsplit(target)
            if url.scheme not in {"http", "https"} or not url.netloc:
                self.targets.append(target)


def local_references(text):
    from markdown_it import MarkdownIt

    markdown = MarkdownIt("commonmark").enable(["table", "strikethrough"])
    # Detect file: and similar links even if a particular renderer suppresses them.
    markdown.validateLink = lambda _target: True
    parser = LocalReferences()
    parser.feed(markdown.render(text))
    return parser.targets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    problems = []
    try:
        for path in args.files:
            targets = local_references(path.read_text(encoding="utf-8"))
            problems.extend(f"{path}: {target!r}" for target in targets)
    except (OSError, ValueError) as error:
        parser.exit(1, f"[FAIL] 单文件审阅稿检查失败：{error}\n")
    if problems:
        parser.exit(1, "[FAIL] 单文件审阅稿仍有本地依赖：\n" + "\n".join(problems) + "\n")
    print(f"[PASS] {len(args.files)} 份 Markdown 无相对路径、文件链接或页内锚点依赖")


if __name__ == "__main__":
    main()
