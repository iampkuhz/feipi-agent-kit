#!/usr/bin/env python3
"""Use the native Codex queue for the local Feiteto review threads."""

import argparse
import json
from pathlib import Path
from queue import Empty, Queue
import re
import shutil
import subprocess
import sys
from threading import Thread
from uuid import NAMESPACE_URL, uuid5


REGISTER = Path("docs", "maintenance", "pstack", "file-review-register.md")
HEADER = "【Feiteto 队列】"
VISIBLE_REPLY = (
    "本条由 Feiteto 总控按项目授权排队。处理后请在当前会话给一条用户可见的最终回复。"
    "若是派工，按任务推进并回复结果或具体阻塞。若只是通知或回执，用一句话确认收到及是否有后续动作。"
    "单纯确认收到无需另向总控发队列回执。"
)


class AppServer:
    def __enter__(self):
        codex = shutil.which("codex")
        if not codex:
            raise RuntimeError("需要可运行的 Codex CLI。")
        self.process = subprocess.Popen(
            [codex, "app-server", "--listen", "stdio://"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        self.replies = Queue()
        self.request_id = 0
        Thread(target=self.read_replies, daemon=True).start()
        try:
            self.call("initialize", {
                "clientInfo": {"name": "feiteto_review_queue", "title": "Feiteto Review Queue", "version": "1"},
                "capabilities": {"experimentalApi": True, "requestAttestation": False},
            })
            self.write({"method": "initialized"})
        except (OSError, RuntimeError):
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=3)
        self.process.stdout.close()

    def read_replies(self):
        for line in self.process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if "id" in message and ("result" in message or "error" in message):
                self.replies.put(message)
        self.replies.put(None)

    def write(self, request):
        self.process.stdin.write(json.dumps(request, ensure_ascii=False) + "\n")
        self.process.stdin.flush()

    def call(self, method, params):
        self.request_id += 1
        self.write({"id": self.request_id, "method": method, "params": params})
        try:
            message = self.replies.get(timeout=12)
        except Empty as error:
            raise RuntimeError(f"Codex 没有确认 {method}，应核队列再重试。") from error
        if message is None or message.get("id") != self.request_id:
            raise RuntimeError(f"Codex 响应无法对应 {method}。")
        if "error" in message:
            raise RuntimeError(f"{method}: {message['error']['message']}")
        return message["result"]

    def queued(self, thread_id):
        cursor = None
        while True:
            page = self.call("thread/queue/list", {"threadId": thread_id, "cursor": cursor})
            yield from page["data"]
            cursor = page["nextCursor"]
            if cursor is None:
                break

    def enqueue(self, source, target, body, *, visible_reply=False):
        key = str(uuid5(NAMESPACE_URL, f"pstack:{source}:{target}:{body}"))
        for item in self.queued(target):
            if item["clientUserMessageId"] == key:
                return {"thread": target, "id": item["id"], "status": "already-queued"}
        message = f"{HEADER}\n来源会话 {source}\n目标会话 {target}\n\n{body}"
        if visible_reply:
            message += f"\n\n{VISIBLE_REPLY}"
        result = self.call("thread/queue/add", {
            "threadId": target,
            "clientUserMessageId": key,
            "input": [{"type": "text", "text": message, "text_elements": []}],
        })["queuedSubmission"]
        return {"thread": target, "id": result["id"], "status": "queued"}


def routes():
    section = REGISTER.read_text().split("## 单文件会话配对", 1)[1].split("\n## ", 1)[0]
    main = re.search(r"^本机总控会话为 `([0-9a-f-]+)`", section, re.M)
    if not main:
        raise RuntimeError("台账缺少本机总控会话。")
    pairs = re.findall(r"^\| `([^`]+)` \| `local` \| `([0-9a-f-]+)` \|", section, re.M)
    children = dict((thread, file) for file, thread in pairs)
    if not children or len(children) != len(pairs) or main[1] in children:
        raise RuntimeError("台账的单文件会话配对不唯一或不存在。")
    return main[1], children


def require_route(source, target, main, children):
    if not ((source == main and target in children) or (target == main and source in children)):
        raise RuntimeError("只允许 Feiteto 总控与台账配对的本机会话互投。")


def emit(data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def item_text(item):
    return "\n".join(part["text"] for part in item["input"] if part["type"] == "text")


def acknowledge(server, coordinator, children, queue_id, saved_receipts):
    saved = next((row for row in saved_receipts if row["id"] == queue_id), None)
    if not saved or saved["thread"] != coordinator or not saved["text"].startswith(HEADER + "\n"):
        raise RuntimeError("结案需要原样保存的总控项目回执。")
    source = saved["text"].splitlines()[1].removeprefix("来源会话 ")
    require_route(source, coordinator, coordinator, children)
    for item in server.queued(coordinator):
        if item["id"] != queue_id:
            continue
        if item_text(item) != saved["text"]:
            raise RuntimeError("排队内容已变化，请按最新内容重新核对。")
        result = server.call("thread/queue/delete", {"threadId": coordinator, "queuedSubmissionId": queue_id})
        if not result["deleted"]:
            raise RuntimeError("Codex 未确认该回执已从队列移除。")
        return "applied"
    return "already-consumed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    send = commands.add_parser("enqueue")
    send.add_argument("source", metavar="SOURCE_THREAD")
    send.add_argument("target", metavar="TARGET_THREAD")
    send.add_argument("message", type=Path)
    sync = commands.add_parser("sync")
    sync.add_argument("message", type=Path)
    listing = commands.add_parser("list")
    listing.add_argument("target")
    listing.add_argument("--include-text", action="store_true")
    ack = commands.add_parser("ack")
    ack.add_argument("queue_id")
    ack.add_argument("saved_receipts", type=Path)
    args = parser.parse_args()
    coordinator, children = routes()
    if args.operation == "enqueue":
        require_route(args.source, args.target, coordinator, children)
    if args.operation == "list" and args.target not in {coordinator, *children}:
        parser.error("队列目标不在本项目的本机配对中。")
    with AppServer() as server:
        if args.operation == "ack":
            saved = (json.loads(line) for line in args.saved_receipts.read_text().splitlines())
            emit({"id": args.queue_id, "status": acknowledge(server, coordinator, children, args.queue_id, saved)})
            return
        if args.operation == "list":
            for item in server.queued(args.target):
                text = item_text(item)
                if text.startswith(HEADER + "\n"):
                    data = {"thread": args.target, "id": item["id"], "source": text.splitlines()[1]}
                    if args.include_text:
                        data["text"] = text
                    emit(data)
            return
        body = args.message.read_text().strip()
        if not body:
            parser.error("消息正文为空。")
        if args.operation == "enqueue":
            emit(server.enqueue(args.source, args.target, body, visible_reply=args.source == coordinator))
            return
        failed = False
        for target, file in children.items():
            try:
                emit(server.enqueue(coordinator, target, f"适用文件 `{file}`。\n\n{body}", visible_reply=True))
            except RuntimeError as error:
                archived = "is archived" in str(error)
                emit({"thread": target, "file": file, "status": "archived" if archived else "failed", "error": str(error)})
                failed = failed or not archived
        if failed:
            sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        sys.exit(str(error))
