#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$root" <<'PY_TEST'
from pathlib import Path
import sys
root = Path(sys.argv[1])
text = (root / "SKILL.md").read_text(encoding="utf-8")
reading, draft = text.split('## 提案与写入', 1)
assert '上次实际修改以后的新增证据' in reading
assert '两片相互支持的习惯' in reading and '没有历史权限时用本会话明确偏好' in reading
assert draft.index('明确要求生成文件') < draft.index('用户明确同意指定版本和目标后再写目标')
PY_TEST
