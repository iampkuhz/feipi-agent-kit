#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 - <<'PY'
import json
from pathlib import Path
entry = Path('SKILL.md').read_text(encoding='utf-8')
assert 'install-scope: project' in entry.split('---', 2)[1].splitlines()
assert not any(word in entry.lower() for word in ('multica', 'backlog', 'workflow', 'issue', '$feipi-'))
cases = json.loads(Path('evals/cases.json').read_text(encoding='utf-8'))
assert cases['skill'] == Path.cwd().name
assert {c['id'] for c in cases['cases']} >= {'tentative', 'change'}
assert all(c['prompt'] and c['expected'] and c['forbidden'] for c in cases['cases'])
PY
