#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$root" <<'PY_TEST'
from pathlib import Path
import sys
root = Path(sys.argv[1])
text = (root / "SKILL.md").read_text(encoding="utf-8")
assert '能分辨的现象' in text and '8 至 12 个术语' in text
assert '类比断点' in text and '确认它真在该义项使用术语' in text
assert text.index('查不到就删') < text.index('最后用已核实的术语重写原描述')
PY_TEST
