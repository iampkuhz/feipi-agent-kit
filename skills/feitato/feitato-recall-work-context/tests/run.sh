#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$root" <<'PY_TEST'
from pathlib import Path
import sys
root = Path(sys.argv[1])
text = (root / "SKILL.md").read_text(encoding="utf-8")
assert '$feitato-mode' in text and '「接续旧任务」' in text
assert '$feitato-capture-working-style' in text
assert '最近七天' in text and '仅用获准历史和工具' in text
assert text.index('核现在还在发生什么') < text.index('不把聊天旧结论当现状')
assert '证据不足标待核' in text and '一个具体下一步' in text
PY_TEST
