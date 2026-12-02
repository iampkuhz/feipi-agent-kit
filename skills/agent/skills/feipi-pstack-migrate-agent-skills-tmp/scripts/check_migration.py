#!/usr/bin/env python3
"""核对迁移清单中的来源、显式依赖和候选安装包。"""

import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess

from check_review_handoff import check_call_marker, markdown_body
from kit_governance import load_governance_scripts

load_governance_scripts()

from check_delivery import indexed, nonempty, objects, require
from check_portability import fixed_machine_paths
from validate_host_metadata import configured_icon_paths, source_library, validate_icon_file


SKILL_ID = re.compile(r"feipi-[a-z0-9-]+")
PROJECT_ENTRIES = {"instructions", "workflow", "verification", "evidence"}
TYPES = {"bundled", "skill", "project", "host", "sibling"}
DISPOSITIONS = {"reuse", "port", "adapt", "blocked"}
DEVELOPMENT = {"maintenance", "tests", "evals", ".git", "node_modules", "__pycache__"}
HOST_PRIVATE_PATH = re.compile(
    r"(?<![\w.-])\.(?:cursor(?:-server)?|vscode(?:-server|-insiders)?|idea|"
    r"windsurf|codex|claude)(?![\w.-])"
    r"|(?<![\w.-])(?:Cursor|Windsurf|Visual Studio Code|IntelliJ IDEA)\.app\b"
    r"|(?:Application Support|AppData[\\/]+(?:Local|Roaming)|\.config)[\\/]+"
    r"(?:Cursor|Code(?: - Insiders)?|JetBrains|Windsurf)(?=[\\/]|\s|$)"
    r"|(?<![\w.-])Downloads[\\/]+plugins(?![\w.-])"
    r"|(?<![\w.-])[\w.-]+\.code-workspace\b",
    re.IGNORECASE,
)
MACHINE_URI_OR_SHARE = re.compile(r"\bfile://|(?<![\\:\w])\\{2,4}[\w.-]+\\", re.IGNORECASE)


def relative(value, label):
    require(nonempty(value), f"{label} 缺少路径")
    path = PurePosixPath(value)
    require(not path.is_absolute() and ".." not in path.parts and "\\" not in value
            and bool(path.parts), f"{label} 需要相对路径：{value}")
    return path


def file_under(root, value, label):
    path = root / relative(value, label)
    require(path.resolve().is_relative_to(root.resolve()) and path.is_file(),
            f"{label} 不存在或超出目录：{value}")
    return path


def check_cycles(graph):
    done = set()

    def visit(node, stack):
        require(node not in stack, "Skill 调用有循环：" + " → ".join((*stack, node)))
        if node not in done:
            for child in sorted(graph[node]):
                visit(child, (*stack, node))
            done.add(node)

    for node in graph:
        visit(node, ())


