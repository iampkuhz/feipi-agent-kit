#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 - <<'PY'
import json
import re
from pathlib import Path
entry = Path('SKILL.md').read_text(encoding='utf-8')
assert 'install-scope: project' in entry.split('---', 2)[1].splitlines()
calls = set(re.findall(r'\$(feipi-[a-z-]+)', entry))
assert calls == {'feipi-requirements-define-scope', 'feipi-multica-operations'}
assert 'multica issue ' not in entry
cases = json.loads(Path('evals/cases.json').read_text(encoding='utf-8'))
assert cases['skill'] == Path.cwd().name
assert {c['id'] for c in cases['cases']} >= {'discuss', 'mismatch', 'silent', 'handoff', 'running', 'manual',
    'standalone', 'release', 'legacy-release', 'general-release', 'ambiguous', 'failed-plan'}
assert all(c['prompt'] and c['expected'] and c['forbidden'] for c in cases['cases'])
PY
