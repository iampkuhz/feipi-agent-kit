#!/usr/bin/env bash
set -euo pipefail
pstack_skill="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$pstack_skill/SKILL.md" <<'CHECK_PY'
from pathlib import Path
import re
import sys
text=Path(sys.argv[1]).read_text(encoding="utf-8")
assert "disable-model-invocation: true" in text
assert re.findall(r"^## ([A-F]) ", text, re.M) == list("ABCDEF")
assert "3–6" in text and "只读评委" in text
CHECK_PY
