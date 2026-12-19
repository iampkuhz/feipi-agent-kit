"""Kit 本地和 Actions 共用的检查入口。"""
import json
from pathlib import Path
import subprocess
import sys

from multica_tests import GROUPS

ROOT = Path(__file__).resolve().parents[2]
OPERATIONS = 'skills/collaboration/feipi-multica-operations'
COMPONENTS = tuple(f'multica-{i}' for i in range(1, GROUPS + 1))
CHECKS = {
    'governance': ['python3 -m unittest discover -s tests/workbench -p test_kit_ci.py',
                   'bash scripts/harness/doctor.sh'],
    'openclaw': ['bash components/openclaw/tests/test-bootstrap.sh'],
    'reading': ['bash skills/content/feipi-reading-create-bilingual-html/tests/run.sh'],
    'video': ['python3 -m unittest discover -s skills/media/video/feipi-video-read-url/tests -p test_reliability.py'],
    'feitato': ['python3 -m unittest discover -s tests/workbench -p test_feitato.py'],
    'operations': [f'bash {OPERATIONS}/tests/run.sh --skill-only'],
    'gate': ['python3 -m unittest discover -s tests/workbench -p test_agent_config.py',
             'python3 -m unittest discover -s tests/workbench -p test_local_gate.py'],
    'project': ['./workbench project init .', './workbench project doctor .', './workbench install feitato .',
                './workbench doctor feitato .', './workbench session review .', 'git diff --exit-code -- .codex'],
    **{name: [f'python3 scripts/harness/multica_tests.py {i}'] for i, name in enumerate(COMPONENTS, 1)},
}


def run(check):
    for command in CHECKS[check]:
        print(command, flush=True)
        stdout = subprocess.DEVNULL if command.startswith('./workbench session review ') else None
        subprocess.run(command.split(), cwd=ROOT, check=True, stdout=stdout)


if __name__ == '__main__':
    if sys.argv[1:] == ['plan']:
        print('checks=' + json.dumps(list(CHECKS)))
    else:
        run(sys.argv[1])