def frontmatter_fields(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    require(lines and lines[0] == "---" and "---" in lines[1:], f"入口缺少 Frontmatter：{path}")
    fields = {}
    key = None
    for line in lines[1:lines.index("---", 1)]:
        match = re.fullmatch(r"""(['"]?)([a-zA-Z0-9_.-]+)\1:[ \t]*(.*)""", line)
        if match:
            _, key, value = match.groups()
            require(key not in fields, f"Frontmatter 字段重复：{key} → {path}")
            fields[key] = [value]
        elif not line.strip() or line.startswith("#"):
            if key is not None and not line.startswith("#"):
                fields[key].append(line)
        else:
            # Indented comments and empty lines can be literal block content.
            require(key is not None and (line[0].isspace() or line == "-" or line.startswith("- ")),
                    f"无法核对 Frontmatter 字段：{path}")
            fields[key].append(line)
    return fields


def check_entry(path, name):
    fields = frontmatter_fields(path)
    value = fields.get("name", [])
    require(value and not any(row.strip() for row in value[1:]) and value[0].strip().strip('"').strip("'") == name,
            f"入口 Skill ID 不符：{name} → {path}")
    return fields


def check_frontmatter_retention(specification, upstream_root, fields, name):
    require(isinstance(specification, dict) and upstream_root is not None,
            f"校验 Frontmatter 沿用需要固定上游目录：{name}")
    original = file_under(upstream_root, specification.get("source"), "上游 Skill 入口")
    source_fields = frontmatter_fields(original)
    adapted = specification.get("adapted", [])
    require(isinstance(adapted, list) and all(isinstance(key, str) and key in source_fields for key in adapted),
            f"Frontmatter 改写字段必须来自上游：{name}")
    # Compare serialized value fragments so that a quoted boolean cannot replace
    # a boolean, and nested extension structures survive intact without a YAML dependency.
    for key, value in source_fields.items():
        if key not in adapted:
            require(fields.get(key) == value, f"未原样保留上游 Frontmatter 字段：{key} → {name}")


def check_runtime_path(line, location):
    local_text = re.sub(r"https?://[^\s\"'\x60]+", "", line)
    private_path = HOST_PRIVATE_PATH.search(local_text)
    require(private_path is None,
            f"运行路径依赖 IDE、Agent 宿主或个人上游目录：{location}"
            + (f"（{private_path[0]}）" if private_path else ""))
    require(not MACHINE_URI_OR_SHARE.search(local_text), f"运行路径包含本机 URI 或固定网络共享：{location}")
    fixed_path = next(fixed_machine_paths(line, serialized_windows=True), None)
    require(fixed_path is None, f"{location}：{fixed_path}")


def runtime_tree(directory, installed=False):
    root = directory.resolve()
    library = source_library(root) if not installed else None
    icons = None

    def raise_walk_error(error):
        raise error

    for current, directories, files in os.walk(directory, onerror=raise_walk_error):
        for name in sorted(directories + files):
            path = Path(current) / name
            if name in DEVELOPMENT or path.suffix == ".pyc":
                require(not installed, f"安装包包含开发资料或缓存：{path}")
                if name in directories:
                    directories.remove(name)
                continue
            if path.is_symlink() and library is not None and path.resolve().parent == library:
                if icons is None:
                    metadata = root / "agents/openai.yaml"
                    icons = configured_icon_paths(root, metadata.read_text(encoding="utf-8"))
                require(path.relative_to(directory) in icons, f"运行文件使用未登记的图库链接：{path}")
                validate_icon_file(root / path.relative_to(directory), library, "迁移候选图标")
            elif installed or path.is_symlink():
                require(path.resolve().is_relative_to(root) and path.exists(),
                        f"运行文件路径失效或超出 Skill 根目录：{path}")
            if path.is_symlink():
                require(not Path(os.readlink(path)).is_absolute(), f"运行文件使用绝对符号链接：{path}")
            check_runtime_path(name, path)
            # The installer writes this provenance file. It is not a runtime dependency.
            if not path.is_file() or (installed and path == directory / ".feipi-agent-kit-source"):
                continue
            with path.open(encoding="utf-8", errors="replace") as stream:
                if "\x00" in stream.read(4096):
                    continue  # Binary asset. Its filename and location have still been checked.
                stream.seek(0)
                for number, line in enumerate(stream, 1):
                    check_runtime_path(line, f"{path}:{number}")


def validate_registry(skills, source_root):
    # Repository-only lookup. An installed copy can validate a draft without repo tooling.
    from runpy import run_path

    validator = file_under(source_root, "scripts/harness/validate_registry.py", "注册表校验器")
    entries = run_path(str(validator))["parse_registry"](source_root)
    require(isinstance(entries, list), "现有 Skill 注册表无法解析")
    registered = indexed(entries, "name")
    for name, skill in skills.items():
        require(name in registered and registered[name].get("path") == skill["path"],
                f"迁移清单与注册表路径不一致：{name}")


def load_manifest(path):
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".md":
        blocks = re.findall(r"^\x60{3}json migration-manifest\n(.*?)^\x60{3}[ \t]*$",
                            text, flags=re.MULTILINE | re.DOTALL)
        require(len(blocks) == 1, "Markdown 清单需要一个带 migration-manifest 标记的 JSON 代码块")
        text = blocks[0]
    return json.loads(text)


def check_skill_references(dep, caller_root, installed_caller=None):
    identity, target = dep["id"], dep["target"]
    references = dep["references"]
    state = "reserved" if dep["disposition"] == "blocked" else "available"
    require(SKILL_ID.fullmatch(target), f"{identity} 的目标须为预留或实际 Feipi Skill ID：{target}")
    require(isinstance(references, list) and references and all(nonempty(item) for item in references),
            f"{identity} 缺少实际引用位置 references")
    require(len(references) == len(set(references)), f"{identity} 的引用位置重复")

    for directory in (caller_root, installed_caller):
        if directory is None:
            continue
        parsed = {}
        for location in references:
            filename, separator, number = location.rpartition("#L")
            require(separator and filename.endswith(".md") and number.isdecimal() and int(number) > 0,
                    f"{identity} 的引用位置应为调用方 Markdown 相对路径#L行号：{location}")
            if filename not in parsed:
                path = file_under(directory, filename, "Skill 引用文件")
                parsed[filename] = markdown_body(path.read_text(encoding="utf-8").splitlines())
            line = int(number)
            body = parsed[filename]
            require(line in body, f"应定位实际正文引用：{location}")
            try:
                check_call_marker({"id": target, "line": line, "state": state}, body, ())
            except ValueError as error:
                raise ValueError(f"{directory / filename}#L{line}：{error}") from error


def validate(data, source_root, installed_root=None, upstream_root=None, registered=False):
    require(isinstance(data, dict) and data.get("schema_version") == 1, "迁移清单版本应为 1")
    revision = data.get("upstream_revision")
    require(isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{40}", revision),
            "上游需要固定到完整 Git SHA")
    skills = indexed(objects(data, "skills"), "name")
    require(bool(skills), "清单缺少目标 Skill")
    if upstream_root is not None and (upstream_root / ".git").exists():
        head = subprocess.run(["git", "-C", str(upstream_root), "rev-parse", "HEAD"],
                              check=True, capture_output=True, text=True).stdout.strip()
        require(head == revision, "上游工作区与固定 Git SHA 不一致")
    if registered:
        validate_registry(skills, source_root)
    graph = {name: set() for name in skills}
    for name, entry in skills.items():
        require(SKILL_ID.fullmatch(name), f"Skill ID 无效：{name}")
        directory = relative(entry.get("path"), name)
        require(directory.parts[0] == "skills" and directory.name == name,
                f"源码目录与 Skill ID 不匹配：{directory}")
        fields = check_entry(file_under(source_root, str(directory / "SKILL.md"), name), name)
        if "frontmatter" in entry:
            check_frontmatter_retention(entry["frontmatter"], upstream_root, fields, name)
        runtime_tree(source_root / directory)
        if installed_root is not None:
            installed = check_entry(file_under(installed_root, f"{name}/SKILL.md", "安装入口"), name)
            require(fields == installed, f"安装包 Frontmatter 与共享源码不一致：{name}")
            runtime_tree(installed_root / name, installed=True)

    dependencies = indexed(objects(data, "dependencies"), "id")
    require(bool(dependencies), "迁移清单缺少依赖记录")
    for identity, dep in dependencies.items():
        caller, kind, action = (dep.get(key) for key in ("caller", "kind", "disposition"))
        require(caller in skills and kind in TYPES and action in DISPOSITIONS,
                f"{identity} 的调用者、类别或处理方式无效")
        for key in ("source", "behavior", "target", "missing", "verification"):
            require(nonempty(dep.get(key)), f"{identity} 缺少 {key}")
        upstream, separator, line = dep["source"].rpartition("#L")
        require(bool(separator) and line.isdecimal() and int(line) > 0,
                f"{identity} 的上游定位应为相对路径#L行号")
        relative(upstream, "上游来源")
        if upstream_root is not None:
            source = file_under(upstream_root, upstream, "上游来源")
            require(int(line) <= len(source.read_text(encoding="utf-8").splitlines()),
                    f"{identity} 的上游行号超出文件")
        target = dep["target"]
        check_runtime_path(target, f"{identity} 的目标入口")
        if kind == "skill" and "references" in dep:
            check_skill_references(
                dep, source_root / skills[caller]["path"],
                installed_root / caller if installed_root is not None else None,
            )
        if action == "blocked":
            continue
        if kind == "skill":
            require(target in skills, f"{identity} 引用未知 Skill：{target}")
            graph[caller].add(target)
        elif kind == "project":
            require(target in PROJECT_ENTRIES, f"{identity} 引用未知项目入口：{target}")
        elif kind == "bundled":
            resource = relative(target, identity)
            require(not DEVELOPMENT.intersection(resource.parts), f"{identity} 依赖开发资料")
            file_under(source_root, str(PurePosixPath(skills[caller]["path"]) / resource), identity)
            if installed_root is not None:
                file_under(installed_root, str(PurePosixPath(caller) / resource), identity)
    check_cycles(graph)
    return dependencies


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--installed-root", type=Path, help="隔离的平铺 Skill 安装目录")
    parser.add_argument("--upstream-root", type=Path, help="核对记录的原文路径和行号")
    parser.add_argument("--registered", action="store_true", help="正式入库时核对现有 Skill Registry")
    args = parser.parse_args()
    try:
        data = load_manifest(args.manifest)
        dependencies = validate(data, args.source_root, args.installed_root, args.upstream_root, args.registered)
    except (OSError, ValueError, TypeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"[FAIL] {error}\n")
    print(f"[PASS] 核对 {len(dependencies)} 条声明依赖")
    for identity, dep in dependencies.items():
        if dep["disposition"] == "blocked":
            print(f"[BLOCKED] {identity}：{dep['missing']}")
    print("此检查覆盖声明、路径和调用关系。宿主替代行为及实际验证另需运行证据。")


if __name__ == "__main__":
    main()
