#!/usr/bin/env bash
set -euo pipefail

TEST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 - "$TEST_DIR/../evals/cases.json" <<'PY'
import json
from pathlib import Path
import sys

cases = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["cases"]
ids = set()
for case in cases:
    if case["id"] in ids or not all(case[key] for key in ("prompt", "expected", "forbidden")):
        sys.exit("图片汉化评估用例缺少判定信息或 ID 重复")
    ids.add(case["id"])
if len(ids) < 2:
    sys.exit("缺少局部替换或图旁译注评估用例")
print("图片汉化评估用例可读取")
PY
