#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$root" <<'PY_TEST'
from pathlib import Path
import sys
root = Path(sys.argv[1])
text = (root / "SKILL.md").read_text(encoding="utf-8")
assert '确认目标宿主、项目及配置作用域' in text
assert '静态目录仅作线索' in text and '不能填未经核实的真实型号' in text
assert '降零、一、两档' in text and '同家族已核的最佳不超档' in text
assert text.index('先展示每个生效角色') < text.index('用户确认实际表格及目标后再校验全表')
PY_TEST
