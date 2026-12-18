#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 - "$@" <<'PY'
import json
import sys
from pathlib import Path
entry = Path('SKILL.md').read_text(encoding='utf-8')
assert 'install-scope: project' in entry.split('---', 2)[1].splitlines()
assert not any(word in entry.lower() for word in ('multica', 'backlog', 'workflow', 'issue', '$feipi-'))
cases = json.loads(Path('evals/cases.json').read_text(encoding='utf-8'))
assert cases['skill'] == Path.cwd().name
assert {c['id'] for c in cases['cases']} >= {'tentative', 'change', 'show', 'wait', 'revise'}
assert all(c['prompt'] and c['expected'] and c['forbidden'] for c in cases['cases'])
if len(sys.argv) > 1:
    source = Path.cwd()
    sys.path.insert(0, str(source.parents[2] / 'components/multica/runtime'))
    from lib.skills import check_scope_release
    check_scope_release(source, sys.argv[1])
PY
