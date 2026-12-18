"""用独立的 launchd 标签和合成 CLI 核对跨进程交接，不连接 Cloud。"""
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
from time import monotonic, sleep
import unittest
from uuid import uuid4

SOURCE = Path(__file__).resolve().parents[1] / 'runtime/lib/collect.py'
PYTHON = '/usr/bin/python3'
DOMAIN = f'gui/{os.getuid()}'

FAKE = '''#!/usr/bin/python3 -IB
import sys, json
from pathlib import Path
base = Path(__file__).parent
j = json.loads((base/'ids').read_text())
w = base/'w'
a = sys.argv[2:-2]
if a[0] == 'get':
    out = dict(id=j['issue'],workspace_id=j['workspace'],project_id=j['project'],status='in_review',
               status_category='in_review',assignee_id=j['agent'],assignee_type='agent')
elif a[0] == 'runs':
    active = not (base/'exited').exists()
    out = [] if not active and '--active' in a else [dict(id=j['run'],agent_id=j['agent'],
                                                           status='running' if active else 'completed')]
elif a[1] == 'create':
    assert not w.exists()
    out = dict(id=j['rule'],agent_id=a[a.index('--agent-id')+1],parent_comment_id=None,
               workspace_id=j['workspace'],issue_id=a[2],source_task_id=j['run'],source_agent_id=j['agent'],
               revision=1,created_by=j['owner'],created_by_agent=True,enabled=True,fire_count=0,
               kind=a[a.index('--kind')+1],mode=a[a.index('--mode')+1],
               next_fire_at=a[a.index('--at')+1],instruction=a[a.index('--instruction')+1])
    w.write_text(json.dumps(out))
elif a[1] == 'list':
    out = [json.loads(w.read_text())] if w.exists() else []
else:
    assert a[2:] == [j['issue'], j['rule']]
    out = json.loads(w.read_text())
    if a[1] == 'trigger':
        (base/'triggered').touch(exist_ok=False)
        out.update(fire_count=1,enabled=False,last_task_id=j['task'])
        w.write_text(json.dumps(out))
print(json.dumps(out))
'''


@unittest.skipUnless(sys.platform == 'darwin', '实机测试需要 macOS 图形登录会话')
class TestMac(unittest.TestCase):
    def test_launch_exit_collect_and_wake(self):
        if subprocess.run(['launchctl', 'print', DOMAIN], capture_output=True).returncode:
            self.skipTest('没有图形登录会话')
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            ids = {k: str(uuid4()) for k in ('issue', 'workspace', 'project', 'rule', 'owner', 'run', 'task', 'agent')}
            label = 'local.test.collection.' + ids['rule']
            script = base / 'collect.py'
            script.write_text(SOURCE.read_text().replace('local.multica.collection', label))
            cli = base / 'fake'
            cli.write_text(FAKE)
            cli.chmod(0o700)
            (base / 'ids').write_text(json.dumps(ids))
            (base / 'queue').mkdir()
            (base / 'jobs').mkdir()
            (base / 'binding.json').write_text(json.dumps(dict(workspace=ids['workspace'], owner=ids['owner'],
                                                               cli=[str(cli)])))
            config = dict(Label=label, ProgramArguments=[PYTHON, '-IB', str(script), 'relay'],
                          QueueDirectories=[str(base / 'queue')], StandardErrorPath=str(base / 'err'))
            path = base / 'relay.plist'
            path.write_bytes(plistlib.dumps(config))
            subprocess.run(['launchctl', 'bootstrap', DOMAIN, str(path)], check=True)
            try:
                folder = base / 'jobs' / ids['run']
                command = ('import os, time, pathlib; time.sleep(2); '
                           'assert "MULTICA_TASK_ID" not in os.environ; '
                           'assert pathlib.Path("exited").exists()')
                args = [PYTHON, '-IB', str(script), 'start', '--workdir', str(base), '--timeout', '60',
                        '--issue', ids['issue'], '--', PYTHON, '-IB', '-c', command]
                result = subprocess.run(args, capture_output=True, timeout=20, env=dict(
                    MULTICA_TASK_ID=ids['run'], MULTICA_AGENT_ID=ids['agent'], MULTICA_CLI_PATH=str(cli),
                    MULTICA_WORKSPACE_ID=ids['workspace']))
                self.assertEqual(result.returncode, 0, result.stderr)
                (base / 'exited').touch()
                self.assertTrue((folder / 'started.json').exists())
                self.assertFalse((folder / 'result.json').exists())
                limit = monotonic() + 12
                while not (folder / 'delivery.json').exists() and monotonic() < limit:
                    sleep(.1)
                self.assertEqual(json.loads((folder / 'result.json').read_text())['state'], '正常退出')
                self.assertEqual(json.loads((folder / 'delivery.json').read_text())['task'], ids['task'])
                self.assertTrue((base / 'triggered').exists())
            finally:
                for name in (label, label + '.' + ids['run']):
                    subprocess.run(['launchctl', 'bootout', DOMAIN + '/' + name], capture_output=True)
