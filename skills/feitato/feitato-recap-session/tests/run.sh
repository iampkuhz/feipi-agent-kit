#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$root" <<'PY_TEST'
from pathlib import Path
import sys
root = Path(sys.argv[1])
text = (root / "SKILL.md").read_text(encoding="utf-8")
facts, delivery = text.split('## 输出', 1)
assert '最近一条本人用户消息作锚点' in facts and '子 Agent 的回执都不是锚点' in facts
assert '锚点前仍未解决、确须用户' in facts and '禁止转往其他会话' in facts
assert '自己还能推进什么' in delivery and '不能用数量或链接代替' in delivery
PY_TEST
