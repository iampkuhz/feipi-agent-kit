"""让 Workbench 测试在本进程内使用 Multica 管理 API 夹具。"""
import io
import json
import os
from pathlib import Path
import sys

RUNTIME = '00000000-0000-4000-8003-000000000001'
REQUEST = 'f21858a471505b69e87e21501d7db50c'


class FixtureResponse(io.BytesIO):
    status = 200


class FixtureOpener:
    def open(self, request, timeout):
        url = urlsplit(request.full_url)
        path = Path(os.environ['MULTICA_FIXTURE'])
        state = json.loads(path.read_text())
        method = request.get_method()
        if 'admin_requests' in state:
            state['admin_requests'].append([method, url.path])
            path.write_text(json.dumps(state), encoding='utf-8')
        assert url.scheme == 'https' and url.hostname == state.get('expected_host', 'multica.invalid')
        workspace = state.get('expected_workspace', '00000000-0000-4000-8000-000000000001')
        assert request.get_header('X-workspace-id') == workspace
        runtime = state.get('expected_runtime', RUNTIME)
        runtime_tokens = state.get('expected_runtime_tokens', {})
        if runtime_tokens:
            runtime = json.loads(request.data)['runtime_id'] if method == 'PUT' else url.path.split('/')[3]
        token = runtime_tokens[runtime] if runtime_tokens else state.get('expected_token', 'test-admin')
        assert request.get_header('Authorization') == 'Bearer ' + token
        endpoint = f'/api/runtimes/{runtime}/local-skills'
        if method == 'POST' and url.path == endpoint:
            if agent_id := state.get('change_agent_during_inventory'):
                state['agents'][agent_id]['updated_at'] = '清单查询期间更新'
                path.write_text(json.dumps(state), encoding='utf-8')
            result = {'id': REQUEST, 'runtime_id': runtime, 'status': 'pending'}
        elif method == 'GET' and url.path == f'{endpoint}/{REQUEST}':
            result = {'id': REQUEST, 'runtime_id': runtime,
                      'status': 'failed' if state.get('fail_inventory') else 'completed',
                      'supported': True, 'skills': state['runtime_skills']}
        elif method == 'PUT' and url.path.endswith('/runtime-skills/enabled'):
            agent_id = url.path.split('/')[3]
            item = json.loads(request.data)
            assert item['runtime_id'] == runtime
            agent = state['agents'][agent_id]
            assert agent['runtime_id'] == runtime
            stored = agent.setdefault('disabled_runtime_skills', [])
            enabled = item.pop('enabled')
            item['provider'] = 'codex'
            identity = ('runtime_id', 'provider', 'root', 'key', 'plugin')
            stored[:] = [row for row in stored if any(row[key] != item[key] for key in identity)]
            if not enabled:
                stored.append(item)
            state['writes'].append(['enable-skill' if enabled else 'disable-skill', agent_id, item['key']])
            path.write_text(json.dumps(state), encoding='utf-8')
            response = FixtureResponse()
            response.status = 204
            return response
        else:
            raise AssertionError((method, url.path))
        return FixtureResponse(json.dumps(result).encode())


# 模拟 CLI 只访问本轮夹具文件。仅宿主进程需要安装管理 API 替身。
if os.environ.get('MULTICA_FIXTURE_API') == '1' and Path(sys.argv[0]).name not in ('multica', 'gh'):
    from urllib.parse import urlsplit
    import urllib.request

    urllib.request.build_opener = lambda *handlers: FixtureOpener()
    if os.environ.get('MULTICA_FIXTURE_TTY') == '1':
        sys.stdout.isatty = lambda: True
