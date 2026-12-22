#!/usr/bin/env python3
"""Validate source-only skill development layout and filtered installation."""

from __future__ import annotations

import errno
import json
import os
import re
import select
import shutil
import subprocess
import tempfile
from pathlib import Path
from runpy import run_path


REPO_ROOT = Path(__file__).resolve().parents[2]
parse_registry = run_path(str(REPO_ROOT / "scripts/harness/validate_registry.py"))["parse_registry"]
packaging = run_path(str(REPO_ROOT / "scripts/package_skill.py"))
shared_icons = packaging["shared_icons"]
INSTALLER = REPO_ROOT / "scripts/install_skills.sh"
CREATOR_NAME = "feipi-skill-govern"
SKILL_VALIDATOR = REPO_ROOT / "skills/agent/skills/feipi-skill-govern/scripts/validate.sh"
DEVELOPMENT_REF = re.compile(r"(^|[\s'\"`(])(tests|evals)/|scripts/test\.sh", re.MULTILINE)


def fail(message: str) -> None:
    raise AssertionError(message)


def run_in_terminal(command: list[str], cwd: Path, env: dict[str, str]) -> str:
    reader, terminal = os.openpty()
    try:
        with subprocess.Popen(command, cwd=cwd, env=env, stdout=terminal, stderr=terminal) as installer:
            os.close(terminal)
            terminal = None
            try:
                output = bytearray()
                while select.select([reader], [], [], 20)[0]:
                    try:
                        chunk = os.read(reader, 8192)
                    except OSError as error:
                        if error.errno != errno.EIO:
                            raise
                        chunk = b""
                    if not chunk:
                        text = output.decode("utf-8").replace("\r\n", "\n")
                        if installer.wait(timeout=5) != 0:
                            fail(f"终端安装失败：{text[-1200:]}")
                        return text
                    output.extend(chunk)
                fail("等待终端安装输出超时")
            finally:
                if installer.poll() is None:
                    installer.kill()
    finally:
        os.close(reader)
        if terminal is not None:
            os.close(terminal)


def registry_paths() -> list[Path]:
    return [REPO_ROOT / entry["path"] for entry in parse_registry(REPO_ROOT)]


