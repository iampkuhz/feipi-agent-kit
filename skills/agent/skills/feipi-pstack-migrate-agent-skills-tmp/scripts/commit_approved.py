#!/usr/bin/env python3
"""Write, commit, and push the exact migration files bound by one approval."""

import argparse
from dataclasses import dataclass
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile


PACKAGE = Path("skills/engineering/feipi-engineering-feiteto-mode")
KIT_PATHS = {"skills", "tools", "rules", "runtimes", "components", "docs"}
LOCAL_ONLY = {".git", ".agents", ".codex", ".env", ".mcp.json", "settings.local.json"}


@dataclass(frozen=True)
class ApprovedFile:
    path: Path
    digest: str
    content: bytes
    needs_write: bool
    needs_commit: bool
    mode: int | None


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


def save_receipt(path, result):
    replace_file(path, (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())


def verify_approval(manifest, record, files, kit_scope):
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
    executable = proof.get("executable_paths", [])
    if (not isinstance(executable, list) or any(not isinstance(name, str) for name in executable)
            or len(set(executable)) != len(executable) or set(executable) - files.keys()):
        raise ValueError("批准的可执行路径必须是清单内的唯一文件")
    return message, set(executable)


def approved_files(manifest, files, kit_scope, executable):
    root = Path(git("rev-parse", "--show-toplevel").stdout.decode().strip())
    if root != Path.cwd():
        raise ValueError("需从 Kit 根执行")
    approved = {}
    for name, record in files.items():
        relative = Path(name)
        target = relative if kit_scope else PACKAGE / relative
        if (relative.is_absolute() or relative.as_posix() != name or relative == Path(".")
                or ".." in relative.parts or target.resolve() != root / target
                or (target.exists() and not target.is_file())):
            raise ValueError(f"批准路径不在正式目录或不是普通文件：{name}")
        if kit_scope and (len(target.parts) < 2 or target.parts[0] not in KIT_PATHS
                          or any(part in LOCAL_ONLY for part in target.parts)):
            raise ValueError(f"批准路径不在 Kit 发布范围：{name}")
        source = (manifest.parent / record["source"]).resolve(strict=True)
        path = target.as_posix()
        digest = record["sha256"]
        content = source.read_bytes()
        if sha256(content).hexdigest() != digest:
            raise ValueError(f"隔离候选与获批摘要不符：{name}")
        head = blob_digest(f"HEAD:{path}")
        if head not in (record["base_sha256"], digest):
            raise ValueError(f"正式提交已偏离批准时的基线：{name}")
        working = sha256(target.read_bytes()).hexdigest() if target.exists() else None
        if working not in (head, digest):
            raise ValueError(f"正式路径已有其他工作树改动：{name}")
        if git("diff", "--cached", "--name-only", "--", path).stdout and blob_digest(f":{path}") != digest:
            raise ValueError(f"暂存区已有不同版本：{name}")
        mode = None
        working_needs_mode = False
        if name in executable:
            mode = 0o755
            current_mode = git("ls-tree", "HEAD", "--", path).stdout.split()
            if head == digest and current_mode and current_mode[0] != b"100755":
                raise ValueError(f"同版已提交但可执行权限不同：{name}")
            working_needs_mode = target.exists() and not (target.stat().st_mode & 0o111)
            if head == digest and working_needs_mode:
                raise ValueError(f"工作树已有可执行权限改动：{name}")
        approved[name] = ApprovedFile(target, digest, content,
                                      working != digest or working_needs_mode, head != digest, mode)
    return approved


def publish(manifest, files, message, kit_scope, executable):
    branch = git("symbolic-ref", "HEAD").stdout.decode().strip()
    approved = approved_files(manifest, files, kit_scope, executable)
    paths = [item.path.as_posix() for item in approved.values() if item.needs_commit]
    for item in approved.values():
        if item.needs_write:
            replace_file(item.path, item.content, item.mode)
    if paths:
        git("add", "--", *paths)
        if any(blob_digest(f":{item.path.as_posix()}") != item.digest for item in approved.values()):
            raise ValueError("暂存内容与获批文件不一致")
        for name in executable:
            path = approved[name].path.as_posix()
            if not git("ls-files", "--stage", "--", path).stdout.startswith(b"100755 "):
                raise ValueError(f"暂存文件缺批准的可执行权限：{name}")
        subject = ("Publish approved Pstack migration group" if kit_scope else
                   f"Publish approved Feiteto migration: {', '.join(files)}")
        trailer = "Pstack-Approval" if kit_scope else "Feiteto-Approval"
        git("commit", "--only", "-m", subject, "-m", f"{trailer}: {message}", "--", *paths)
        committed = git("diff-tree", "--no-commit-id", "--name-only", "-r", "-z", "HEAD").stdout
        if set(committed.decode().split("\0")) - {""} != set(paths):
            raise ValueError("提交内容超出本批批准路径")
    if any(blob_digest(f"HEAD:{item.path.as_posix()}") != item.digest for item in approved.values()):
        raise ValueError("提交版本与获批摘要不符")
    for name in executable:
        if not git("ls-tree", "HEAD", "--", approved[name].path.as_posix()).stdout.startswith(b"100755 "):
            raise ValueError(f"提交缺批准的可执行权限：{name}")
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


def commit_approved(manifest):
    manifest = manifest.resolve(strict=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    files = data.get("files")
    if data.get("status") != "approved" or not isinstance(files, dict) or not files:
        raise ValueError("需要已核对的批准文件清单")
    if data.get("scope") not in (None, "kit"):
        raise ValueError("批准清单的路径范围不受支持")
    kit_scope = data.get("scope") == "kit"
    message, executable = verify_approval(manifest, data["approval"], files, kit_scope)
    git_dir = Path(git("rev-parse", "--git-common-dir").stdout.decode().strip())
    with (git_dir / "feiteto-approval.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return publish(manifest, files, message, kit_scope, executable)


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
