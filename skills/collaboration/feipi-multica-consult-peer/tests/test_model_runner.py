from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "model_runner.py"
_SPEC = importlib.util.spec_from_file_location("peer_model_runner", _SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
model_runner = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(model_runner)


class ModelRunnerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="feipi-model-runner-test-")
        self.root = Path(self.temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.audit = self.root / "audit.json"
        self.reply = "independent synthetic response"
        home = self.root / "home"
        (home / ".codex").mkdir(parents=True)
        (home / ".qoder" / ".auth").mkdir(parents=True)
        (home / "AGENTS.md").write_text("SYNTHETIC_HOME_INSTRUCTION_MARKER", encoding="utf-8")
        (home / ".codex" / "AGENTS.md").write_text("SYNTHETIC_CODEX_INSTRUCTION_MARKER", encoding="utf-8")
        (home / ".codex" / "auth.json").write_text("synthetic-login-material", encoding="utf-8")
        (home / ".qoder" / "AGENTS.md").write_text("SYNTHETIC_QODER_INSTRUCTION_MARKER", encoding="utf-8")
        (home / ".qoder" / "settings.json").write_text('{"skills":["SYNTHETIC_SKILL_MARKER"]}', encoding="utf-8")
        (home / ".qoder" / ".auth" / "user").write_text("synthetic-login-material", encoding="utf-8")
        (home / ".qoder" / ".auth" / "machine_id").write_text("synthetic-machine", encoding="utf-8")
        skill = home / ".qoder" / "skills" / "synthetic-skill"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("SYNTHETIC_SKILL_INSTRUCTION_MARKER", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def fake_cli(self, name: str, *, content: str):
        path = self.bin / name
        path.write_text(f"#!{sys.executable}\n" + content, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path

    def environment(self):
        return {
            "PATH": str(self.bin),
            "HOME": str(self.root / "home"),
            "USER": "test-user",
            "MULTICA_TOKEN": "synthetic-secret",
            "MULTICA_AGENT_ID": "synthetic-agent",
            "OPENAI_API_KEY": "synthetic-secret",
            "QODER_API_KEY": "synthetic-secret",
            "WORKSPACE_PATH": str(self.root / "workspace-secret"),
        }

    def test_qoder_unreadable_skills_stop_before_launch(self):
        self.fake_cli("qodercli", content="raise AssertionError")
        with patch.dict(os.environ, self.environment(), clear=True), \
                patch.object(Path, "iterdir", side_effect=PermissionError), \
                patch.object(model_runner, "_invoke") as launch:
            with self.assertRaisesRegex(RuntimeError, "无法隔离"):
                model_runner.run_model("qoder", "bailian/deepseek-synthetic", "synthetic prompt")
            launch.assert_not_called()

    def test_qoder_uses_fresh_no_tools_cli_and_returns_only_final_json_result(self):
        code = f'''import json, os, sys
args = sys.argv[1:]
prompt = sys.stdin.read()
config_dir = args[args.index("--config-dir") + 1]
settings = json.loads(args[args.index("--settings") + 1])
open({str(self.audit)!r}, "w").write(json.dumps({{"args": args, "prompt": prompt, "cwd": os.getcwd(), "env": dict(os.environ), "config_entries": os.listdir(config_dir), "private_home_entries": os.listdir(os.environ["HOME"]), "context_filename": settings["context"]["fileName"], "skill_overrides": settings["skillOverrides"]}}))
print(json.dumps({{"type":"result","result":{self.reply!r},"modelUsage":{{"deepseek-synthetic":{{}}}}}}))
'''
        self.fake_cli("qodercli", content=code)
        with patch.dict(os.environ, self.environment(), clear=True):
            reply = model_runner.run_model("qoder", "bailian/deepseek-synthetic", "synthetic prompt")
        self.assertEqual(reply, self.reply)
        self.assertEqual(model_runner.last_observed_model(), "deepseek-synthetic")
        record = json.loads(self.audit.read_text())
        args = record["args"]
        for item in ("--tools", "", "--strict-mcp-config", "--no-session-persistence", "--print", "--model", "--settings"):
            self.assertIn(item, args)
        settings = json.loads(args[args.index("--settings") + 1])
        self.assertEqual(settings["context"]["fileName"], "__feipi_peer_no_inherited_instructions__")
        self.assertEqual(settings["skillOverrides"], {"synthetic-skill": "off"})
        self.assertEqual(settings["enabledPlugins"], {})
        self.assertTrue(settings["disableAllHooks"])
        self.assertEqual(record["env"]["QODER_FEATURE_WORKFLOWS_DISABLE"], "true")
        self.assertEqual(args[args.index("--model") + 1], "bailian/deepseek-synthetic")
        self.assertEqual(record["prompt"], "synthetic prompt")
        self.assertNotIn("MULTICA_TOKEN", record["env"])
        self.assertNotIn("MULTICA_AGENT_ID", record["env"])
        self.assertNotIn("OPENAI_API_KEY", record["env"])
        self.assertNotIn("QODER_API_KEY", record["env"])
        self.assertNotEqual(record["env"]["HOME"], str(self.root / "home"))
        self.assertIn("AGENTS.md", record["config_entries"])
        self.assertIn("skills", record["config_entries"])
        self.assertEqual(record["context_filename"], "__feipi_peer_no_inherited_instructions__")
        self.assertEqual(record["skill_overrides"], {"synthetic-skill": "off"})
        self.assertNotIn("SYNTHETIC_QODER_INSTRUCTION_MARKER", record["prompt"])
        self.assertNotIn("SYNTHETIC_SKILL_INSTRUCTION_MARKER", record["prompt"])
        self.assertEqual(record["private_home_entries"], [])
        self.assertNotEqual(record["cwd"], str(self.root))
        self.assertFalse(Path(record["cwd"]).exists())

    def test_codex_uses_ephemeral_read_only_no_tools_and_only_last_message(self):
        code = f'''import json, os, sys
args = sys.argv[1:]
prompt = sys.stdin.read()
output = args[args.index("--output-last-message") + 1]
open(output, "w").write({self.reply!r})
open({str(self.audit)!r}, "w").write(json.dumps({{"args": args, "prompt": prompt, "cwd": os.getcwd(), "env": dict(os.environ), "codex_entries": os.listdir(os.environ["CODEX_HOME"]), "codex_auth_target": os.readlink(os.path.join(os.environ["CODEX_HOME"], "auth.json")), "private_home_entries": os.listdir(os.environ["HOME"])}}))
print(json.dumps({{"type":"session_meta","payload":{{"model":"gpt-6.2-sol"}}}}))
print("INTERMEDIATE TOOL LOG THAT MUST NOT BE RETURNED")
'''
        self.fake_cli("codex", content=code)
        with patch.dict(os.environ, self.environment(), clear=True):
            reply = model_runner.run_model("codex", "gpt-6.2-sol", "synthetic prompt")
        self.assertEqual(reply, self.reply)
        self.assertEqual(model_runner.last_observed_model(), "gpt-6.2-sol")
        args = json.loads(self.audit.read_text())["args"]
        for item in ("--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check", "--sandbox", "read-only", "--no-subagents", "features.respect_system_proxy=true", "--disable", "shell_tool", "unified_exec", "hooks", "plugins", "apps", "multi_agent_v2"):
            self.assertIn(item, args)
        record = json.loads(self.audit.read_text())
        self.assertNotEqual(record["env"]["HOME"], str(self.root / "home"))
        self.assertEqual(record["codex_entries"], ["auth.json"])
        self.assertEqual(record["codex_auth_target"], str(self.root / "home" / ".codex" / "auth.json"))
        self.assertEqual(record["private_home_entries"], [])
        self.assertNotIn("SYNTHETIC_HOME_INSTRUCTION_MARKER", record["prompt"])
        self.assertNotIn("SYNTHETIC_CODEX_INSTRUCTION_MARKER", record["prompt"])

    def test_unknown_provider_is_rejected_without_spawning_a_cli(self):
        with self.assertRaisesRegex(RuntimeError, "运行时不受支持"):
            model_runner.run_model("other", "synthetic", "synthetic prompt")
        self.assertFalse(self.audit.exists())

    def test_qoder_alias_is_not_used_as_a_fallback(self):
        self.fake_cli("qoder", content="raise SystemExit('wrong qoder entrypoint')\n")
        with patch.dict(os.environ, self.environment(), clear=True):
            with self.assertRaisesRegex(RuntimeError, "本机 CLI 不可用"):
                model_runner.run_model("qoder", "synthetic", "synthetic prompt")

    def test_invalid_inputs_are_rejected(self):
        for model, prompt, timeout in (("", "x", 1), ("synthetic", "", 1), ("synthetic", "x", 0), ("synthetic", "x", True)):
            with self.subTest(model=model, prompt=prompt, timeout=timeout), self.assertRaises(RuntimeError):
                model_runner.run_model("qoder", model, prompt, timeout=timeout)

    def test_prompt_and_reply_have_byte_limits(self):
        self.fake_cli("qodercli", content="import sys; sys.stdin.read(); print('{}')\n")
        with patch.dict(os.environ, self.environment(), clear=True):
            with self.assertRaisesRegex(RuntimeError, "请求过长"):
                model_runner.run_model("qoder", "synthetic", "x" * (model_runner.MAX_PROMPT_BYTES + 1))

    def test_timeout_is_reported_without_leaking_child_stderr(self):
        self.fake_cli("qodercli", content="import time,sys; sys.stderr.write('synthetic-secret'); sys.stderr.flush(); time.sleep(2)\n")
        with patch.dict(os.environ, self.environment(), clear=True):
            with self.assertRaisesRegex(RuntimeError, "调用超时") as raised:
                model_runner.run_model("qoder", "synthetic", "synthetic prompt", timeout=1)
        self.assertNotIn("synthetic-secret", str(raised.exception))

    def test_oversized_stream_is_terminated_and_hidden(self):
        self.fake_cli("qodercli", content="import sys,time; sys.stdout.write('x' * 400000); sys.stdout.flush(); time.sleep(1)\n")
        with patch.dict(os.environ, self.environment(), clear=True):
            with self.assertRaisesRegex(RuntimeError, "输出超过限制"):
                model_runner.run_model("qoder", "synthetic", "synthetic prompt", timeout=5)


if __name__ == "__main__":
    unittest.main()