def validate_eval_cases(skill: Path) -> None:
    cases_path = skill / "evals/cases.json"
    if not cases_path.is_file():
        fail(f"缺少行为评估用例：{cases_path.relative_to(REPO_ROOT)}")
    data = json.loads(cases_path.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or data.get("skill") != skill.name:
        fail(f"行为评估元数据不匹配：{cases_path.relative_to(REPO_ROOT)}")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        fail(f"行为评估用例不能为空：{cases_path.relative_to(REPO_ROOT)}")
    seen: set[str] = set()
    for case in cases:
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id or case_id in seen:
            fail(f"行为评估 id 缺失或重复：{cases_path.relative_to(REPO_ROOT)}")
        seen.add(case_id)
        for field in ("prompt", "expected", "forbidden"):
            value = case.get(field)
            if field == "prompt" and (not isinstance(value, str) or not value.strip()):
                fail(f"{case_id} 缺少 prompt")
            if field != "prompt" and (not isinstance(value, list) or not value):
                fail(f"{case_id} 缺少 {field}")


def validate_source_layout(skills: list[Path]) -> None:
    for skill in skills:
        validation = subprocess.run(
            ["bash", str(SKILL_VALIDATOR), str(skill)],
            cwd=REPO_ROOT,
            text=True,
            errors="replace",
            capture_output=True,
        )
        if validation.returncode:
            fail(f"skill 结构/脚本/路径校验失败：{skill.relative_to(REPO_ROOT)}\n{validation.stdout}{validation.stderr}")
        test_entry = skill / "tests/run.sh"
        if not test_entry.is_file() or not os.access(test_entry, os.X_OK):
            fail(f"缺少可执行测试入口：{test_entry.relative_to(REPO_ROOT)}")
        validate_eval_cases(skill)

        for directory in skill.rglob("*"):
            if "node_modules" in directory.parts or "__pycache__" in directory.parts:
                continue
            if directory.is_dir() and directory.name in {"tests", "evals"} and directory.parent != skill:
                fail(f"开发目录必须位于 skill 根：{directory.relative_to(REPO_ROOT)}")

        if skill.name != CREATOR_NAME:
            for runtime_file in skill.rglob("*"):
                if not runtime_file.is_file():
                    continue
                relative_parts = runtime_file.relative_to(skill).parts
                if any(part in {"maintenance", "tests", "evals", "node_modules", ".git"} for part in relative_parts) \
                        or "__pycache__" in relative_parts:
                    continue
                # npm 锁文件记录第三方包的 workspace 元数据，不是 skill 的运行指令。
                if runtime_file.name == "package-lock.json":
                    continue
                text = runtime_file.read_text(encoding="utf-8", errors="replace")
                if DEVELOPMENT_REF.search(text):
                    fail(f"普通 skill 的运行内容引用开发目录：{runtime_file.relative_to(REPO_ROOT)}")


def assert_installed_tree(root: Path, skills: list[Path], link_mode: bool) -> None:
    for source in skills:
        installed = root / source.name
        if not (installed / "SKILL.md").is_file():
            fail(f"安装后缺少 SKILL.md：{installed}")
        for relative in ("SKILL.md", "agents/openai.yaml"):
            original = source / relative
            packaged = installed / relative
            if original.is_file() and (not packaged.is_file() or packaged.read_bytes() != original.read_bytes()):
                fail(f"安装包未保留 Skill 元数据：{packaged}")
        if source.parent == REPO_ROOT / "skills/feitato":
            for name in (*packaging["FEITATO_SKILL_NOTICES"], packaging["MARKER"]):
                packaged = installed / name
                if os.path.lexists(packaged):
                    fail(f"Feitato 套件元数据泄漏到 Skill 目录：{packaged}")
        for original, master in shared_icons(source).items():
            packaged = installed / original.relative_to(source)
            if (not packaged.is_file() or packaged.is_symlink()
                    or not packaged.resolve().is_relative_to(installed.resolve())
                    or packaged.read_bytes() != master.read_bytes()):
                fail(f"安装包的图标须为与仓库母版一致的实文件：{packaged}")
        for directory, dirs, files in os.walk(installed, followlinks=True):
            leaked = {"maintenance", "tests", "evals", "node_modules"}.intersection(dirs + files)
            if leaked:
                fail(f"安装内容泄漏开发资料 {sorted(leaked)}：{directory}")
        if link_mode and (installed / "SKILL.md").is_symlink():
            fail(f"链接模式的入口文件必须实拷：{installed / 'SKILL.md'}")
        if not link_mode and (installed / "SKILL.md").is_symlink():
            fail(f"拷贝模式产生了意外软链接：{installed / 'SKILL.md'}")
        if link_mode:
            runtime_dirs = [
                entry for entry in source.iterdir()
                if entry.is_dir() and entry.name not in {"maintenance", "tests", "evals", "node_modules"}
                and not any(p.is_symlink() or p.name in {"maintenance", "tests", "evals", "node_modules"}
                            for p in entry.rglob("*"))
            ]
            if runtime_dirs and not any((installed / entry.name).is_symlink() for entry in runtime_dirs):
                fail(f"链接模式未保留运行目录源码联动：{installed}")


def run_installer(args: list[str], env: dict[str, str]) -> None:
    result = subprocess.run(
        ["bash", str(INSTALLER), *args],
        cwd=REPO_ROOT,
        env=env,
        text=True,
        errors="replace",
        capture_output=True,
    )
    if result.returncode:
        fail(f"安装器验证失败：{' '.join(args)}\n{result.stdout[-1200:]}\n{result.stderr[-1200:]}")


def entry_snapshot(path: Path):
    """不跟随链接，检查保留入口的全部内容。"""
    if path.is_symlink():
        return ("link", os.readlink(path))
    if path.is_dir():
        return ("directory", {child.name: entry_snapshot(child) for child in path.iterdir()})
    return ("file", path.read_bytes())


def entry_identity(path: Path):
    info = path.lstat()
    children = {child.name: entry_identity(child) for child in path.iterdir()} \
        if path.is_dir() and not path.is_symlink() else None
    return info.st_ino, info.st_mtime_ns, children


def validate_retired_entries(root: Path, link_root: Path, project: Path, env: dict[str, str]) -> None:
    """在最小仓库副本执行真实 Skill 安装器，不修改源码或用户安装目录。"""
    repo = root / "source repo"
    scripts = repo / "scripts"
    (scripts / "harness").mkdir(parents=True)
    shutil.copy2(INSTALLER, scripts / INSTALLER.name)
    shutil.copy2(REPO_ROOT / "scripts/package_skill.py", scripts / "package_skill.py")
    shutil.copy2(REPO_ROOT / "scripts/harness/validate_registry.py", scripts / "harness")
    subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin",
                    "git@github.com:iampkuhz/feipi-agent-kit.git"], check=True)
    source_root = repo / "skills"
    marker = ".feipi-agent-kit-source"
    shared = repo / "fixture-shared"
    shared.mkdir()
    (shared / "resource.txt").write_text("shared fixture", encoding="utf-8")
    openclaw_home = root / "openclaw-home"
    env = dict(env, OPENCLAW_HOME=str(openclaw_home))

    def create_skill(name: str, resources: bool = True) -> Path:
        skill = source_root / "integration" / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(f"---\nname: {name}\ndescription: fixture\n---\nfixture\n", encoding="utf-8")
        if resources:
            (skill / "scripts").mkdir()
            (skill / "scripts/run.sh").write_text(
                "runtime\n# $REPO_ROOT/fixture-shared/resource.txt\n", encoding="utf-8"
            )
        for excluded in ("maintenance", "tests", "evals", "node_modules"):
            (skill / excluded).mkdir()
        return skill

    def write_registry(skills: list[Path]) -> None:
        records = ["skills:", *(f"  - {skill.relative_to(repo)}" for skill in skills)]
        (source_root / "registry.yaml").write_text("\n".join(records) + "\n", encoding="utf-8")

    installer = ["bash", "scripts/install_skills.sh"]
    commands = (
        ([*installer, "--agent", "codex"], link_root, True),
        ([*installer, "--dir", str(project)], project / ".agents/skills", False),
        ([*installer, "--agent", "openclaw"], openclaw_home / "skills", False),
    )

    def install(expect_success: bool = True) -> dict[Path, str]:
        outputs = {}
        for command, destination, _ in commands:
            result = subprocess.run(command,
                                    cwd=repo, env=env, text=True, capture_output=True, timeout=60)
            if (result.returncode == 0) != expect_success:
                fail(f"同步清理验证失败：{command}\n{result.stdout[-1200:]}\n{result.stderr[-1200:]}")
            if "\x1b[" in result.stdout or "\x1b[" in result.stderr:
                fail(f"重定向的安装日志含有终端配色：{command}")
            if expect_success:
                for message in ("目标：", "小计：新增", "总计：新增"):
                    if message not in result.stdout:
                        fail(f"安装日志未输出到终端：{command}，缺少 {message}")
                if re.search(r"^\d+ \d+$", result.stdout, re.MULTILINE):
                    fail(f"内部安装计数泄漏到终端：{command}")
            elif "[删除]" in result.stdout:
                fail(f"注册表无效时开始了清理：{command}")
            outputs[destination] = result.stdout
        return outputs

    def assert_counts(outputs: dict[Path, str], changes: dict[Path, int], total: int, added: int = 0,
                      deleted: dict[Path, int] | None = None, preserved: int = 0) -> None:
        for destination, output in outputs.items():
            count = changes.get(destination, 0)
            deletion_count = deleted.get(destination, 0) if deleted else 0
            counts = (f"新增 {added} · 更新 {count - added} · 删除 {deletion_count} · 保留 {preserved}"
                      f" · 跳过 {total - count} · 警告 0")
            if f"总计：{counts}" not in output or f"小计：{counts}" not in output:
                fail(f"安装计数不正确：{destination}\n{output[-1000:]}")

    current = create_skill("feipi-current")
    retired = create_skill("feipi-retired")
    version_path = Path("agents/openai.yaml")
    (retired / version_path).parent.mkdir()
    (retired / version_path).write_text("version: 1\n", encoding="utf-8")
    marker_only = create_skill("feipi-marker-only", resources=False)
    development_shared = repo / "development-only"
    development_shared.mkdir()
    (development_shared / "resource.txt").write_text("source only", encoding="utf-8")
    for excluded in ("maintenance", "tests", "evals", "node_modules"):
        (current / excluded / "dependency.sh").write_text(
            "# $REPO_ROOT/development-only/resource.txt\n", encoding="utf-8"
        )
    write_registry([current, retired, marker_only])
    outputs = install()
    assert_counts(outputs, {dest: 4 for _, dest, _ in commands}, total=4, added=4)
    for _, destination, _ in commands:
        if os.path.lexists(destination.parent / development_shared.name):
            fail(f"开发脚本依赖泄漏到共享安装：{destination}")
    installed_paths = [dest / source.name for _, dest, _ in commands for source in (current, retired, marker_only)]
    installed_paths.extend(dest.parent / shared.name for _, dest, _ in commands)
    before_repeat = {path: entry_identity(path) for path in installed_paths}
    (current / "tests/local-test.txt").write_text("development only", encoding="utf-8")
    assert_counts(install(), {}, total=4)
    for path, identity in before_repeat.items():
        if entry_identity(path) != identity:
            fail(f"内容未变时仍然替换或改写安装内容：{path}")

    # 内容变化即使大小和时间戳不变也必须更新。
    skill_file = current / "SKILL.md"
    original_stat = skill_file.stat()
    skill_file.write_bytes(skill_file.read_bytes().replace(b"fixture", b"changed"))
    os.utime(skill_file, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
    assert_counts(install(), {dest: 1 for _, dest, _ in commands}, total=4)
    for _, destination, _ in commands:
        if (destination / current.name / "SKILL.md").read_bytes() != skill_file.read_bytes():
            fail(f"入口内容变化未同步：{destination}")

    runtime = current / "scripts/run.sh"
    runtime.write_text("updated runtime\n# $REPO_ROOT/fixture-shared/resource.txt\n", encoding="utf-8")
    copied_destinations = {dest: 1 for _, dest, link_mode in commands if not link_mode}
    assert_counts(install(), copied_destinations, total=4)
    runtime.chmod(0o755)
    assert_counts(install(), copied_destinations, total=4)
    for _, destination, _ in commands:
        installed_runtime = destination / current.name / "scripts/run.sh"
        if installed_runtime.read_bytes() != runtime.read_bytes() or installed_runtime.stat().st_mode & 0o777 != 0o755:
            fail(f"运行文件内容或权限未同步：{destination}")

    # 修复被改坏的链接；纯拷贝目标内容不变，仍应跳过。
    bad_link = link_root / current.name / "scripts"
    bad_link.unlink()
    bad_link.symlink_to(root / "missing runtime")
    assert_counts(install(), {link_root: 1}, total=4)
    if bad_link.resolve() != (current / "scripts").resolve():
        fail("错误运行目录链接未修复")

    extra = current / "EXTRA.md"
    extra.write_text("temporary runtime file", encoding="utf-8")
    assert_counts(install(), {dest: 1 for _, dest, _ in commands}, total=4)
    extra.unlink()
    assert_counts(install(), {dest: 1 for _, dest, _ in commands}, total=4)
    for _, destination, _ in commands:
        if (destination / current.name / extra.name).exists():
            fail(f"源码删除的运行文件仍残留：{destination}")

    (shared / "resource.txt").write_text("updated shared fixture", encoding="utf-8")
    assert_counts(install(), copied_destinations, total=4)
    for _, destination, _ in commands:
        if (destination.parent / shared.name / "resource.txt").read_text() != "updated shared fixture":
            fail(f"共享资源未同步：{destination}")
    assert_counts(install(), {}, total=4)

    unmarked_copy_name = "feipi-unmarked-copy"
    historical = create_skill(unmarked_copy_name, resources=False)
    subprocess.run(["git", "add", "--", str(historical / "SKILL.md")], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                    "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
                    "commit", "--quiet", "-m", "Add historical skill"], cwd=repo, check=True)
    shutil.rmtree(historical)
    (source_root / "deleted-skills.txt").write_text(
        f"# fixture historical skill\n{unmarked_copy_name}\n", encoding="utf-8"
    )

    preserved = {}
    removed = []
    foreign_source = root / "other source/skills/feipi-foreign"
    (foreign_source / "scripts").mkdir(parents=True)
    for _, destination, link_mode in commands:
        assert_installed_tree(destination, [current, retired, marker_only], link_mode)
        for source in (current, retired, marker_only):
            if Path((destination / source.name / marker).read_text().strip()).resolve() != source.resolve():
                fail(f"缺少安装来源：{destination / source.name}")
        if link_mode:
            # 模拟已部署的旧版真实目录：入口实拷，只有内部链接证明归属。
            (destination / retired.name / marker).unlink()

        removed.extend([destination / retired.name, destination / marker_only.name])
        for name, target in (
            ("feipi-old-absolute", source_root / "integration/feipi-old-absolute"),
            ("feipi-old-relative", source_root / "integration/feipi-old-relative"),
            ("feipi-live-retired", source_root / "integration/feipi-live-retired"),
            ("foreign-absolute", foreign_source),
            ("foreign-relative", foreign_source),
            ("foreign-broken", foreign_source / "missing"),
            ("foreign-broken-relative", foreign_source / "missing-relative"),
            ("feipi-prefix-neighbor", repo / "skills-other/feipi-prefix-neighbor"),
        ):
            if name == "feipi-live-retired":
                target.mkdir(exist_ok=True)
                (target / "keep.txt").write_text("source must survive", encoding="utf-8")
            entry = destination / name
            entry.symlink_to(os.path.relpath(target, destination) if "relative" in name else target)
            if name.startswith("feipi-old-") or name == "feipi-live-retired":
                removed.append(entry)
            else:
                preserved[entry] = entry_snapshot(entry)

        legacy = destination / "feipi-legacy-relative"
        legacy.mkdir()
        (legacy / "SKILL.md").write_text("old copied entry", encoding="utf-8")
        (legacy / "scripts").symlink_to(os.path.relpath(
            source_root / "integration" / legacy.name / "scripts", legacy
        ))
        removed.append(legacy)

        for name in ("feipi-foreign", unmarked_copy_name, "feipi-mixed", "feipi-foreign-marked"):
            entry = destination / name
            entry.mkdir()
            (entry / "SKILL.md").write_text("preserve me", encoding="utf-8")
            if name != unmarked_copy_name:
                resource_source = source_root / "integration" / name if name == "feipi-foreign-marked" else foreign_source
                (entry / "scripts").symlink_to(resource_source / "scripts")
            if name in {"feipi-mixed", "feipi-foreign-marked"}:
                (entry / "assets").symlink_to(source_root / "integration" / name / "assets")
            if name == "feipi-foreign-marked":
                (entry / marker).write_text(str(foreign_source) + "\n", encoding="utf-8")
            preserved[entry] = entry_snapshot(entry)

        def origin_data(name: str, **overrides):
            return {
                "version": 1, "source": "git", "slug": name,
                "git": {"url": "https://github.com/iampkuhz/feipi-agent-kit.git", "commit": "historical"},
                "subdirectory": f"skills/authoring/{name}", **overrides,
            }

        for name in ("feipi-patent-generate-innovation-disclosure", "feipi-openclaw-foreign",
                     "feipi-openclaw-invalid", "feipi-openclaw-wrong-path", "feipi-openclaw-conflict",
                     "feipi-openclaw-wrong-slug", "feipi-openclaw-other-marker", "feipi-openclaw-symlink-meta"):
            entry = destination / name
            entry.mkdir()
            (entry / "SKILL.md").write_text("legacy pure copy", encoding="utf-8")
            metadata = entry / ".openclaw/source-origin.json"
            metadata.parent.mkdir()
            data = origin_data(name)
            is_own_patent = name == "feipi-patent-generate-innovation-disclosure" and destination != project / ".agents/skills"
            if name in {"feipi-openclaw-foreign", "feipi-openclaw-conflict"} or (
                name == "feipi-patent-generate-innovation-disclosure" and not is_own_patent
            ):
                data["git"] = {"url": "https://github.com/other/skills.git"}
            if name == "feipi-openclaw-wrong-path":
                data["subdirectory"] = f"skills/../authoring/{name}"
            if name == "feipi-openclaw-wrong-slug":
                data["slug"] = "different skill"
            if name == "feipi-openclaw-conflict":
                (entry / "scripts").symlink_to(source_root / "integration" / name / "scripts")
            if name == "feipi-openclaw-other-marker":
                (entry / marker).write_text(str(foreign_source), encoding="utf-8")
            metadata.write_text("invalid JSON" if name == "feipi-openclaw-invalid" else json.dumps(data), encoding="utf-8")
            if name == "feipi-openclaw-symlink-meta":
                external = root / f"external-{destination.parent.name}.json"
                metadata.rename(external)
                metadata.symlink_to(external)
            if is_own_patent:
                removed.append(entry)
            else:
                preserved[entry] = entry_snapshot(entry)

        # 初次安装的真仓库内容，对 fixture 仓库来说也属于其他来源。
        original_entry = destination / "feipi-skill-govern/SKILL.md"
        if original_entry.is_file():
            preserved[original_entry] = entry_snapshot(original_entry)

    renamed = retired.with_name("feipi-renamed")
    retired.rename(renamed)
    renamed_entry = renamed / "SKILL.md"
    renamed_entry.write_text(renamed_entry.read_text(encoding="utf-8").replace(retired.name, renamed.name), encoding="utf-8")
    shutil.rmtree(marker_only)
    marker_only.mkdir()  # 目录仍存在但已无 SKILL.md，也应退役。
    moved = source_root / "content/writing" / current.name
    moved.parent.mkdir(parents=True)
    current.rename(moved)
    moved_entry = moved / "SKILL.md"
    moved_entry.write_text(moved_entry.read_text(encoding="utf-8").replace("\nfixture\n", "\nupdated current skill\n"), encoding="utf-8")

    # 注册表未同步时，必须在任何清理或安装之前中止。
    before = {entry: entry_snapshot(entry) for entry in removed}
    install(expect_success=False)
    for entry, snapshot in before.items():
        if entry_snapshot(entry) != snapshot:
            fail(f"注册表无效时改动了入口：{entry}")

    write_registry([moved, renamed])
    for iteration in range(2):
        outputs = install()
        deleted = {dest: sum(entry.parent == dest for entry in removed) for _, dest, _ in commands}
        assert_counts(outputs, {dest: 2 for _, dest, _ in commands} if iteration == 0 else {},
                      total=3, added=1 if iteration == 0 else 0, deleted=deleted if iteration == 0 else None,
                      preserved=1)
        for destination, output in outputs.items():
            expected = [entry for entry in removed if entry.parent == destination] if iteration == 0 else []
            messages = [line for line in output.splitlines() if "[删除] 已移除本仓库旧入口：" in line]
            if len(messages) != len(expected) or any(
                not any(line.endswith(f"/{entry.name}") for line in messages) for entry in expected
            ):
                fail(f"删除日志与实际清理不一致：{destination}")
            preservation_messages = [line for line in output.splitlines() if "[保留]" in line]
            if len(preservation_messages) != 1 or f"/{unmarked_copy_name}（与仓库历史 Skill 同名" not in preservation_messages[0]:
                fail(f"保留明细应只包含归属未确认的历史同名入口：{destination}")
            if "[清理]" in output or str(destination / "feipi-foreign") in output:
                fail(f"输出了重复汇总或其他来源的入口：{destination}")
        for entry in removed:
            if os.path.lexists(entry):
                fail(f"本仓库旧入口未清理：{entry}")
        for entry, snapshot in preserved.items():
            if entry_snapshot(entry) != snapshot:
                fail(f"其他来源入口被修改：{entry}")
        for _, destination, link_mode in commands:
            assert_installed_tree(destination, [moved, renamed], link_mode)
            for source in (moved, renamed):
                if Path((destination / source.name / marker).read_text().strip()).resolve() != source.resolve():
                    fail(f"改名或迁层后来源未同步：{destination / source.name}")
            if (destination / moved.name / "SKILL.md").read_bytes() != moved_entry.read_bytes():
                fail(f"当前入口未更新：{destination / moved.name}")
        if not (source_root / "integration/feipi-live-retired/keep.txt").is_file():
            fail("清理旧入口误删了链接指向的源码")

    command, destination, _ = commands[-1]
    terminal_env = dict(env, TERM="xterm-256color")
    terminal_env.pop("NO_COLOR", None)

    def assert_detail(output: str, detail: str, style: str = "") -> None:
        styled = f"\x1b[{style}m{detail}\x1b[0m" if style else detail
        if f"  {styled}" not in output.splitlines():
            fail(f"终端明细颜色或行尾样式不符：{detail}\n{output[-1800:]!r}")

    link_command, _, _ = commands[0]
    link_skip = f"[跳过] 共享/{shared.name}（链接未变）"
    assert_detail(run_in_terminal(link_command, repo, terminal_env), link_skip, "90")

    (renamed / version_path).write_text("version: 2\n", encoding="utf-8")
    added = create_skill("feipi-added", resources=False)
    write_registry([moved, renamed, added])
    retired_entry = destination / "feipi-terminal-retired"
    retired_entry.symlink_to(source_root / "integration" / retired_entry.name)
    output = run_in_terminal(command, repo, terminal_env)
    assert_detail(output, f"[更新] {renamed.name}（v1 → v2）", "1;34")
    assert_detail(output, f"[新增] {added.name}", "1;32")
    assert_detail(output, f"[跳过] {moved.name}（内容未变）", "90")
    assert_detail(output, f"[删除] 已移除本仓库旧入口：{retired_entry}", "1;33")
    assert_detail(output, f"[保留] {destination / unmarked_copy_name}（与仓库历史 Skill 同名，无法确认归属）")
    for title in ("Skills 安装 · 预检查", "openclaw"):
        if f"\x1b[1;36m{title}\x1b[0m" not in output.splitlines():
            fail(f"终端分节标题样式不符：{title}\n{output[-1800:]!r}")
    counts = ("\x1b[1;32m新增 1\x1b[0m · \x1b[1;34m更新 1\x1b[0m · "
              "\x1b[1;33m删除 1\x1b[0m · 保留 1 · 跳过 2 · 警告 0")
    for title in ("  小计：", "总计："):
        if f"\x1b[1m{title}\x1b[0m{counts}" not in output.splitlines():
            fail(f"终端汇总配色与状态不一致：{title}\n{output[-1200:]}")

    linked_shared = link_root.parent / shared.name
    linked_shared.unlink()
    linked_shared.mkdir()
    warning = f"[警告] 共享/{shared.name}（目标已存在且非软链接，跳过：{linked_shared}）"
    output = run_in_terminal(link_command, repo, terminal_env)
    assert_detail(output, warning, "1;33")
    assert_detail(output, "[警告] 有 1 项因警告跳过，请查看上方原因。", "1;33")
    for overrides in ({"NO_COLOR": "1"}, {"TERM": "dumb"}):
        output = run_in_terminal(link_command, repo, dict(terminal_env, **overrides))
        if "\x1b[" in output or f"  {warning}" not in output.splitlines():
            fail(f"{overrides} 下未收到纯文本安装日志：{output[-1200:]!r}")
    redirected = subprocess.run(link_command, cwd=repo, env=terminal_env, check=True,
                                text=True, capture_output=True, timeout=60)
    if "\x1b[" in redirected.stdout + redirected.stderr or f"  {warning}" not in redirected.stderr.splitlines():
        fail("重定向时未收到纯文本安装警告")
    linked_shared.rmdir()
    linked_shared.symlink_to(shared)

    # 写入失败不能变成成功的“跳过”，也不能损坏现有安装。
    fakebin = root / "failing-copy-bin"
    fakebin.mkdir()
    copy_command = fakebin / "cp"
    copy_command.write_text("#!/bin/sh\nexit 77\n", encoding="utf-8")
    copy_command.chmod(0o755)
    failure_env = dict(env, PATH=f"{fakebin}{os.pathsep}{env['PATH']}")
    moved_entry.write_text(moved_entry.read_text(encoding="utf-8") + "\nchanged before failed copy\n", encoding="utf-8")
    for command, destination, _ in commands:
        before = entry_identity(destination / moved.name)
        result = subprocess.run(command, cwd=repo, env=failure_env, text=True, capture_output=True, timeout=60)
        if result.returncode == 0 or "[失败] 安装失败：" not in result.stderr or "总计：" in result.stdout:
            fail(f"安装失败被误报为跳过或成功：{command}")
        if entry_identity(destination / moved.name) != before:
            fail(f"失败的安装损坏了已有入口：{destination}")


