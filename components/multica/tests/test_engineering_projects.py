"""仅用合成的 Cloud、daemon 和打包结果核对工程项目。"""
from collections import Counter
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.cli import CommandError
from lib.config import agent_configs, workflow_config
from lib.projects import projects


class Client:
    def __init__(self, fixture):
        self.fixture = fixture
        self.workspace = fixture.workspace
        self.server = fixture.server
        self.config_path = fixture.config_path
        self.profile = 'default'
        self.connections = [SimpleNamespace(profile='default', daemon_id='d', runtime_ids={'local'})]

    def use_connection(self, connection):
        self.profile = connection.profile

    def __call__(self, *cmd):
        if self.profile != 'default':
            return self.fixture.read(self.profile, *cmd)
        return self.fixture.read(*cmd)


class EngineeringProjects(unittest.TestCase):
    workspace = 'ws'
    server = 'https://example.test'

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config_path = Path(temp.name) / 'config.json'
        self.roles = agent_configs('codex')
        self.spec = workflow_config(self.roles)
        self.seats = {}
        self.calls = Counter()
        self.client = Client(self)
        self.project = dict(id='p', workspace_id='ws', title='示例', workflow_id='f')
        self.flow = dict(deepcopy(self.spec), id='f', workspace_id='ws', is_default=False)
        self.runtime = dict(id='local', workspace_id='ws', status='online', provider='codex',
                            runtime_mode='local', daemon_id='d')
        self.other = dict(self.runtime, id='other', daemon_id='second')
        self.skill = dict(id='s', name='feitato-worker-contract', workspace_id='ws', updated_at='now')
        self.body = {'SKILL.md': '说明', 'agents/openai.yaml': 'version: 1'}
        self.receipt = dict(self.skill, content_hash=self.digest('SKILL.md'),
                            files=[dict(path='agents/openai.yaml', content_hash=self.digest('agents/openai.yaml'))])
        self.commands = {
            ('project', 'list'): [self.project], ('workflow', 'list'): [self.flow],
            ('issue-status', 'list'): [dict(name='Delivery', key='delivery', category='started')],
            ('runtime', 'list'): [self.runtime, self.other],
            ('daemon', 'status'): dict(status='running', daemon_id='d', cli_version='1', server_url=self.server,
                                        workspaces=[dict(id='ws', runtimes=['local'])]),
            ('project', 'resource', 'list', 'p'): [], ('skill', 'list'): [self.skill],
            ('skill', 'get', 's'): self.receipt,
        }
        for step in self.flow['steps']:
            if 'new_status' in step:
                step['status_key'] = step.pop('new_status')['key']
            if step.get('handler'):
                key = step['handler']['id']
                role = self.roles[key]
                role['workspace_skills'] = [self.skill['name']]
                step['handler']['id'] = 'id-' + key
                self.seats[key] = dict(id='id-' + key, workspace_id='ws', instructions=role['instructions'],
                                       runtime_bound=True, runtime_mode='local', visibility='private',
                                       permission_mode='private', skills=[dict(self.skill, enabled=True)])
        self.commands['agent', 'list'] = list(self.seats.values())
        self.route('local')
        self.enterContext(patch('lib.skills.stage_skill', return_value=self.body))

    def route(self, runtime):
        tag = sha256(runtime.encode()).hexdigest()[:10] if runtime != 'local' else ''
        key = self.spec['key'] + ('-device-' + tag if tag else '')
        self.flow['name'] = self.spec['name'] + (' · ' + tag if tag else '')
        self.flow['description'] = (f"[workbench workflow version: {self.spec['version']}]\n"
                                    f"[workbench workflow key: {key}]")
        for k, agent in self.seats.items():
            role = self.roles[k]
            alias = f'device-{tag}-{k}' if tag else k
            agent.update(name=role['name'] + (' · ' + tag if tag else ''), runtime_id=runtime,
                         max_concurrent_tasks=1 if tag else role['max_concurrent_tasks'],
                         description=f"[workbench agent key: {alias} version: {role['version']}]")

    def digest(self, path):
        return sha256(self.body[path].encode()).hexdigest()

    def read(self, *cmd):
        self.calls[cmd] += 1
        self.assertIn(cmd, self.commands, '禁止写入或读取未授权数据')
        if isinstance(self.commands[cmd], Exception):
            raise self.commands[cmd]
        return deepcopy(self.commands[cmd])

    def check(self, code, reason):
        with redirect_stdout(StringIO()) as out:
            actual = projects(self.client, SimpleNamespace(names=[], prepare=False), self.roles, self.spec,
                              {self.skill['name']: 1})
        text = out.getvalue()
        self.assertEqual(actual, code, text)
        self.assertIn(reason, text)
        self.assertNotIn('敏感', text)
        self.assertEqual(list(self.config_path.parent.iterdir()), [])
        return text

    def test_each_unbound_seat(self):
        for key, seat in self.seats.items():
            with self.subTest(key=key):
                seat.update(runtime_id='', runtime_bound=False)
                self.assertIn(self.roles[key]['name'], self.check(1, '未绑定'))
                seat.update(runtime_id='local', runtime_bound=True)

    def test_runtime_and_project(self):
        for row, updates, reason in (
            (self.seats['feitato-analyst'], dict(runtime_bound=False), '未绑定'),
            (self.seats['feitato-verifier'], dict(runtime_id=''), '未绑定'),
            (self.seats['feitato-coordinator'], dict(runtime_id='missing'), '不可见'),
            (self.runtime, dict(status='offline'), '离线'),
            (self.runtime, dict(provider='other'), '执行机'),
            (self.runtime, dict(daemon_id='wrong'), '设备'),
            (self.runtime, dict(metadata={'cli_version': '2'}), '版本'),
            (self.runtime, dict(workspace_id='wrong'), '无法核实'),
            (self.runtime, dict(status='unknown'), '状态未知'),
            (self.seats['feitato-implementer'], dict(runtime_id='other'), '设备'),
        ):
            with self.subTest(reason=reason), patch.dict(row, updates):
                self.check(1, reason)
        self.commands['project', 'resource', 'list', 'p'] = [
            dict(id='dir', workspace_id='ws', project_id='p', resource_type='local_directory',
                 resource_ref=dict(daemon_id='second', local_path='/sample'))]
        self.check(1, '设备')
        self.route('other')
        self.check(0, '一致')
        self.seats['feitato-analyst']['runtime_id'] = 'local'
        self.check(1, '设备')

    def test_resource_list_must_be_complete(self):
        cmd = ('project', 'resource', 'list', 'p')
        for malformed in ({}, '', None):
            with self.subTest(reply=malformed), patch.dict(self.commands, {cmd: malformed}):
                self.check(1, '无法核实项目资源')
        self.project['resource_count'] = 1
        self.check(1, '无法核实项目资源')
        repo = dict(id='repo', workspace_id='ws', project_id='p', resource_type='github_repo',
                    resource_ref=dict(url='https://example.test/example'))
        for invalid in (dict(repo, resource_type=None), dict(repo, resource_type='unknown'),
                        dict(repo, id=''), dict(repo, resource_ref={}), dict(repo, project_id='other')):
            with self.subTest(reply=invalid), patch.dict(self.commands, {cmd: [invalid]}):
                self.check(1, '无法核实项目资源')
        self.commands[cmd] = [repo]
        self.check(0, '一致')
        self.project['resource_count'] = 2
        self.commands[cmd] = [repo, repo]
        self.check(1, '无法核实项目资源')
        self.commands[cmd] = [repo, dict(repo, id='other')]
        self.check(0, '一致')

    def second_profile(self):
        self.client.connections.append(SimpleNamespace(profile='team', daemon_id='second',
                                                       runtime_ids={'other'}))
        status = dict(self.commands['daemon', 'status'], daemon_id='second',
                      workspaces=[dict(id='ws', runtimes=['other'])])
        self.commands['team', 'daemon', 'status'] = status
        return status

    def test_selected_profile_replaced(self):
        status = self.commands['daemon', 'status']
        self.check(0, '一致')
        with patch.dict(status, server_url='https://other.test'):
            self.check(1, '无法核实')
        with patch.dict(status, server_url=self.server + '/'):
            self.check(0, '一致')
        status['workspaces'][0]['runtimes'].clear()
        self.check(1, '设备')
        status['daemon_id'] = 'replacement'
        self.check(1, '设备')
        self.route('other')
        self.check(0, '一致')
        with patch.dict(self.other, daemon_id='replacement'):
            self.check(1, '设备')
        self.route('local')
        self.second_profile()
        for seat in self.seats.values():
            seat['runtime_id'] = 'other'
        self.check(0, '一致')
        self.assertEqual(self.client.profile, 'default')

    def test_secondary_profile_replaced(self):
        second = self.second_profile()
        self.seats['feitato-analyst']['runtime_id'] = 'other'
        with patch.dict(second, server_url='https://other.test'):
            self.check(1, '设备')
        second['daemon_id'] = 'replacement'
        self.check(1, '设备')
        self.seats['feitato-analyst']['runtime_id'] = 'local'
        self.check(0, '一致')
        self.route('other')
        self.check(1, '设备')

    def test_profiles_on_one_device_report_versions_per_runtime(self):
        second = self.second_profile()
        second.update(daemon_id='d', cli_version='2')
        self.client.connections[-1].daemon_id = 'd'
        self.other.update(daemon_id='d', metadata={'cli_version': '2'})
        self.runtime.update(metadata={'cli_version': '1'})
        self.seats['feitato-analyst']['runtime_id'] = 'other'
        self.check(0, '一致')
        with patch.dict(self.other, metadata={'cli_version': '1'}):
            self.check(1, '版本')
        second['workspaces'][0]['runtimes'].append('local')
        self.check(0, '一致')
        with patch.dict(self.runtime, metadata={'cli_version': '2'}):
            self.check(0, '一致')
        with patch.dict(self.runtime, metadata={'cli_version': '3'}):
            self.check(1, '版本不符')
        with patch.dict(self.runtime, metadata={}):
            self.check(1, 'Cloud 缺少版本')
        for seat in self.seats.values():
            seat['runtime_id'] = 'other'
        with patch.dict(self.runtime, metadata={}):
            self.check(0, '一致')

    def test_second_local_connection(self):
        self.second_profile()
        self.seats['feitato-analyst']['runtime_id'] = 'other'
        self.check(0, '一致')
        self.other['daemon_id'] = 'wrong'
        self.check(1, '设备')
        self.other['daemon_id'] = 'second'
        self.commands['daemon', 'status']['workspaces'][0]['runtimes'].append('other')
        self.check(1, '设备')

    def test_denied_and_independent_routes(self):
        for cmd in [('runtime', 'list'), ('daemon', 'status'), ('skill', 'get', 's')]:
            with self.subTest(cmd=cmd), patch.dict(self.commands, {cmd: CommandError('敏感信息')}):
                self.check(1, '无法核实')
        self.route('other')
        self.runtime['status'] = 'offline'
        self.check(0, '一致')
        self.other['status'] = 'offline'
        self.check(1, '离线')

    def test_unverifiable_and_other_projects(self):
        self.commands['project', 'list'].append(dict(self.project, id='q', title='其他', workflow_id='custom'))
        self.commands['workflow', 'list'].append(dict(self.flow, id='custom', description='不受管'))
        for cmd in [('project', 'resource', 'list', 'p'), ('skill', 'list'), ('issue-status', 'list')]:
            with self.subTest(cmd=cmd), patch.dict(self.commands, {cmd: CommandError('敏感信息')}):
                self.assertIn('仅展示', self.check(1, '无法核实'))
        self.commands['daemon', 'status']['workspaces'][0]['runtimes'].clear()
        self.check(1, '设备')

    def test_missing_seat_and_alias(self):
        agents = self.commands['agent', 'list']
        agents.append(dict(agents[0], id='duplicate'))
        self.check(1, '缺失或重复')
        agents.pop()
        self.route('other')
        self.seats['feitato-analyst']['permission_mode'] = 'public'
        self.check(1, '权限')
        self.flow['description'] = self.flow['description'][:-2] + '!]'
        self.check(1, '标记无效')

    def test_binding_and_content(self):
        seat = self.seats['feitato-implementer']
        skill = seat['skills'][0]
        for skills in ([], [dict(skill, enabled=False)], [dict(skill, id='wrong')], [skill, skill]):
            with self.subTest(skills=skills), patch.dict(seat, skills=skills):
                self.check(1, '技能')
        with patch.dict(self.receipt, updated_at='later'):
            self.check(1, '无法核实')
        with patch.dict(self.receipt, workspace_id='other'):
            self.check(1, '无法核实')
        self.receipt['content_hash'] = 'changed'
        self.check(1, '内容')
        self.receipt['content_hash'] = self.digest('SKILL.md')
        self.receipt['files'][0]['content_hash'] = 'changed'
        self.check(1, '版本')
        self.receipt['files'].clear()
        self.check(1, '版本')

    def test_concurrency_and_shared_reads(self):
        self.commands['project', 'list'].append(dict(self.project, id='q'))
        self.commands['project', 'resource', 'list', 'q'] = []
        self.check(0, '2 个一致')
        self.assertEqual(self.calls['skill', 'get', 's'], 1)
        self.seats['feitato-verifier']['max_concurrent_tasks'] = 4
        self.assertEqual(self.check(1, '现场覆盖').count('现场覆盖'), 1)
        self.roles['feitato-verifier'].pop('max_concurrent_tasks')
        self.check(0, '2 个一致')

    def test_foreign_flow_and_wrong_handler(self):
        self.flow['steps'][1]['handler']['id'] = 'wrong'
        self.check(1, '流程')
        self.calls.clear()
        self.flow['description'] = '自定义'
        self.check(0, '仅展示')
        self.assertNotIn(('runtime', 'list'), self.calls)
