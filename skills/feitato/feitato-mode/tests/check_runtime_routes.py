"""核对 Feiteto Mode 入口、执行路线和独立原则引用。"""

import os
from pathlib import Path
import re
import sys


SKILL_ROOT = Path(__file__).resolve().parents[1]
ROUTES = (
    ("playbooks/babysit.md", ("references/pr-state.md", "scripts/watch-pr/watch-pr")),
    ("playbooks/worktree-cleanup.md", ("scripts/worktree-audit.sh",)),
)
WATCHER_FILES = (
    "scripts/watch-pr/cli.ts",
    "scripts/watch-pr/github.ts",
    "scripts/watch-pr/policy.ts",
    "scripts/watch-pr/render.ts",
    "scripts/watch-pr/types.ts",
)
PRINCIPLE_ID = re.compile(r"`\$(principle-[a-z0-9-]+)`")
TYPESCRIPT_PATH = re.compile(r"`(references/typescript-[a-z]+\.md)`")


def read_document(relative_path):
    path = SKILL_ROOT / relative_path
    if not path.is_file():
        raise ValueError(f"缺少实际路线文档：{relative_path}")
    return path.read_text(encoding="utf-8")


def check_routes(governance_scripts):
    sys.path.insert(0, str(governance_scripts))
    from validate_resources import markdown_file_links

    links = {target for _, target in markdown_file_links(read_document("SKILL.md"))}
    for route, targets in ROUTES:
        if route not in links:
            raise ValueError(f"SKILL.md 缺少实际选路链接：{route}")
        caller = route
        for target in targets:
            if f"`{target}`" not in read_document(caller):
                raise ValueError(f"{caller} 缺少运行引用：{target}")
            if target.endswith(".md"):
                caller = target
                continue
            executable = SKILL_ROOT / target
            if not executable.is_file() or not os.access(executable, os.X_OK):
                raise ValueError(f"{caller} 的运行目标不存在或不可执行：{target}")
        print(f"[PASS] {' -> '.join(('SKILL.md', route, *targets))}")

    for relative_path in WATCHER_FILES:
        if not (SKILL_ROOT / relative_path).is_file():
            raise ValueError(f"缺少 watcher 运行文件：{relative_path}")
    print("[PASS] watcher 的同包运行依赖完整")


def check_principle_references():
    suite = SKILL_ROOT.parent
    principles = {path.parent.name for path in suite.glob("principle-*/SKILL.md")}
    mode = read_document("SKILL.md")
    if len(principles) != 24 or set(PRINCIPLE_ID.findall(mode)) != principles:
        raise ValueError("原则索引须覆盖全部 24 个独立入口")
    if (SKILL_ROOT / "references/principles").exists():
        raise ValueError("独立原则正文不能重复放回 Mode 包内")
    registry = (suite.parent / "registry.yaml").read_text(encoding="utf-8")
    for name in principles:
        if f"  - skills/feitato/{name}\n" not in registry:
            raise ValueError(f"套件未登记原则：{name}")

    documents = [*suite.glob("*/SKILL.md"), *SKILL_ROOT.glob("playbooks/*.md"),
                 *SKILL_ROOT.glob("references/**/*.md")]
    for document in documents:
        text = document.read_text(encoding="utf-8")
        if "references/principles/" in text or "`$feitato-apply-typescript-practices`" in text:
            raise ValueError(f"运行入口仍引用已退役的路径或命令：{document}")
        if set(PRINCIPLE_ID.findall(text)) - principles:
            raise ValueError(f"原则缺少独立入口：{document}")
        for relative_path in TYPESCRIPT_PATH.findall(text):
            read_document(relative_path)
    print(f"[PASS] {len(principles)} 条原则、TypeScript 实践及调用路径完整")


if __name__ == "__main__":
    try:
        check_routes(Path(sys.argv[1]))
        check_principle_references()
    except (ImportError, OSError, ValueError) as error:
        sys.exit(f"[FAIL] {error}")
