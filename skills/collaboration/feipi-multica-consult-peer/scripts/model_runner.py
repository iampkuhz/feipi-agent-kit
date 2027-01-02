"""通过本机 CLI 发起一次限时、禁工具的第二模型咨询。"""
from __future__ import annotations

from contextvars import ContextVar
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Sequence

MAX_PROMPT_BYTES = 48 * 1024
MAX_STREAM_BYTES = 256 * 1024
MAX_REPLY_BYTES = 24 * 1024
MAX_REPLY_TOKENS = 1800
DEFAULT_TIMEOUT = 120

_LAST_OBSERVED_MODEL: ContextVar[str | None] = ContextVar("feipi_peer_model", default=None)


def last_observed_model() -> str | None:
    """返回上次成功调用中 CLI 明确报告的模型标识。"""
    return _LAST_OBSERVED_MODEL.get()


def _environment() -> dict[str, str]:
    # 只保留 CLI 登录根目录、基础进程变量和证书设置，不传入 Multica
    # 任务身份、令牌或仓库路径。
    allowed = (
        "HOME", "USER", "LOGNAME", "PATH", "LANG", "LC_ALL", "LC_CTYPE",
        "CODEX_HOME", "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
        "SYSTEMROOT", "WINDIR",
    )
    source = os.environ
    result = {key: source[key] for key in allowed if source.get(key)}
    if not result.get("PATH"):
        result["PATH"] = os.defpath
    return result


def _append_limited(target: bytearray, data: bytes, proc: subprocess.Popen[bytes], exceeded: threading.Event) -> bool:
    if len(target) + len(data) > MAX_STREAM_BYTES:
        exceeded.set()
        try:
            proc.terminate()
        except OSError:
            pass
        return False
    target.extend(data)
    return True


def _drain(stream, target: bytearray, proc: subprocess.Popen[bytes], exceeded: threading.Event) -> None:
    try:
        while True:
            chunk = stream.read(8192)
            if not chunk or not _append_limited(target, chunk, proc, exceeded):
                return
    finally:
        stream.close()


def _invoke(command: Sequence[str], prompt: str, cwd: str, env: dict[str, str], timeout: int) -> bytes:
    encoded = prompt.encode("utf-8")
    if len(encoded) > MAX_PROMPT_BYTES:
        raise RuntimeError("第二模型请求过长")
    try:
        proc = subprocess.Popen(
            list(command), cwd=cwd, env=env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False,
        )
    except (OSError, ValueError):
        raise RuntimeError("第二模型本机 CLI 无法启动") from None

    stdout, stderr = bytearray(), bytearray()
    exceeded = threading.Event()
    out_thread = threading.Thread(target=_drain, args=(proc.stdout, stdout, proc, exceeded), daemon=True)
    err_thread = threading.Thread(target=_drain, args=(proc.stderr, stderr, proc, exceeded), daemon=True)
    out_thread.start()
    err_thread.start()

    def feed() -> None:
        try:
            assert proc.stdin is not None
            proc.stdin.write(encoded)
            proc.stdin.close()
        except (BrokenPipeError, OSError):
            pass

    in_thread = threading.Thread(target=feed, daemon=True)
    in_thread.start()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        exceeded.set()
        timed_out = True
    else:
        timed_out = False
    in_thread.join(timeout=1)
    out_thread.join(timeout=2)
    err_thread.join(timeout=2)
    if timed_out:
        raise RuntimeError("第二模型调用超时")
    if exceeded.is_set():
        raise RuntimeError("第二模型输出超过限制")
    if proc.returncode != 0:
        raise RuntimeError("第二模型本机 CLI 调用失败")
    return bytes(stdout)


def _link_login_file(source: Path, destination: Path) -> None:
    """将现有登录文件直接链接进一次性 CLI home，不读取或复制内容。"""
    try:
        os.symlink(source, destination)
    except OSError:
        raise RuntimeError("第二模型本机 CLI 凭据不可用") from None


def _json_objects(stream: bytes) -> list[dict]:
    objects: list[dict] = []
    for line in stream.decode("utf-8", errors="replace").splitlines():
        try:
            value = json.loads(line)
        except (ValueError, TypeError):
            continue
        if isinstance(value, dict):
            objects.append(value)
    return objects


def _find_model(value: object) -> str | None:
    if isinstance(value, dict):
        for key in ("model", "model_id", "modelId", "model_name", "modelName"):
            found = value.get(key)
            if isinstance(found, str) and found:
                return found
        usage = value.get("modelUsage")
        if isinstance(usage, dict) and usage:
            key = next(iter(usage))
            if isinstance(key, str) and key:
                return key
        for child in value.values():
            found = _find_model(child)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_model(child)
            if found:
                return found
    return None


