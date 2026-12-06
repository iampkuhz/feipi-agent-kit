#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 "$SCRIPT_DIR/test_note.py"
if command -v node >/dev/null 2>&1; then
    node --test "$SCRIPT_DIR/test_visible_note.mjs"
else
    echo "跳过浏览器取证函数测试：未安装 Node.js" >&2
fi
