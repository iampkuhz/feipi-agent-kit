#!/usr/bin/env python3
"""Write, commit, and push the exact migration files bound by one approval."""

import argparse
from dataclasses import dataclass
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory


PACKAGE = Path("skills/feitato/feitato-mode")
KIT_PATHS = {"skills", "tools", "rules", "runtimes", "components", "docs"}
KIT_EXACT_PUBLICATION_PATHS = {
    ".gitignore",
    "THIRD-PARTY-NOTICES",
    "scripts/harness/validate_registry.py",
    "harness/schemas/skill-registry.schema.json",
    "scripts/workbench/main.py",
}
LOCAL_ONLY = {".git", ".agents", ".codex", ".env", ".mcp.json", "settings.local.json"}


@dataclass(frozen=True)
class ApprovedFile:
    path: Path
    digest: str
    content: bytes
    needs_write: bool
    needs_commit: bool
    mode: int | None
    git_mode: bytes | None


def git(*args, check=True):
    return subprocess.run(["git", "--literal-pathspecs", *args], capture_output=True, check=check)


def blob_digest(revision):
    result = git("cat-file", "blob", revision, check=False)
    return sha256(result.stdout).hexdigest() if result.returncode == 0 else None


def replace_file(path, content, mode=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            if mode is None:
                mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
            temporary.chmod(mode)
            output.write(content)
            output.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def replace_link(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as directory:
        temporary = Path(directory) / "link"
        temporary.symlink_to(os.fsdecode(content))
        temporary.replace(path)


def approved_paths(proof, files, field):
    names = proof.get(field, [])
    if (not isinstance(names, list) or any(not isinstance(name, str) for name in names)
            or len(set(names)) != len(names) or set(names) - files.keys()):
        raise ValueError(f"{field} 必须是清单内的唯一文件")
    return set(names)


def kit_publication_path(path):
    if path.as_posix() in KIT_EXACT_PUBLICATION_PATHS:
        return True
    if len(path.parts) < 2 or any(part in LOCAL_ONLY for part in path.parts):
        return False
    return path.parts[0] in KIT_PATHS or path.is_relative_to(Path("assets/skill-icons"))


def new_skill_entry(path, head):
    return (head is None and path.name == "SKILL.md" and path.parts[0] == "skills"
            and len(path.parts) in (4, 5) and path.parent.name.startswith(("feipi-", "feitato-", "principle-")))


def read_link(root, target, source, files, symlinks):
    link = os.readlink(source)
    if Path(link).is_absolute():
        raise ValueError(f"批准的链接须为相对路径：{target}")
    destination = Path(os.path.abspath(root / target.parent / link))
    if (not destination.is_relative_to(root) or not kit_publication_path(destination.relative_to(root))
            or destination.resolve() != destination):
        raise ValueError(f"批准的相对链接目标不在 Kit 发布范围或经过另一处链接：{target}")
    name = destination.relative_to(root).as_posix()
    if name in symlinks or (not destination.is_file() and name not in files):
        raise ValueError(f"相对链接须指向已存在或同组批准的普通文件：{target}")
    return os.fsencode(link)


def save_receipt(path, result):
    replace_file(path, (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())


def verify_review_bundle(manifest, data, proof, executable, symlinks):
    if "group_manifests" not in data and "frozen_review" not in data and "frozen_review_sha256" not in proof:
        return
    reference = data.get("frozen_review")
    if not isinstance(reference, dict):
        raise ValueError("合并发布缺用户实际确认的冻结清单")
    content = (manifest.parent / reference["path"]).read_bytes()
    digest = sha256(content).hexdigest()
    if reference.get("sha256") != digest or proof.get("frozen_review_sha256") != digest:
        raise ValueError("合并发布的冻结清单与用户批准绑定不符")
    frozen = json.loads(content)
    if (frozen.get("scope") != "kit" or frozen.get("status") != "review_ready"
            or frozen.get("files") != data["files"] or frozen.get("group_manifests") != data.get("group_manifests")
            or frozen.get("executable_paths") != sorted(executable) or frozen.get("symlink_paths") != sorted(symlinks)):
        raise ValueError("合并发布的文件、基线或类型偏离实际交审的冻结清单")


def verify_approval(manifest, data, kit_scope):
    record, files = data["approval"], data["files"]
    evidence = (manifest.parent / record["evidence"]).read_bytes()
    if sha256(evidence).hexdigest() != record["sha256"]:
        raise ValueError("用户批准证据摘要不符")
    proof = json.loads(evidence)
    if (proof.get("scope") == "kit") != kit_scope:
        raise ValueError("用户批准证据和清单的路径范围不一致")
    locator = proof.get("approval_message", proof.get("approval", {}))
    message = record["message"]
    if (not isinstance(message, str) or not message or any(c.isspace() for c in message)
            or locator.get("message") != message or not locator.get("turn") or not locator.get("text")):
        raise ValueError("用户批准消息定位不符")
    approved = proof.get("approved_files")
    if approved is None and "approved" in proof:
        item = proof["approved"]
        approved = {item["file"]: item["sha256"]}
    if approved is None and "candidate" in proof:
        name = proof["task"]["file"]
        if proof.get("approved_paths") == [name]:
            approved = {name: proof["candidate"]["sha256"]}
    if approved != {name: entry["sha256"] for name, entry in files.items()}:
        raise ValueError("清单与用户批准的路径或版本不一致")
    executable = approved_paths(proof, files, "executable_paths")
    symlinks = approved_paths(proof, files, "symlink_paths")
    if executable & symlinks or (symlinks and not kit_scope):
        raise ValueError("相对链接仅用于 Kit 分组发布，与可执行普通文件分别登记")
    verify_review_bundle(manifest, data, proof, executable, symlinks)
    return message, executable, symlinks


def approved_files(manifest, files, kit_scope, executable, symlinks):
    root = Path(git("rev-parse", "--show-toplevel").stdout.decode().strip())
    if root != Path.cwd():
        raise ValueError("需从 Kit 根执行")
    approved = {}
    read_metadata = None
    for name, record in files.items():
        relative = Path(name)
        target = relative if kit_scope else PACKAGE / relative
        is_link = name in symlinks
        if (relative.is_absolute() or relative.as_posix() != name or relative == Path(".")
                or ".." in relative.parts or target.parent.resolve() != root / target.parent
                or (target.is_symlink() and not is_link)
                or (target.exists() and not target.is_symlink() and (is_link or not target.is_file()))):
            raise ValueError(f"批准路径不在正式目录或路径类型冲突：{name}")
        if kit_scope and not kit_publication_path(target):
            raise ValueError(f"批准路径不在 Kit 发布范围：{name}")
        source = manifest.parent / record["source"]
        path = target.as_posix()
        digest = record["sha256"]
        if source.is_symlink() != is_link:
            raise ValueError(f"候选路径类型与批准不符：{name}")
        content = read_link(root, target, source, files, symlinks) if is_link else source.read_bytes()
        if sha256(content).hexdigest() != digest:
            raise ValueError(f"隔离候选与获批摘要不符：{name}")
        head = blob_digest(f"HEAD:{path}")
        if head not in (record["base_sha256"], digest):
            raise ValueError(f"正式提交已偏离批准时的基线：{name}")
        if kit_scope and new_skill_entry(target, head):
            if read_metadata is None:
                validator = root / "scripts/harness/validate_registry.py"
                read_metadata = runpy.run_path(str(validator))["read_metadata"]
            if is_link or read_metadata(source)["install-scope"] != "project":
                raise ValueError(f"本批新增 Skill 须显式使用 install-scope: project：{name}")
        working = None
        if target.is_symlink():
            working = sha256(os.fsencode(os.readlink(target))).hexdigest()
        elif target.exists():
            working = sha256(target.read_bytes()).hexdigest()
        if working not in (head, digest):
            raise ValueError(f"正式路径已有其他工作树改动：{name}")
        if git("diff", "--cached", "--name-only", "--", path).stdout and blob_digest(f":{path}") != digest:
            raise ValueError(f"暂存区已有不同版本：{name}")
        mode = None
        git_mode = b"120000" if is_link else None
        working_needs_mode = False
        if name in executable:
            mode = 0o755
            git_mode = b"100755"
            working_needs_mode = target.exists() and not (target.stat().st_mode & 0o111)
            if head == digest and working_needs_mode:
                raise ValueError(f"工作树已有可执行权限改动：{name}")
        if git_mode is not None and head == digest:
            current_mode = git("ls-tree", "HEAD", "--", path).stdout
            if not current_mode.startswith(git_mode + b" "):
                raise ValueError(f"同版已提交但 Git 路径类型或权限不同：{name}")
        approved[name] = ApprovedFile(target, digest, content,
                                      working != digest or working_needs_mode, head != digest, mode, git_mode)
    return approved


def publish(manifest, files, message, kit_scope, executable, symlinks):
    branch = git("symbolic-ref", "HEAD").stdout.decode().strip()
    approved = approved_files(manifest, files, kit_scope, executable, symlinks)
    paths = [item.path.as_posix() for item in approved.values() if item.needs_commit]
    for item in approved.values():
        if item.needs_write:
            if item.git_mode == b"120000":
                replace_link(item.path, item.content)
            else:
                replace_file(item.path, item.content, item.mode)
    if paths:
        git("add", "--", *paths)
        if any(blob_digest(f":{item.path.as_posix()}") != item.digest for item in approved.values()):
            raise ValueError("暂存内容与获批文件不一致")
        for item in approved.values():
            if item.git_mode and not git("ls-files", "--stage", "--", item.path.as_posix()).stdout.startswith(item.git_mode + b" "):
                raise ValueError(f"暂存的 Git 路径类型或权限与批准不符：{item.path}")
        subject = ("Publish approved Pstack migration group" if kit_scope else
                   f"Publish approved Feiteto migration: {', '.join(files)}")
        trailer = "Pstack-Approval" if kit_scope else "Feiteto-Approval"
        git("commit", "--only", "-m", subject, "-m", f"{trailer}: {message}", "--", *paths)
        committed = git("diff-tree", "--no-commit-id", "--name-only", "-r", "-z", "HEAD").stdout
        if set(committed.decode().split("\0")) - {""} != set(paths):
            raise ValueError("提交内容超出本批批准路径")
    if any(blob_digest(f"HEAD:{item.path.as_posix()}") != item.digest for item in approved.values()):
        raise ValueError("提交版本与获批摘要不符")
    for item in approved.values():
        if item.git_mode and not git("ls-tree", "HEAD", "--", item.path.as_posix()).stdout.startswith(item.git_mode + b" "):
            raise ValueError(f"提交的 Git 路径类型或权限与批准不符：{item.path}")
    result = {
        "status": "committed",
        "approval_message": message,
        "files": {
            name: {"sha256": item.digest, "commit": git(
                "log", "-1", "--format=%H", "--", item.path.as_posix()
            ).stdout.decode().strip()}
            for name, item in approved.items()
        },
    }
    receipt = manifest.with_suffix(".publication.json")
    save_receipt(receipt, result)
    upstream = git("for-each-ref", "--format=%(upstream:remotename) %(upstream:remoteref)",
                   branch).stdout.decode().split()
    if len(upstream) != 2:
        raise ValueError("本地已提交，当前分支尚未设置跟踪远端")
    remote, ref = upstream
    git("push", remote, f"HEAD:{ref}")
    remote_head = git("ls-remote", "--exit-code", remote, ref).stdout.decode().split()[0]
    head = git("rev-parse", "HEAD").stdout.decode().strip()
    if remote_head != head or git("rev-parse", "@{upstream}").stdout.decode().strip() != head:
        raise ValueError("当前 HEAD 与跟踪远端不同，需核对同步状态")
    result.update(status="synced", remote=remote, ref=ref, head=head)
    save_receipt(receipt, result)
    return result


def prepare_group(manifests):
    """Combine review-ready Kit manifests without writing any publication paths."""
    files = {}
    modes = {}
    groups = []
    for path in manifests:
        manifest = path.resolve(strict=True)
        content = manifest.read_bytes()
        group = json.loads(content)
        incoming = group.get("files")
        if group.get("scope") != "kit" or group.get("status") != "review_ready" or not isinstance(incoming, dict) or not incoming:
            raise ValueError(f"仅合并已冻结交审的 Kit 清单：{manifest}")
        executable = approved_paths(group, incoming, "executable_paths")
        symlinks = approved_paths(group, incoming, "symlink_paths")
        if executable & symlinks:
            raise ValueError(f"链接与可执行普通文件须分别登记：{manifest}")
        groups.append({"path": str(manifest), "sha256": sha256(content).hexdigest()})
        for name, record in incoming.items():
            mode = "symlink" if name in symlinks else "executable" if name in executable else "file"
            entry = {"source": os.path.abspath(manifest.parent / record["source"]),
                     "sha256": record["sha256"], "base_sha256": record["base_sha256"]}
            if name in files:
                previous = files[name]
                if (entry["sha256"], entry["base_sha256"], mode) != (previous["sha256"], previous["base_sha256"], modes[name]):
                    raise ValueError(f"分组在共享路径存在不同候选、基线或类型，合成一次后再交审：{name}")
            else:
                files[name] = entry
                modes[name] = mode

    executable = {name for name, mode in modes.items() if mode == "executable"}
    symlinks = {name for name, mode in modes.items() if mode == "symlink"}
    approved_files(manifests[0].resolve(), files, True, executable, symlinks)
    return {"scope": "kit", "status": "review_ready", "group_manifests": groups,
            "executable_paths": sorted(executable), "symlink_paths": sorted(symlinks), "files": files}


def commit_approved(manifest):
    manifest = manifest.resolve(strict=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    files = data.get("files")
    if data.get("status") != "approved" or not isinstance(files, dict) or not files:
        raise ValueError("需要已核对的批准文件清单")
    if data.get("scope") not in (None, "kit"):
        raise ValueError("批准清单的路径范围不受支持")
    kit_scope = data.get("scope") == "kit"
    message, executable, symlinks = verify_approval(manifest, data, kit_scope)
    git_dir = Path(git("rev-parse", "--git-common-dir").stdout.decode().strip())
    with (git_dir / "feiteto-approval.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return publish(manifest, files, message, kit_scope, executable, symlinks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="核对并合并待交审清单，无 Git 写入")
    parser.add_argument("manifests", nargs="+", type=Path)
    args = parser.parse_args()
    if not args.prepare and len(args.manifests) != 1:
        parser.error("发布只接收一份实际获批的清单；多组先用 --prepare 合并")
    try:
        result = prepare_group(args.manifests) if args.prepare else commit_approved(args.manifests[0])
        print(json.dumps(result, ensure_ascii=False, indent=2 if args.prepare else None))
    except subprocess.CalledProcessError as error:
        parser.exit(1, f"[FAIL] Git 操作失败：{error.stderr.decode(errors='replace').strip()}\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"[FAIL] {error}\n")


if __name__ == "__main__":
    main()