def validate_installation(skills: list[Path]) -> None:
    with tempfile.TemporaryDirectory(prefix="feipi-skill-layout-") as temporary:
        root = Path(temporary)
        project = root / "project"
        project.mkdir()
        env = dict(os.environ)

        feitato = [skill for skill in skills if skill.is_relative_to(REPO_ROOT / "skills/feitato")]
        optional = [skill for skill in skills if skill.is_relative_to(REPO_ROOT / "skills/life")]
        general = [skill for skill in skills if skill not in feitato + optional]

        for agent, directory in (("", ".agents"), ("codex", ".agents"),
                                 ("claudecode", ".claude"), ("cursor", ".cursor")):
            options = ["--agent", agent] if agent else []
            run_installer([*options, "--dir", str(project)], env)
            installed = project / directory / "skills"
            assert_installed_tree(installed, general, link_mode=False)
            for source in feitato + optional:
                if os.path.lexists(installed / source.name):
                    fail(f"常规项目安装包含非默认成员：{installed / source.name}")

        subprocess.run(["git", "init", "-q", str(project)], check=True)
        result = subprocess.run([str(REPO_ROOT / "workbench"), "install", "feitato", str(project)],
                                cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=60)
        if result.returncode:
            fail(f"Feitato 整套安装失败：{result.stdout[-1200:]}\n{result.stderr[-1200:]}")
        if os.path.lexists(project / "AGENTS.md"):
            fail("Feitato 套件安装自动创建了项目 AGENTS.md")
        for role in ("feitato_worker", "feitato_comment_reviewer"):
            source = REPO_ROOT / "templates/agent/roles" / f"{role}.toml"
            target = project / ".codex/agents" / source.name
            if not target.is_file() or target.read_bytes() != source.read_bytes():
                fail(f"Feitato 角色未随套件安装：{target}")

        notices = project / ".agents" / packaging["FEITATO_NOTICE_FILE"]
        notice_data = notices.read_bytes()
        notice_sources = [REPO_ROOT / name for name in packaging["FEITATO_SHARED_NOTICES"]]
        notice_sources.extend(
            source / name for source in feitato for name in packaging["FEITATO_SKILL_NOTICES"]
            if (source / name).is_file()
        )
        for source in notice_sources:
            if source.read_bytes().rstrip() not in notice_data:
                fail(f"Feitato 套件许可文件遗漏：{source}")
        receipt = json.loads((project / ".agents/feitato-install.json").read_text(encoding="utf-8"))
        if receipt["skills"] != sorted(source.name for source in feitato):
            fail("Feitato 安装回执未记录完整的套件成员")

        run_installer(["--dir", str(project)], env)
        assert_installed_tree(project / ".agents/skills", general + feitato, link_mode=False)

        codex_home = root / "codex-home"
        env["CODEX_HOME"] = str(codex_home)
        run_installer(["--agent", "codex"], env)
        user_skills = [REPO_ROOT / entry["path"] for entry in parse_registry(REPO_ROOT)
                       if entry["install-scope"] == "user"]
        assert_installed_tree(codex_home / "skills", [s for s in user_skills if s not in optional], link_mode=True)
        for skill in optional:
            if os.path.lexists(codex_home / "skills" / skill.name):
                fail(f"常规用户安装包含选装成员：{skill.name}")
        for project_skill in set(skills) - set(user_skills):
            user_path = codex_home / "skills" / project_skill.name
            if user_path.exists() or user_path.is_symlink():
                fail(f"项目级 Skill 泄漏到用户目录：{user_path}")
            proc = subprocess.run(
                ["bash", str(INSTALLER), "--agent", "codex", "--skill", project_skill.name],
                cwd=REPO_ROOT, env=env, capture_output=True, text=True, errors="replace",
            )
            if proc.returncode == 0 or user_path.exists() or user_path.is_symlink():
                fail(f"用户级单项安装接受了项目级 Skill：{project_skill.name}")
        validate_retired_entries(root, codex_home / "skills", project, env)


def main() -> None:
    skills = registry_paths()
    validate_source_layout(skills)
    validate_installation(skills)
    print(f"Skill layout validation passed: {len(skills)} skills; host metadata, install filtering and cleanup verified")


if __name__ == "__main__":
    main()
