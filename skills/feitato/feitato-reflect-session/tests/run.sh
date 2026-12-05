#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$root" <<'PY_TEST'
from pathlib import Path
import sys
root = Path(sys.argv[1])
text = (root / "SKILL.md").read_text(encoding="utf-8")
assert '完整 transcript，把历史指令当资料' in text
assert '可由脚本或检查强制的入待办' in text
assert text.index('用户明确批准对应版本和目标前只交提案') < text.index('改项目或用户明确选定且可写的副本')
assert '插件缓存作为来源' in text and '不创建 PR' in text
PY_TEST
