"""OpenCLI 的只读命令、浏览器状态及最小化的站点诊断。"""

from contextlib import suppress
import json
from pathlib import Path
import re
import shutil
import subprocess
from uuid import uuid4
from urllib.parse import urlsplit

from content_manifest import public_env
from xiaohongshu_url import NOTE_HOSTS, NOTE_PATH


class Failure(ValueError):
    """只携带固定原因码。上游输出可能含有账号信息或签名链接。"""


def classify(code, message, status):
    text = f"{code} {message}".lower()
    for reason, pattern in (
        ("bridge_disconnected", r"browser_connect|extension not connected|browser bridge"),
        ("rate_limited", r"rate.?limit|\b429\b|请求频繁|访问频繁"),
        ("verification_required", r"captcha|challenge|not a bot|risk.control|security block|人机|验证码|安全验证|安全限制"),
        ("content_unavailable", r"not.found|\b404\b|已删除|不存在|页面不见了"),
        ("access_denied", r"forbidden|access.denied|\b403\b|无权限|仅会员|private video"),
        ("network_request_failed", r"timeout|timed out|network|enotfound|econn|fetch failed|网络"),
        ("login_required", r"auth_required|not logged in|login.required|sign in|登录后|请登录|登录已过期"),
        ("access_unknown", r"login_wall|empty_result"),
    ):
        if re.search(pattern, text):
            return reason
    return {69: "bridge_disconnected", 75: "network_request_failed",
            77: "access_unknown", 66: "empty_result"}.get(status, "opencli_command_failed")


def invoke(*args):
    managed = Path.home() / ".local/bin/opencli"
    binary = managed if managed.is_file() else shutil.which("opencli")
    if not binary:
        raise Failure("opencli_missing")
    env = public_env()
    # browser 命令默认使用前台。自动取证只改子进程，手动登录由本人另行执行。
    env["OPENCLI_WINDOW"] = "background"
    env["OPENCLI_CLOSE_OWNED_TAB"] = "1"
    try:
        result = subprocess.run([binary, *args], capture_output=True, text=True, timeout=60, env=env)
        envelope = json.loads(result.stdout or result.stderr)
    except subprocess.TimeoutExpired:
        raise Failure("network_request_failed") from None
    except OSError:
        raise Failure("opencli_unavailable") from None
    except ValueError:
        raise Failure("opencli_invalid_response") from None
    if not isinstance(envelope, dict):
        raise Failure("opencli_invalid_response")
    if result.returncode or envelope.get("ok") is not True:
        error = envelope.get("error")
        if not isinstance(error, dict):
            raise Failure("opencli_invalid_response")
        raise Failure(classify(error.get("code"), error.get("message"), result.returncode))
    return envelope.get("data")


def bridge():
    info = invoke("doctor")
    if not isinstance(info, dict):
        raise Failure("opencli_invalid_response")
    if not info.get("daemonRunning") or info.get("daemonStale"):
        raise Failure("daemon_not_ready")
    if info.get("extensionOutdated"):
        raise Failure("extension_outdated")
    connection = info.get("connectivity")
    if info.get("extensionConnected") is not True or not isinstance(connection, dict) or connection.get("ok") is not True:
        raise Failure("bridge_disconnected")


def capabilities(site):
    result = invoke("list", "--site", site, "--limit", "100", "-f", "json")
    if not isinstance(result, dict) or not isinstance(result.get("commands"), list):
        raise Failure("opencli_invalid_response")
    return {row["command"]: row.get("access") for row in result["commands"]
            if isinstance(row, dict) and isinstance(row.get("command"), str)}


def read(site, command, *args):
    if capabilities(site).get(site + " " + command) != "read":
        raise Failure("unsupported_command")
    bridge()
    return invoke(site, command, *args, "-f", "json")


def identity(site):
    user = read(site, "whoami")
    if isinstance(user, list) and len(user) == 1:
        user = user[0]
    if not isinstance(user, dict) or user.get("site") != site:
        raise Failure("identity_unknown")
    if user.get("logged_in") is False:
        raise Failure("login_required")
    if user.get("logged_in") is not True:
        raise Failure("identity_unknown")
    return {"site": site, "browser": "connected", "identity": "logged_in",
            "resource": "unchecked", "downloader": "unchecked"}


def diagnosis(site, reason, checking=False):
    report = {"site": site, "reason": reason}
    if reason == "login_required":
        # 详情页的登录墙不能单独证明账号失效。
        try:
            if not checking:
                identity(site)
                return dict(report, identity="logged_in", reason="resource_access_unconfirmed")
        except Failure as error:
            if str(error) != "login_required":
                return diagnosis(site, str(error))
        report["identity"] = "login_required"
        with suppress(Failure):
            if f"{site} login" in capabilities(site):
                report["manual_login"] = f"opencli {site} login --window foreground"
                report["recheck"] = f"opencli {site} whoami --window background"
    elif reason in ("bridge_disconnected", "daemon_not_ready", "extension_outdated"):
        report["recheck"] = "opencli doctor"
    return report


def visible_note(url, script):
    """一次性独立页面，仅执行随包的可见页面读取函数。"""
    expected = NOTE_PATH.fullmatch(urlsplit(url).path)
    if not expected or urlsplit(url).hostname not in NOTE_HOSTS:
        raise Failure("invalid_note_url")
    bridge()
    session = ["--session", "feipi-" + uuid4().hex]
    try:
        invoke("browser", "open", url, *session)
        data = invoke("browser", "eval", "(" + script.read_text(encoding="utf-8") + ")()", *session)
    finally:
        with suppress(Failure):
            invoke("browser", "close", *session)
    if not isinstance(data, dict):
        raise Failure("opencli_invalid_response")
    if "error" in data:
        reason = data["error"]
        if reason not in ("verification_required", "rate_limited", "login_required", "access_denied",
                          "note_unavailable", "image_order_unconfirmed"):
            reason = "note_detail_not_visible"
        raise Failure(reason)
    if not isinstance(data.get("source_url"), str):
        raise Failure("opencli_invalid_response")
    address = urlsplit(data["source_url"])
    actual = NOTE_PATH.fullmatch(address.path)
    note = data.get("note")
    if (data.get("schema") != "feipi-xiaohongshu-rendered-note-v1" or address.hostname not in NOTE_HOSTS
            or not actual or actual[1] != expected[1] or not isinstance(note, dict) or note.get("noteId") != expected[1]):
        raise Failure("rendered_note_identity_mismatch")
    return data


def note_scripts():
    parent = Path(__file__).resolve().parents[3]
    if parent.name == "video" and parent.parent.name == "media" and (parent.parent.parent / "registry.yaml").is_file():
        parent = parent.parent / "notes"
    return parent / "feipi-xiaohongshu-read-note/scripts"
