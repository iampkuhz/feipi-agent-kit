"""Offline surrogate for the Codex audit protocol in installer tests."""


def write_codex_fixture(bindir):
    codex = bindir/'codex'
    codex.write_text('''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
if os.environ.get("FEITATO_AUDIT_RESULT") == "fail":
    raise SystemExit(7)
result = Path(sys.argv[sys.argv.index("--output-last-message") + 1])
entry = ".agents/skills/feitato-review-instructions/SKILL.md"
print(json.dumps({"type": "item.completed", "item": {
    "type": "command_execution", "exit_code": 0,
    "command": "cat " + entry, "aggregated_output": Path(entry).read_text()}}))
result.write_text(json.dumps({"status": "verified", "loaded_skill": entry, "issues": []}))
''')
    codex.chmod(0o755)