def _codex_reply(events: list[dict], last_path: Path) -> tuple[str, str | None]:
    try:
        reply = last_path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        raise RuntimeError("第二模型没有返回最终答复") from None
    model = None
    for event in events:
        if event.get("type") in ("session_meta", "turn_context", "thread.started"):
            model = _find_model(event)
            if model:
                break
    return reply, model


def _qoder_reply(events: list[dict]) -> tuple[str, str | None]:
    # Qoder 的单次调用 JSON 封套将 CLI 诊断信息与最终答复分开。
    candidates = [obj for obj in events if isinstance(obj.get("result"), str)]
    if not candidates:
        raise RuntimeError("第二模型没有返回最终答复")
    final = candidates[-1]
    return final["result"].strip(), _find_model(final)


def run_model(provider: str, model: str, prompt: str, *, timeout: int = DEFAULT_TIMEOUT) -> str:
    """在一次性空工作目录中调用一个本机 CLI，禁用工具并限制输入输出。

    调用方负责授权并最小化问题内容。此函数不转发 Multica 环境变量、聊天
    会话、仓库目录、历史会话、附件或运行时插件。
    """
    _LAST_OBSERVED_MODEL.set(None)
    if provider not in ("codex", "qoder"):
        raise RuntimeError("第二模型运行时不受支持")
    if not isinstance(model, str) or not model or "\x00" in model or "\n" in model:
        raise RuntimeError("第二模型标识无效")
    if not isinstance(prompt, str) or not prompt.strip() or "\x00" in prompt:
        raise RuntimeError("第二模型请求无效")
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 300:
        raise RuntimeError("第二模型超时设置无效")

    env = _environment()
    executable = shutil.which("codex" if provider == "codex" else "qodercli", path=env["PATH"])
    if not executable:
        raise RuntimeError("第二模型本机 CLI 不可用")

    with tempfile.TemporaryDirectory(prefix="feipi-peer-") as temporary:
        tmp = Path(temporary)
        private_home = tmp / "home"
        private_home.mkdir()
        isolated_env = {key: value for key, value in env.items() if key != "CODEX_HOME"}
        isolated_env.update(HOME=str(private_home), TMPDIR=temporary, TMP=temporary, TEMP=temporary)
        last_path = tmp / "reply.txt"
        original_home = Path(os.environ.get("HOME") or Path.home())
        if provider == "codex":
            original_codex_home = Path(os.environ.get("CODEX_HOME") or (original_home / ".codex"))
            private_codex_home = tmp / "codex"
            private_codex_home.mkdir()
            _link_login_file(original_codex_home / "auth.json", private_codex_home / "auth.json")
            isolated_env["CODEX_HOME"] = str(private_codex_home)
            command = [
                executable, "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
                "--skip-git-repo-check", "--sandbox", "read-only", "--no-subagents", "--model", model,
                "-c", "model_reasoning_effort=medium", "-c", "features.respect_system_proxy=true",
                "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "apps",
                "--disable", "plugins", "--disable", "hooks", "--disable", "multi_agent_v2",
                "--color", "never", "--json", "--output-last-message", str(last_path), "-",
            ]
        else:
            isolated_env["QODER_FEATURE_WORKFLOWS_DISABLE"] = "true"
            qoder_config = Path(os.environ.get("QODER_CONFIG_DIR") or (original_home / ".qoder"))
            skills_dir = qoder_config / "skills"
            disabled_skills = {}
            try:
                disabled_skills = {item.name: "off" for item in skills_dir.iterdir() if item.is_dir()}
            except FileNotFoundError:
                pass
            except OSError:
                raise RuntimeError("第二模型的用户技能列表不可读，无法隔离") from None
            qoder_settings_override = json.dumps({
                "disableAllHooks": True,
                "hooksConfig": {"enabled": False},
                "enabledPlugins": {},
                "context": {"fileName": "__feipi_peer_no_inherited_instructions__"},
                "skillOverrides": disabled_skills,
                "outputStyle": "",
                "general": {"enableAutoUpdate": False},
            }, separators=(",", ":"))
            command = [
                executable, "--config-dir", str(qoder_config), "--print", "--model", model,
                "--reasoning-effort", "medium", "--max-output-tokens", str(MAX_REPLY_TOKENS),
                "--output-format", "json", "--tools", "", "--strict-mcp-config",
                "--no-session-persistence", "--setting-sources", "user", "--settings",
                qoder_settings_override,
            ]
        events = _json_objects(_invoke(command, prompt, temporary, isolated_env, timeout))
        reply, observed_model = _codex_reply(events, last_path) if provider == "codex" else _qoder_reply(events)
        if not reply:
            raise RuntimeError("第二模型返回空答复")
        if len(reply.encode("utf-8")) > MAX_REPLY_BYTES:
            raise RuntimeError("第二模型答复超过限制")
        _LAST_OBSERVED_MODEL.set(observed_model)
        return reply
