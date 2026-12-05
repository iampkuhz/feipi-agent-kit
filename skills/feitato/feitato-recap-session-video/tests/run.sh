#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$root" <<'PY_TEST'
from pathlib import Path
import sys
root = Path(sys.argv[1])
text = (root / "SKILL.md").read_text(encoding="utf-8")
intro, render = text.split('## 幻灯片与字幕', 1)
assert '$feitato-recap-session`' in intro and '最近的本人用户消息' in intro
assert '渲染失败时一句说明，接着只给待决定事项' in intro and '仓库外获准目录' in intro
assert '固定高度底栏' in render and '新增文字每三个英文词一秒' in render
assert '按视频帧匹配每页画面量停留' in render and '扣掉转场' in render
PY_TEST
