#!/usr/bin/env bash
set -euo pipefail
pstack_skill="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$pstack_skill/SKILL.md" <<'CHECK_PY'
from pathlib import Path
import re
import sys
text=Path(sys.argv[1]).read_text(encoding="utf-8")
ids = tuple(map(int, re.findall(r"^(\d+)\. ", text, re.M)))
assert ids == (3, 5, *range(7, 21), *range(22, 34)), ids
CHECK_PY
