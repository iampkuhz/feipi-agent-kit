#!/usr/bin/env bash
set -euo pipefail
pstack_skill="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$pstack_skill/SKILL.md" <<'CHECK_PY'
from pathlib import Path
import re
import sys
text=Path(sys.argv[1]).read_text(encoding="utf-8")
assert "disable-model-invocation: true" in text
assert "$feitato-compare-candidates" in text
assert "两种" in text and "唯一" in text
CHECK_PY
