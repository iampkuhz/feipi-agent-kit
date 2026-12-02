from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from codex_review_queue import AppServer, VISIBLE_REPLY, main


COORDINATOR = "coordinator"
FILE_THREAD = "file-thread"
FILE = "playbooks/autopilot-full.md"
BODY = "五份待审稿已登记，供查阅。"


class ReviewQueueTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.message = Path(directory.name) / "message.md"
        self.message.write_text(BODY, encoding="utf-8")
        self.server = AppServer()

    def send(self, *args):
        with (
            patch.object(sys, "argv", ["queue", *args, str(self.message)]),
            patch("codex_review_queue.routes", return_value=(COORDINATOR, {FILE_THREAD: FILE})),
            patch.object(AppServer, "__enter__", return_value=self.server),
            patch.object(AppServer, "__exit__"),
            patch.object(self.server, "queued", return_value=[]),
            patch.object(self.server, "call", return_value={"queuedSubmission": {"id": "queued"}}) as call,
            patch("codex_review_queue.emit"),
        ):
            main()
        call.assert_called_once()
        method, payload = call.call_args.args
        self.assertEqual(method, "thread/queue/add")
        return payload

    def test_coordinator_notification_requests_visible_reply_with_original_message_key(self):
        payload = self.send("enqueue", COORDINATOR, FILE_THREAD)
        old_key = str(uuid5(NAMESPACE_URL, f"pstack:{COORDINATOR}:{FILE_THREAD}:{BODY}"))
        self.assertEqual(payload["threadId"], FILE_THREAD)
        self.assertEqual(payload["clientUserMessageId"], old_key)
        self.assertTrue(payload["input"][0]["text"].endswith(f"{BODY}\n\n{VISIBLE_REPLY}"))

    def test_sync_also_requests_visible_reply(self):
        payload = self.send("sync")
        self.assertTrue(payload["input"][0]["text"].endswith(f"适用文件 `{FILE}`。\n\n{BODY}\n\n{VISIBLE_REPLY}"))

    def test_file_replies_to_coordinator_preserve_original_text(self):
        payload = self.send("enqueue", FILE_THREAD, COORDINATOR)
        self.assertEqual(payload["threadId"], COORDINATOR)
        self.assertTrue(payload["input"][0]["text"].endswith(BODY))
        self.assertNotIn(VISIBLE_REPLY, payload["input"][0]["text"])
