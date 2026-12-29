#!/usr/bin/env bash
set -euo pipefail
pstack_skill="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$pstack_skill/SKILL.md" <<'CHECK_PY'
from pathlib import Path
import sys
text=Path(sys.argv[1]).read_text(encoding="utf-8")
guide = Path(sys.argv[1]).parent / 'line-editing/guide.md'
assert guide.is_file() and guide.stat().st_size
assert 'line-editing/guide.md' in text
for mode in ('教程', '操作指南', '参考', '解释'):
    assert f'**{mode}**' in text
CHECK_PY
