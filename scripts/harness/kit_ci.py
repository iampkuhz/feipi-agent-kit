"""Kit 本地和 Actions 共用的检查入口。"""
import json
import os
from pathlib import Path
import subprocess
import sys

from multica_tests import GROUPS

ROOT = Path(__file__).resolve().parents[2]
OPERATIONS = 'skills/collaboration/feipi-multica-operations'
COMPONENTS = tuple(f'multica-{i}' for i in range(1, GROUPS + 1))
CHECKS = {
    'governance': ['python3 -m unittest discover -s tests/workbench -p test_kit_ci.py',
                   'python3 -m unittest discover -s tests/workbench -p test_kit_runner.py',
                   'bash scripts/harness/doctor.sh'],
    'mac': ['bash components/mac/bootstrap/test.sh',
            'python3 -m unittest discover -s tests/workbench -p test_zsh.py',
            'python3 -m unittest discover -s tests/workbench -p test_env_history.py',
            'python3 -m unittest discover -s tests/workbench -p test_startup.py',
            'python3 -m unittest discover -s tests -p test_service_bootstrap.py',
            'bash components/openclaw/tests/run.sh'],
    'linux': ['python3 components/linux/tests/verify.py',
              'python3 -m unittest discover -s tests/workbench -p test_zsh.py',
              'bash skills/life/feipi-baidupan-retrieve-files/tests/run.sh',
              'python3 -m unittest discover -s tests/workbench -p test_local_cli.py'],
    'openclaw': ['bash components/openclaw/tests/test-bootstrap.sh'],
    'reading': ['bash skills/content/feipi-reading-create-bilingual-html/tests/run.sh'],
    'video': ['python3 -m unittest discover -s skills/media/video/feipi-video-read-url/tests -p test_reliability.py',
              'python3 skills/media/video/feipi-video-read-url/tests/test_opencli.py',
              'bash skills/media/notes/feipi-xiaohongshu-read-note/tests/run.sh'],
    'feitato': ['python3 -m unittest discover -s tests/workbench -p test_feitato.py'],
    'operations': [f'bash {OPERATIONS}/tests/run.sh --skill-only',
                   'bash skills/collaboration/feipi-multica-consult-peer/tests/run.sh'],
    'gate': ['python3 -m unittest discover -s tests/workbench -p test_agent_config.py',
             'python3 -m unittest discover -s tests/workbench -p test_local_gate.py'],
    'project': ['./workbench project init .', './workbench project doctor .', './workbench install feitato .',
                './workbench doctor feitato .', './workbench session review .', 'git diff --exit-code -- .codex'],
    **{name: [f'python3 scripts/harness/multica_tests.py {i}'] for i, name in enumerate(COMPONENTS, 1)},
}



MULTICA = {'operations', *COMPONENTS}
# 只列出消费者已核实的范围。公共框架和未登记的新路径走全量。
SCOPES = {
    'components/mac/': {'mac'},
    'tests/workbench/test_zsh.py': {'mac', 'linux'},
    'tests/workbench/test_env_history.py': {'mac'},
    'tests/workbench/test_startup.py': {'mac'},
    'tests/test_service_bootstrap.py': {'mac'},
    'components/linux/': {'linux'},
    'skills/life/': {'linux'},
    'scripts/workbench/local_cli.py': {'linux'},
    'scripts/workbench/bdpan.py': {'linux'},
    'tests/workbench/test_local_cli.py': {'linux'},
    'tests/workbench/test_linux.py': {'linux'},
    'tests/workbench/test_workbench.py': {'linux'},
    'components/multica/': MULTICA,
    'skills/collaboration/feipi-multica-consult-peer/': MULTICA,
    'skills/collaboration/feipi-multica-operations/': MULTICA,
    'skills/collaboration/feipi-multica-manage-requirements/': MULTICA,
    'skills/collaboration/feipi-requirements-define-scope/': MULTICA,
    'components/openclaw/': {'openclaw', 'mac'},
    'skills/content/feipi-reading-create-bilingual-html/': {'reading'},
    'skills/media/notes/feipi-xiaohongshu-read-note/': {'video', 'openclaw', *COMPONENTS},
    'skills/media/video/feipi-video-read-url/': {'video', 'openclaw', *COMPONENTS},
    'tests/workbench/test_feitato.py': {'feitato', 'project'},
    'tests/workbench/test_agent_config.py': {'gate', 'project'},
    'tests/workbench/test_local_gate.py': {'gate'},
    'docs/multica-project-skill.md': MULTICA,
    'docs/setup-new-mac.md': {'project'},
    'README.md': {'project'},
    'CHANGELOG.md': set(),
}


def select(paths):
    selected = {'governance'}
    if not paths:
        return list(CHECKS)
    for path in paths:
        if path == 'components/multica/runtime/config/workspace-skills.json':
            return list(CHECKS)
        matches = [checks for scope, checks in SCOPES.items()
                   if (path.startswith(scope) if scope.endswith('/') else path == scope)]
        if not matches:
            return list(CHECKS)
        selected.update(*matches)
    if not selected <= CHECKS.keys():
        raise ValueError('影响范围引用了不存在的检查')
    return [key for key in CHECKS if key in selected]


def changed_paths(event, base, head):
    if event != 'pull_request' or not base or not head:
        return []
    try:
        # 比较本次试合并和它的第一父提交。禁用重命名检测以同时覆盖新旧路径。
        parents = subprocess.check_output(['git', 'show', '-s', '--format=%P', 'HEAD'], cwd=ROOT)
        if parents.decode().split() != [base, head]:
            return []
        paths = subprocess.check_output(['git', 'diff', '--no-renames', '--name-only', '-z',
                                         'HEAD^1', 'HEAD', '--'], cwd=ROOT)
        return paths.decode().rstrip('\0').split('\0') if paths else []
    except (OSError, subprocess.CalledProcessError, UnicodeError):
        return []


def run(check):
    for command in CHECKS[check]:
        print(command, flush=True)
        stdout = subprocess.DEVNULL if command.startswith('./workbench session review ') else None
        subprocess.run(command.split(), cwd=ROOT, check=True, stdout=stdout)


if __name__ == '__main__':
    if sys.argv[1:] == ['plan']:
        paths = changed_paths(os.getenv('GITHUB_EVENT_NAME'), os.getenv('BASE_SHA'), os.getenv('HEAD_SHA'))
        checks = select(paths)
        print(f'变更路径 {len(paths)} 项，执行 {", ".join(checks)}', file=sys.stderr)
        print('checks=' + json.dumps(checks))
    else:
        run(sys.argv[1])
