"""手动联验已安装的 Multica CLI。仅使用环回服务、临时登录及合成任务。"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from uuid import UUID

WORKSPACE, PROJECT, AGENT, RUN = (str(UUID(int=i)) for i in range(1, 5))
SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/project.py'
TASK = dict(MULTICA_TOKEN='mat_synthetic', MULTICA_TASK_ID=RUN)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split('?')[0]
        valid = self.headers.get('Authorization') == 'Bearer ' + TASK['MULTICA_TOKEN']
        self.server.calls.append((path.split('/')[-2:], valid))
        row = None
        if path.split('/')[-2:] == ['workspaces', WORKSPACE]:
            row = dict(id=WORKSPACE, slug='test')
        if path.split('/')[-2:] == ['projects', PROJECT]:
            row = dict(id=PROJECT, workspace_id=WORKSPACE, title='test')
        self.send_response(200 if valid and row else 401)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(row).encode())


class NativeSession(unittest.TestCase):
    def test_cli_controls_identity(self):
        cli = shutil.which('multica')
        self.assertIsNotNone(cli, '请在 PATH 中提供支持任务文件的官方 CLI')
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server, TemporaryDirectory() as root:
            server.calls = []
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                self.exercise(server, root, cli)
            finally:
                server.shutdown()
                thread.join()

    def exercise(self, server, root, cli):
        url = 'http://127.0.0.1:' + str(server.server_port)
        base = dict(HOME=root, PATH=os.environ['PATH'], MULTICA_CLI_PATH=cli,
                    MULTICA_WORKSPACE_ID=WORKSPACE, MULTICA_AGENT_ID=AGENT, MULTICA_SERVER_URL=url)
        # 即使临时 HOME 有可用的个人配置，失败时也不能向服务发送个人请求。
        config = Path(root) / '.multica'
        config.mkdir()
        (config / 'config.json').write_text(json.dumps(
            dict(token='mul_local', server_url=url, workspace_id=WORKSPACE)))
        overlay = Path(root) / 'turn'
        command = [sys.executable, '-B', str(SCRIPT), 'context', '--project-id', PROJECT]
        for case, extra, valid in (
                ('direct', TASK, True), ('warm', {}, True), ('path', TASK, True),
                ('rotated', {'MULTICA_TOKEN': 'expired', 'MULTICA_TASK_ID': 'stale'}, True),
                ('idle', TASK, False), ('missing', {}, False), ('unanchored', {}, False),
                ('wrong_workspace', TASK, False), ('personal', {'MULTICA_TOKEN': 'mul_local'}, False)):
            with self.subTest(case=case):
                env = dict(base, **extra)
                if case == 'path':
                    del env['MULTICA_CLI_PATH']
                if case == 'unanchored':
                    del env['MULTICA_AGENT_ID']
                if case in ('warm', 'rotated', 'idle', 'unanchored'):
                    overlay.write_text(json.dumps(dict(active=case in ('warm', 'rotated'), env=TASK)))
                    overlay.chmod(0o600)
                    env['MULTICA_TASK_ENV_FILE'] = str(overlay)
                args = command + (['--workspace-id', AGENT] if case == 'wrong_workspace' else [])
                server.calls.clear()
                proc = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True, timeout=20)
                self.assertFalse(any(v in proc.stdout + proc.stderr
                                     for v in (TASK['MULTICA_TOKEN'], 'expired', 'mul_local')))
                self.assertEqual(proc.returncode == 0, valid)
                self.assertEqual(server.calls, [(['projects', PROJECT], True)] if valid else [])


if __name__ == '__main__':
    unittest.main()
