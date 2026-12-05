#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$root" <<'PY_TEST'
from pathlib import Path
import sys
root = Path(sys.argv[1])
text = (root / "SKILL.md").read_text(encoding="utf-8")
assert '最原始的可读材料、具体方法和可独立验证的结果' in text
assert '只重写请求' in text and '可逆原型' in text
assert '产品和偏好选项留给用户' in text and '保留原任务范围、权限' in text
PY_TEST
