#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$root" <<'PY_TEST'
from pathlib import Path
import sys
root = Path(sys.argv[1])
text = (root / "SKILL.md").read_text(encoding="utf-8")
for filename, heading in [('prompting.md', '## 写请求'), ('recipes.md', '# 可发的示例')]:
    relative = 'references/' + filename
    assert relative in text and heading in (root / relative).read_text(encoding='utf-8')
assert '标为候选且待登记或发布' in text and '宿主能力未见入口' in text
assert '只读核路' in text and '$feitato-mode' in text
assert '$feitato-recap-session-video' in text and '$feitato-recap-session`' in text
PY_TEST
