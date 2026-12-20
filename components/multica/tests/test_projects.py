"""核对真实路由、独立项目环境、错误身份和无平台写入。"""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.bindings import MAINTAINER, SKILL, declarations
from lib.cli import CommandError
from lib.config import agent_configs, maintainer_limit
from lib.agents import apply_agents, prepare_agents
from lib.plan import Change, inspect_workspace
from lib import project_run, release_apply
from lib.projects import projects
from lib.maintenance_release import definition, pinned
from lib.terminal import cells, table
from lib.workflow import workflow_marker
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maintenance'))
from retire import no_references, recent_proof, record


class Workspace:
    workspace = 'ws'
    server = 'https://example.test'
    connections = [SimpleNamespace(daemon_id='d', runtime_ids={'r'})]

    def use_connection(self, connection):
        pass

    def __init__(self, home, role):
        _, flow = declarations()
        self.config_path = home / 'config.json'
        self.flow = dict(flow, id='f', workspace_id='ws', is_default=False,
                         description=f"[workbench workflow version: {flow['version']}]\n" + workflow_marker(flow))
        self.agent = dict(id='a', name=role['name'], workspace_id='ws', instructions=role['instructions'],
                          runtime_id='r', visibility='private', permission_mode='private',
                          max_concurrent_tasks=1, runtime_mode='local', runtime_bound=True,
                          custom_env_key_count=0, skills=[dict(id='s', name=SKILL, enabled=True)],
                          description='[workbench agent key: project-maintainer version: 2]')
        self.projects, self.resources = {}, {}
        for key in ('alpha', 'other'):
            root = home / '.local/share/multica/projects' / key
            for name in ('repo', 'cache', 'data', 'tmp'):
                (root / name).mkdir(parents=True, mode=0o700)
            repo = root / 'repo'
            (repo / 'AGENTS.md').write_text('仅用合成数据')
            for command in (['init', '-q', '-b', 'main'], ['remote', 'add', 'origin', 'example:owner/' + key]):
                subprocess.run(['git', *command], cwd=repo, check=True)
            self.projects[key] = dict(id=key, workspace_id='ws', visibility='private', title=key,
                                      workflow_id='f', lead_type='agent', lead_id='a', description='限制')
            self.resources[key] = [dict(project_id=key, workspace_id='ws', resource_type='local_directory',
                                        resource_ref=dict(local_path=str(repo), daemon_id='d', execution_mode='in_place'))]

    def __call__(self, *cmd):
        # 未列出的请求（尤其是写操作）一律使测试失败。
        commands = {('project', 'list'): list(self.projects.values()), ('agent', 'list'): [self.agent, *getattr(self, 'extra', [])],
                    ('workflow', 'list'): [self.flow], ('daemon', 'status'): dict(
                        daemon_id='d', status='running', server_url=self.server,
                        workspaces=[dict(id='ws', runtimes=['r'])]),
                    ('runtime', 'list'): [dict(id='r', workspace_id='ws', status='online', provider='codex',
                                               runtime_mode='local', daemon_id='d')],
                    ('skill', 'list'): []}
        for pid in self.projects:
            commands['project', 'resource', 'list', pid] = self.resources[pid]
            commands['project', 'get', pid] = self.projects[pid]
        return deepcopy(commands[cmd])


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.enterContext(patch.dict(os.environ, HOME=str(self.home)))
        self.roles = agent_configs('codex')
        self.client = Workspace(self.home, self.roles[MAINTAINER])
        self.repo = self.home / '.local/share/multica/projects/alpha/repo'
        self.entry = self.repo.parent / 'project-run'
        self.enterContext(patch('lib.projects.EngineeringCheck.package', return_value=''))
        self.resolve = self.enterContext(patch('lib.projects.resolve_skill', return_value=(
            dict(workspace_id='ws', id='s'), {'version': 1})))

    def execute(self, *names, prepare=False, confirm='yes'):
        with patch('builtins.input', return_value=confirm), redirect_stdout(StringIO()) as out:
            code = projects(self.client, SimpleNamespace(names=list(names), prepare=prepare),
                            self.roles, dict(key='eng'), {SKILL: 1})
        return code, out.getvalue()

    def test_table_preserves_names_and_chinese_width(self):
        headers = ('项目全名', '工作流', '负责人', 'Kit 角色', '结果')
        row = ('示例 · Session Browser', '测试工作流', '资料项目维护员', '共享项目维护员 v1', '一致')
        for width in (120, 72, 32):
            with patch.dict('os.environ', COLUMNS=str(width)), redirect_stdout(StringIO()) as output:
                table(headers, [row], group=3)
            text = output.getvalue()
            self.assertIn('Session Browser', text)
            self.assertIn(row[3], text)
            self.assertTrue(all(cells(line) <= width for line in text.splitlines()))

    def test_release_checks_planned_lead_without_changing_live_inputs(self):
        c = self.client
        for key in (MAINTAINER, 'general-task-executor'):
            with self.subTest(key=key):
                role = self.roles[key]
                lead = dict(c.agent, name=role['name'], instructions='old', status='busy',
                            description=release_apply.description_with_release(role, {}, key, role['version'] - 1),
                            skills=[dict(id='s' if name == SKILL else name, name=name, enabled=True)
                                    for name in role['workspace_skills']])
                project = c.projects['alpha']
                resources = [dict(c.resources['alpha'][0], id='resource')]
                if key != MAINTAINER:
                    project, resources = dict(project, visibility='workspace'), []
                change = release_apply.role_patch(key, role, lead)
                job = SimpleNamespace(client=c, live_agents={'a': lead}, ids={key: 'a'}, role_changes={},
                                      checks=release_apply.EngineeringCheck(c, self.roles, {}, {SKILL: 1}),
                                      packages={SKILL: SimpleNamespace(current={'id': 's'})}, facts={'resources': {}})
                def inspect():
                    release_apply.project_state(job, project, c.flow, resources)
                with self.assertRaises(CommandError):
                    inspect()
                job.role_changes[key] = change
                inspect()
                self.assertEqual(lead['instructions'], 'old')
                lead['permission_mode'] = 'public'
                with self.assertRaises(CommandError):
                    inspect()

    def test_same_lead_different_project_context_and_no_platform_writes(self):
        self.assertEqual(self.execute()[0], 1)
        self.assertFalse(self.entry.exists())
        self.execute('alpha', prepare=True, confirm='')
        self.assertFalse(self.entry.exists())
        for key in self.client.projects:
            self.execute(key, prepare=True)
        self.assertIn('2 个一致', self.execute()[1])
        self.assertIn('未写入', self.execute('alpha', prepare=True)[1])
        self.assertEqual(0o700, self.entry.stat().st_mode & 0o777)
        self.assertNotIn('other', self.entry.read_text())
        self.assertNotIn('lead_id', self.entry.read_text().splitlines()[0])
        self.entry.write_text('保留我的文件')
        with self.assertRaises(CommandError):
            self.execute('alpha', prepare=True)

    def test_prepare_excludes_writers_and_stale_runtime_cannot_replace_binding(self):
        with project_run.write_domain(self.repo), self.assertRaisesRegex(ValueError, '写入中'):
            self.execute('alpha', prepare=True)
        self.assertFalse(self.entry.exists())
        self.execute('alpha', prepare=True)
        with patch.object(self.client.connections[0], 'runtime_ids', {'prior'}):
            self.assertIn('初始绑定', self.execute('alpha')[1])
        self.assertEqual(self.execute('alpha')[0], 0)

    def test_unmanaged_and_manual_connections_are_observed(self):
        self.client.agent['description'] = '外部角色'
        self.assertIn('2 个仅展示', self.execute()[1])
        self.client.flow.update(is_default=True, description='', steps=[])
        self.assertIn('2 个手动指派', self.execute()[1])

    def test_concurrency_contract_from_plan_through_readback(self):
        self.assertEqual(maintainer_limit({}), 1)
        self.assertEqual(maintainer_limit(dict(max_concurrent_tasks=None)), 1)
        for invalid in (True, 2, 0, '1'):
            with self.assertRaises(CommandError):
                maintainer_limit(dict(max_concurrent_tasks=invalid))
        agent = self.client.agent
        roles = {MAINTAINER: self.roles[MAINTAINER]}
        targets = {MAINTAINER: 'r'}
        agent['max_concurrent_tasks'] = 2

        def read(*cmd):
            return {('skill', 'list'): [], ('squad', 'list'): [],
                    ('agent', 'list', '--include-archived'): [agent]}[cmd]

        read.workspace = self.client.workspace
        with patch('lib.plan.resolve_squad', return_value=None):
            planned = inspect_workspace(read, roles, {SKILL: 1}, {}, dict(key='squad', name='s', version=1), [])[1]
        self.assertEqual(planned[MAINTAINER].action, '受阻')
        with self.assertRaisesRegex(CommandError, '并发上限'):
            prepare_agents(read, roles, planned, (), targets)
        changes = {MAINTAINER: Change(MAINTAINER, '共享', 2, current=dict(agent, max_concurrent_tasks=1))}
        with self.assertRaisesRegex(CommandError, '读回'):
            apply_agents(read, roles, changes, (), {MAINTAINER: (read, [], None, None, [])}, {}, targets)

    def test_agent_final_read_rejects_revocation_without_rewriting(self):
        agent = self.client.agent
        change = Change(MAINTAINER, '共享', 2, current=agent, selected=True, action='升级')
        writes = []

        def client(*cmd, **kwargs):
            if cmd[:4] == ('agent', 'update', 'a', '--description'):
                writes.append(cmd)
                return
            self.assertEqual(cmd, ('agent', 'list', '--include-archived'))
            return [dict(agent, **fault)]

        client.workspace = self.client.workspace
        def apply():
            return apply_agents(client, self.roles, {MAINTAINER: change}, (),
                                {MAINTAINER: (client, [], None, None, [])}, {SKILL: 's'}, {MAINTAINER: 'r'})

        fault = {}
        with redirect_stdout(StringIO()):
            self.assertEqual(apply(), {MAINTAINER: 'a'})
        for fault in [dict(enabled=False), dict(status='disabled'), dict(runtime_bound=False),
                      dict(skills=[]), dict(skills=None), dict(skills=agent['skills'] * 2),
                      dict(skills=[dict(id='s')]), dict(skills=[dict(id='s', enabled=False)]),
                      dict(skills=[dict(id='other', enabled=True)])]:
            writes.clear()
            with self.subTest(fault=fault), redirect_stdout(StringIO()) as output:
                with self.assertRaisesRegex(CommandError, '读回'):
                    apply()
                self.assertEqual(len(writes), 1)
                self.assertEqual(output.getvalue(), '')

    def test_general_reports_independent_failures(self):
        self.execute('alpha', prepare=True)
        agent = self.client.agent
        self.resolve.return_value = dict(id='s', workspace_id='ws'), {'version': 2}
        code, text = self.execute('alpha')
        self.assertEqual(code, 1)
        self.assertIn('Kit v1，Cloud v2', text)
        for reason in ('执行机未绑定', '权限异常', '操作包绑定异常', '并发上限'):
            self.assertNotIn(reason, text)
        self.resolve.return_value = dict(id='s', workspace_id='ws'), {'version': 1}
        faults = dict(runtime_bound=False, permission_mode=None, max_concurrent_tasks=2, skills=[])
        for name, reason in zip(faults, ('执行机未绑定', '权限异常', '并发上限', '操作包绑定异常')):
            with self.subTest(name=name), patch.dict(agent, {name: faults[name]}):
                code, text = self.execute('alpha')
                self.assertEqual(code, 1)
                self.assertIn(reason, text)
                self.assertNotIn('版本不同', text)
        self.resolve.return_value = dict(id='s', workspace_id='ws'), {'version': 2}
        agent.update(faults)
        before = deepcopy(agent)
        code, text = self.execute('alpha')
        self.assertEqual(code, 1)
        for reason in ('版本不同', '权限异常', '执行机未绑定', '并发上限', '操作包绑定异常'):
            self.assertIn(reason, text)
        self.assertEqual(agent, before)

    def test_role_and_route_drift(self):
        self.execute('alpha', prepare=True)
        self.client.agent['instructions'] = '有人改过'
        self.assertIn('共享角色有差异', self.execute('alpha')[1])
        self.client.flow['steps'][1]['handler'] = dict(type='agent', id='a')
        self.assertIn('维护流程有差异', self.execute('alpha')[1])

    def test_wrong_scope_or_missing_description(self):
        with self.assertRaises(CommandError):
            self.execute('alpha', 'other', prepare=True)
        self.client.resources['alpha'][0]['project_id'] = 'other'
        with self.assertRaises(ValueError):
            self.execute('alpha', prepare=True)
        self.client.projects['alpha']['description'] = ''
        with self.assertRaises(CommandError):
            self.execute('alpha', prepare=True)

    def test_symlink_escape_and_wrong_branch(self):
        self.entry.symlink_to(self.repo / 'AGENTS.md')
        with self.assertRaises(CommandError):
            self.execute('alpha', prepare=True)
        self.entry.unlink()
        alias = self.repo.parent / 'cache/uv'
        alias.symlink_to(self.home)
        with self.assertRaises(ValueError):
            self.execute('alpha', prepare=True)
        alias.unlink()
        subprocess.run(['git', 'symbolic-ref', 'HEAD', 'refs/heads/other'], cwd=self.repo, check=True)
        with self.assertRaises(ValueError):
            self.execute('alpha', prepare=True)

    def test_task_cli_is_mandatory_even_when_path_resolves(self):
        with patch.dict(os.environ, PATH=os.environ['PATH'], MULTICA_CLI_PATH='multica', clear=True), \
                patch('lib.project_run.output') as output:
            with self.assertRaisesRegex(ValueError, 'PATH'):
                project_run.query('issue', 'get', 'W-1')
            output.assert_not_called()
            os.environ['MULTICA_CLI_PATH'] = sys.executable
            output.return_value = '{}'
            self.assertEqual(project_run.query('issue', 'get', 'W-1'), {})
            output.assert_called_once_with(sys.executable, 'issue', 'get', 'W-1', '--output', 'json',
                                           watch=None)
            with patch.dict(os.environ, MULTICA_TASK_ENV_FILE='turn', MULTICA_TOKEN='stale'):
                self.assertEqual(project_run.query('issue', 'get', 'W-1'), {})
                self.assertNotIn('env', output.call_args.kwargs)
            output.side_effect = ValueError('private')
            with self.assertRaisesRegex(ValueError, 'issue runs 查询失败'):
                project_run.query('issue', 'runs', 'i')

    def test_manually_selected_general_still_checks_shared_owner_and_entry(self):
        general = pinned(definition(), 'f' * 64)
        self.client.flow.update(general)
        self.client.flow['description'] = (general['description'] + f"\n\n[workbench workflow version: {general['version']}]\n"
                                           + workflow_marker(general))
        self.assertEqual(self.execute('alpha')[0], 1)
        self.execute('alpha', prepare=True)
        self.assertIn('1 个一致', self.execute('alpha')[1])
        self.client.flow['steps'][1]['instructions'] = 'drift'
        self.assertEqual(self.execute('alpha')[0], 1)

    def task(self):
        self.client.resources['alpha'][0]['id'] = 'alpha-resource'
        self.execute('alpha', prepare=True)
        env = dict(MULTICA_WORKSPACE_ID='ws', MULTICA_AGENT_ID='a', MULTICA_TASK_ID='t',
                   MULTICA_SERVER_URL=self.client.server, MULTICA_TOKEN='mat_fixture')
        self.enterContext(patch.dict(os.environ, env))
        os.environ.pop('MULTICA_TASK_ENV_FILE', None)
        card = dict(id='i', status='in_progress', project_id='alpha', workspace_id='ws', assignee_type='agent', assignee_id='a')
        run = dict(id='t', workspace_id='ws', issue_id='i', agent_id='a', status='running')
        results = {('issue', 'get', 'W-1'): card, ('issue', 'runs', 'i', '--active'): [run],
                   ('project', 'get', 'alpha'): self.client.projects['alpha'],
                   ('project', 'resource', 'list', 'alpha'): self.client.resources['alpha']}
        self.enterContext(patch('lib.project_run.query', side_effect=lambda *args, watch=None: results[args]))
        binding = json.loads(self.entry.read_text().splitlines()[0].split(' v1 ')[1])
        return lambda: project_run.context(binding, 'W-1', self.repo), card, run

    def test_scope_check_including_warm_worker(self):
        load, card, run = self.task()
        self.assertEqual(load()[1]['FEIPI_DATA_DIR'], str(self.repo.parent / 'data'))
        self.assertEqual(load()[1]['FEIPI_PROJECT_KEY'], 'alpha')
        self.assertEqual(load()[3]['resource'], 'alpha-resource')
        with patch.dict(self.client.resources['alpha'][0], id=''), self.assertRaises(ValueError):
            load()
        path = self.home / 'turn.json'
        path.write_text(json.dumps(dict(active=True, env=dict(MULTICA_TASK_ID='t', MULTICA_TOKEN='mat_turn'))))
        path.chmod(0o600)
        with patch.dict(os.environ, MULTICA_TASK_ENV_FILE=str(path), MULTICA_TASK_ID='previous'):
            self.assertEqual(load()[1]['FEIPI_PROJECT_REPO'], str(self.repo))
            path.write_text('{"active":false}')
            with self.assertRaises(ValueError):
                load()
        for obj, field in ((card, 'status'), (card, 'project_id'), (run, 'id'), (run, 'agent_id'), (card, 'assignee_id'),
                           (self.client.projects['alpha'], 'lead_id'), (run, 'status')):
            with self.subTest(field=field), patch.dict(obj, {field: 'other'}), self.assertRaises(ValueError):
                load()

    def test_local_login_cannot_start_commands(self):
        self.execute('alpha', prepare=True)
        result = subprocess.run([sys.executable, '-I', '../project-run', 'W-1', 'touch', 'BAD'],
                                cwd=self.repo, capture_output=True, text=True,
                                env={k: v for k, v in os.environ.items() if not k.startswith('MULTICA_')})
        self.assertNotEqual(0, result.returncode)
        self.assertIn('任务身份', result.stderr)
        self.assertFalse((self.repo / 'BAD').exists())

    def test_retirement_rechecks_live_dependencies_and_preserves_history(self):
        rows = dict(has_more=False, total=1, issues=[dict(workspace_id='ws', id='i', project_id='p',
                                                          assignee_id='old', status_category='done')])
        data = {('project', 'list'): [dict(lead_id='new')], ('project', 'list', '--archived'): [],
                ('issue', 'list'): rows, ('workflow', 'list'): [dict(is_default=False, project_ids=[],
                steps=[dict(handler=dict(type='agent', id='old'))])], ('squad', 'list'): [],
                ('autopilot', 'list'): dict(total=0, autopilots=[]), ('issue', 'wakeup'): [],
                ('agent', 'tasks'): []}

        def client(*args):
            if args[:2] == ('project', 'list'):
                return data[args]
            return data[args[:2]]

        client.workspace = 'ws'
        client.admin_request = lambda method, path: ([] if path == 'chat/my-wakeups' else
            dict(total=len(data['issue', 'wakeup']), items=data['issue', 'wakeup']))
        no_references(client, 'old')
        for key, value in [(('agent', 'tasks'), [dict(status='running')]),
                           (('project', 'list'), [dict(lead_id='old')]),
                           (('issue', 'wakeup'), [dict(agent_id='old')]),
                           (('autopilot', 'list'), dict(total=1, autopilots=[dict(agent_id='old')]))]:
            with self.subTest(key=key), patch.dict(data, {key: value}), self.assertRaises(CommandError):
                no_references(client, 'old')
        with patch.dict(rows['issues'][0], status_category='in_review'), self.assertRaises(CommandError):
            no_references(client, 'old')
        with patch.dict(data['workflow', 'list'][0], project_ids=['p']), self.assertRaises(CommandError):
            no_references(client, 'old')

    def test_operator_cannot_be_shared_even_on_another_flow(self):
        self.client.agent['description'] = '[workbench agent key: multica-operator-alpha version: 1]'
        with self.assertRaises(CommandError):
            self.execute('alpha')
        self.client.projects['other']['lead_id'] = None
        self.client.flow['steps'][1]['handler'] = dict(type='agent', id='a')
        self.client.flow['project_ids'] = ['other']
        with self.assertRaises(CommandError):
            self.execute('alpha')

    def test_custom_flow_cannot_bypass_operator(self):
        self.client.agent['description'] = '[workbench agent key: multica-operator-alpha version: 1]'
        self.client.projects['other']['lead_id'] = None
        self.client.flow['description'] = 'custom'
        self.client.flow['steps'][1]['handler'] = dict(type='agent', id='business')
        with self.assertRaisesRegex(CommandError, '运维流程'):
            self.execute('other')

    def test_only_fresh_evidence_can_retire_an_agent(self):
        snapshot = self.home / 'before'
        snapshot.touch()
        os.utime(snapshot, (1704067200, 1704067200))
        old, new = '2024-01-01T00:00:00Z', '2024-01-01T08:00:01+08:00'
        card, run = dict(created_at=new), dict(created_at=new, started_at=new)
        recent_proof(snapshot, card, run)
        for row, key in [(card, 'created_at'), (run, 'created_at'), (run, 'started_at')]:
            with patch.dict(row, {key: old}), self.assertRaises(CommandError):
                recent_proof(snapshot, card, run)

    def test_pinned_operator_cannot_lose_its_marker(self):
        saved = dict(projects={'alpha': dict(role='multica-operator', agent='a')})
        self.client.agent['description'] = ''
        with patch('lib.projects.load_state', return_value=saved), self.assertRaises(CommandError):
            self.execute('alpha')

    def test_two_distinct_shared_identities_are_rejected(self):
        self.execute('alpha', prepare=True)
        self.execute('other', prepare=True)
        self.client.projects['other']['lead_id'] = 'b'
        self.client.extra = [dict(self.client.agent, id='b')]
        code, rows = self.execute()
        self.assertEqual(code, 1)
        self.assertIn('2 个工作区存在多个', rows)

    def test_all_open_cards_need_the_new_assignee_and_no_stale_instructions(self):
        card = dict(id='i', workspace_id='ws', status='in_review', status_category='in_review',
                    project_id='p', assignee_type='agent', assignee_id=None, description='旧维护员')
        def client(*args):
            return {'list': dict(issues=[card], total=1, has_more=False),
                    'get': card, 'runs': []}[args[1]]
        client.workspace = 'ws'
        with self.assertRaises(CommandError):
            record(client, 'p', 'new', '旧维护员', 'old')
        card['assignee_id'] = 'new'
        with self.assertRaises(CommandError):
            record(client, 'p', 'new', '旧维护员', 'old')
        card['description'] = '[@项目维护员](mention://agent/old)'
        with self.assertRaises(CommandError):
            record(client, 'p', 'new', '旧维护员', 'old')
        card['description'] = '本项目负责人'
        self.assertEqual(record(client, 'p', 'new', '旧维护员', 'old'), {'i': ['in_review', []]})

    def test_warm_child_uses_active_identity(self):
        self.task()
        binding = json.loads(self.entry.read_text().splitlines()[0].split(' v1 ')[1])
        path = self.home / 'turn.json'
        path.write_text(json.dumps(dict(active=True, env=dict(MULTICA_TASK_ID='t', MULTICA_TOKEN='mat_turn'))))
        path.chmod(0o600)
        with (patch.dict(os.environ, MULTICA_TASK_ENV_FILE=str(path), MULTICA_TASK_ID='previous'),
              patch.object(project_run, 'BINDING', binding), patch.object(project_run, '__file__', str(self.entry)),
              patch('pathlib.Path.cwd', return_value=self.repo), patch.object(project_run, 'supervise') as spawn,
              patch('os.umask'), patch.object(sys, 'argv', ['project-run', 'W-1', 'true'])):
            project_run.main()
            env = spawn.call_args.args[2]
            self.assertEqual(env['MULTICA_TASK_ID'], 't')
            self.assertNotIn('MULTICA_TOKEN', env)
