"""默认发布命令、无写入复验、保护运行与原凭据。"""
from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib import release_apply as app
from lib import release_state as state
from lib.bindings import declarations
from lib.cli import CommandError
from lib.config import agent_configs
from lib.maintenance_release import pinned
from lib.workflow import workflow_description


class Apply(unittest.TestCase):
    def setUp(self):
        saved = patch('lib.release_display.save_record')
        self.saved = saved.start()
        self.addCleanup(saved.stop)

    def test_revision_only_reads_local_head(self):
        # 分支、未提交改动和远端可用性均不参与发布准入。
        with patch.object(app.subprocess, 'run', return_value=SimpleNamespace(stdout='abc123\n')) as git:
            self.assertEqual(app.local_revision(), 'abc123')
        git.assert_called_once_with(['git', '-C', str(app.KIT), 'rev-parse', 'HEAD'],
                                    check=True, capture_output=True, text=True, timeout=45)

    def test_local_role_change_during_confirmation_stops_before_write(self):
        with TemporaryDirectory() as root, patch('lib.config.CONFIG', Path(root)):
            path = Path(root) / 'agents/feitato-analyst/instructions.md'
            path.parent.mkdir(parents=True)
            path.write_text('local edit before launch')
            job = Mock(steps=[('升级', None, ())], facts={}, errors=[], changed=1)

            def confirm(_prompt):
                path.write_text('different role')
                return 'y'

            with patch.object(app, 'release_lock'), patch.object(app, 'Journal') as journal, \
                    patch.object(app, 'inspect_plan', return_value=(job, 'sha', 'key')), \
                    patch.object(app, 'local_revision', return_value='sha'), \
                    patch.object(app, 'read_selection', side_effect=confirm), \
                    self.assertRaisesRegex(CommandError, '本地发布配置发生变化'):
                app.rollout(*([None] * 6))
            journal.assert_not_called()
            job.execute.assert_not_called()

    def test_apply_starts_deployment_without_mode_prompt(self):
        import main
        with patch.object(main, 'Multica'), patch.object(app, 'inspect_plan') as inspect, \
                patch.object(main, 'publish') as install, patch.object(sys, 'argv', ['main.py', 'apply']), \
                patch('builtins.input') as prompt:
            self.assertEqual(main.main(), 0)
        prompt.assert_not_called()
        inspect.assert_not_called()
        install.assert_called_once()
        self.assertIsInstance(install.call_args.kwargs['started'], float)

    def test_interrupted_component_selection_is_not_success(self):
        import main
        from lib.plan import Change
        for error in (EOFError(), KeyboardInterrupt()):
            with self.subTest(error=error), patch.object(sys, 'argv', ['main.py', 'apply']), \
                    patch.object(main, 'Multica'), patch.object(main, 'skill_receipts', return_value=(None, {})), \
                    patch.object(main, 'inspect_workspace', return_value=(
                        {'demo': Change('demo', 'demo', 1, action='新建')}, {}, {}, {})), \
                    patch('builtins.input', side_effect=error), patch.object(app, 'rollout') as run, \
                    redirect_stderr(StringIO()) as err:
                self.assertEqual(main.main(), 1)
                self.assertIn('选择中断', err.getvalue())
                run.assert_not_called()

    def test_component_preview_retries_only_reads(self):
        client = Mock(side_effect=[CommandError('断线'), [], CommandError('写入回执未知')])
        preview = state.ComponentPreview(client)
        with patch.object(state, 'sleep'):
            self.assertEqual(preview('project', 'list'), [])
            with self.assertRaises(CommandError):
                preview('agent', 'update')
        self.assertEqual(client.call_count, 3)

    def test_plan_only_inspects(self):
        import main
        with patch.object(main, 'Multica'), patch.object(app, 'inspect_plan') as inspect, \
                patch.object(main, 'publish') as install, patch.object(sys, 'argv', ['main.py', 'plan']):
            self.assertEqual(main.main(), 0)
        inspect.assert_called_once()
        install.assert_not_called()

    def test_retired_commands_and_options_rejected_before_workspace_access(self):
        import main
        cases = [[], ['verify'], ['test'], ['projects'], ['maintenance'], ['device'], ['collection'],
                 ['apply', '--deploy-plan', 'key'], ['plan', 'extra'], ['apply', 'extra']]
        cases.extend(['plan', flag] for flag in ('--history', '--timing', '--verbose', '--final'))
        cases.extend(['apply', flag] for flag in ('--plan', '--interactive', '--sync-runtime-skills',
                     '--refresh-platform-skill', '--refresh-requirements-skill', '--preview', '--yes'))
        with patch.object(main, 'Multica') as client, patch.object(main, 'agent_configs') as config:
            for args in cases:
                with self.subTest(args=args), patch.object(sys, 'argv', ['main.py', *args]), redirect_stderr(StringIO()):
                    with self.assertRaises(SystemExit) as error:
                        main.main()
                    self.assertEqual(error.exception.code, 2)
        client.assert_not_called()
        config.assert_not_called()

    def test_runtime_repair_keeps_binding_when_another_runtime_exists(self):
        from lib.plan import Change, choose_rebind
        agent = Change('role', '通用角色', 2)
        agent.assess(dict(runtime_id='original'), 2)
        client = Mock(runtime_candidates=['original', 'other'], runtime_lookup_error=None,
                      runtime_name=lambda key: key)
        with patch('builtins.input', side_effect=['', '1']):
            self.assertEqual(choose_rebind(client, {'role': agent}, repair=True), (('role',), True))
        with patch('builtins.input', side_effect=['1']):
            self.assertEqual(choose_rebind(client, {'role': agent}, repair=True), (('role',), False))
        with patch('builtins.input', side_effect=['']):
            self.assertEqual(choose_rebind(client, {'role': agent}), ((), False))

    def test_confirm_before_writes_and_recheck_after_input(self):
        job = Mock(steps=[('升级', None, ())], facts={}, errors=[], changed=1)
        with patch.object(app, 'release_lock'), patch.object(app, 'Journal') as journal, \
                patch.object(app, 'inspect_plan', return_value=(job, 'sha', 'key')), \
                patch.object(app, 'local_revision', return_value='sha') as revision:
            args = (None,) * 6
            for answer in ('', 'n', 'all', EOFError(), KeyboardInterrupt()):
                with patch('builtins.input', side_effect=[answer]), self.assertRaisesRegex(CommandError, '已取消'):
                    app.rollout(*args)
            with patch('builtins.input', return_value='y'):
                revision.return_value = 'other'
                with self.assertRaisesRegex(CommandError, '本地提交变化'):
                    app.rollout(*args)
                revision.return_value = 'sha'
                job.confirm_selection.side_effect = CommandError('角色发生变化')
                with self.assertRaisesRegex(CommandError, '角色发生变化'):
                    app.rollout(*args)
            job.execute.assert_not_called()
            journal.assert_not_called()
            job.confirm_selection.side_effect = None
            with patch('builtins.input', return_value='yes') as prompt:
                self.assertEqual(app.rollout(*args), 0)
            prompt.assert_called_once()
            journal.assert_called_once_with(job, 'sha', 'key')
            job.execute.assert_called_once_with('sha')
            job.verify.assert_called_once_with('sha')
            job.test.assert_called_once_with('sha')

    def test_selection_rechecks_resource_content_bindings_and_runtime(self):
        job = app.Rollout.__new__(app.Rollout)
        job.client = job.engineering = job.versions = job.squad = job.roles = None
        job.projects = job.flows = job.sources = job.packages = job.ids = {}
        job.role_changes = {"lead": {"instructions": "new"}}
        job.path, job.receipts = 'path', {}
        job.confirm_plan = Mock()
        job.facts = dict(roles={}, resources={'p': 'path-a'}, entries={'p': 'hash'},
                         runtimes={'r': 'online'}, policy={'r': 'one'})
        for field in ('resources', 'entries', 'runtimes', 'policy', 'errors', None):
            fresh = Mock(facts=deepcopy(job.facts), projects={}, flows={}, path='path', receipts={}, errors=[])
            if field == 'errors':
                fresh.errors.append('项目绑定不可读')
            elif field:
                fresh.facts[field][next(iter(fresh.facts[field]))] = 'changed'
            with patch.object(app, 'Rollout', return_value=fresh), patch.object(app, 'shared_roles') as roles:
                if field:
                    with self.assertRaisesRegex(CommandError, '未部署'):
                        job.confirm_selection()
                else:
                    job.confirm_selection()
                roles.assert_called_once_with(fresh)
                fresh.scan_projects.assert_called_once()
                self.assertEqual(fresh.role_changes, job.role_changes)
        self.assertEqual(job.facts['resources'], {'p': 'path-a'})

    def test_apply_without_changes_only_plans_once(self):
        with patch.object(app, 'Rollout') as cls, patch.object(app, 'release_lock') as lock, \
                patch.object(app, 'local_revision', return_value='sha'), patch.object(app, 'report'):
            cls.return_value.changed = 0
            cls.return_value.steps = []
            cls.return_value.facts = {}
            cls.return_value.errors = []
            args = (None,) * 6
            with patch('builtins.input', side_effect=AssertionError('无变更无需写入确认')):
                self.assertEqual(app.rollout(*args), 0)
            lock.assert_called_once()
            cls.return_value.plan.assert_called_once_with()
            for method in ('confirm_plan', 'check', 'execute', 'verify', 'test'):
                getattr(cls.return_value, method).assert_not_called()
            record = self.saved.call_args.args[1]
            self.assertTrue(record['success'])
            self.assertEqual([p['phase'] for p in record['phases']], [1])

    def test_independent_batches_continue_and_fail_closed(self):
        job = app.Rollout.__new__(app.Rollout)
        job.stepped = False
        job.steps, job.errors, job.changed, job.journal = [], [], 0, None
        job.before, job.check = object(), Mock()
        job.projects, job.flows, job.ids = {}, {}, {}
        job.client = job.engineering = job.versions = job.squad = job.roles = None
        write = Mock()
        job.add('已阻断', Mock(side_effect=CommandError('保留原运行')))
        job.add('独立', write)
        with patch.object(app, 'local_revision', return_value='sha'), patch.object(app, 'verify_projects', return_value=1):
            job.execute('sha')
            with self.assertRaisesRegex(CommandError, '已阻断'):
                job.verify('sha')
        self.assertEqual(job.changed, 1)
        write.assert_called_once_with()

    def test_same_version_requires_trusted_receipt(self):
        from lib.skills import read_package
        cloud = Mock(server='server', workspace='workspace')
        row = dict(name='ops', id='original', workspace_id='workspace', updated_at='same', revision=3)
        cloud.return_value = dict(row, content='原入口', files=[dict(path='agents/openai.yaml', content='version: 1')])
        before, _ = read_package(cloud, row)

        def plan(name, prior):
            row['name'] = cloud.return_value['name'] = name
            return app.plan_package(cloud, [row], name, None, 1, dict(skills={name: prior}, pending={}))

        with patch('lib.skills.local_package', return_value={'SKILL.md': '新入口', 'agents/openai.yaml': 'version: 1'}):
            for prior in (None, dict(before, revision=2), dict(before, id='new')):
                with self.assertRaises(CommandError):
                    plan('ops', prior)
            change = plan('ops', before)
            self.assertTrue(change.selected)
            self.assertEqual(change.action, '升级')
            with self.assertRaises(CommandError):
                plan(app.SCOPE, before)

    def test_same_route_release_is_independent_of_tasks(self):
        general, engineering = dict(key='kit-general', version=2), dict(key='kit-engineering', version=8)
        job = app.Rollout.__new__(app.Rollout)
        job.client = state.ReleaseClient(Mock(side_effect=AssertionError('普通发布不查卡或任务')))
        job.projects, job.before = {}, None
        job.flows = {key: dict(description=workflow_description(dict(spec, description='说明')),
                               steps=[dict(status_key='delivery')], project_ids=['p'])
                     for key, spec in [('g', general), ('e', dict(engineering, version=7))]}
        self.assertEqual(app.migration_flows(job.flows, general, engineering), set())
        with patch.object(app, 'check_scope') as scope:
            job.check(full=True)
            job.check()
            self.assertEqual(scope.call_count, 2)
        job.flows['e']['steps'][0]['status_key'] = app.OLD
        self.assertEqual(app.migration_flows(job.flows, general, engineering), {'e'})
        job.flows['g']['description'] = workflow_description(dict(general, version=1, description='说明'))
        self.assertEqual(app.migration_flows(job.flows, general, engineering), {'e', 'g'})

    def test_new_activity_during_profile_check_blocks_migration(self):
        job = app.Rollout.__new__(app.Rollout)
        job.client, job.projects, job.flows = Mock(progress=None), {}, {}
        job.before = state.Window({'a': {}}, {'a': ({}, {})}, {}, 'same')
        job.scan_window = Mock(return_value=job.before)
        for changed in (({'run': {}}, {}), ({}, {'wake': {}})):
            with self.subTest(changed=changed), patch.object(app, 'check_scope'), \
                    patch.object(state, 'active', return_value=({}, {})) as active, \
                    self.assertRaisesRegex(CommandError, '新增执行或唤醒'):
                def start_task(current, *, primary_checked):
                    active.return_value = changed
                job.check_projects_scope = start_task
                job.verify_flow_input()
            active.assert_called_once_with(job.client, 'a')

    def test_migration_rechecks_all_profiles_after_scanning_original_projects(self):
        job = app.Rollout.__new__(app.Rollout)
        job.client, job.projects, job.flows, job.before = Mock(progress=None), {}, {}, object()
        job.scan_window = Mock(return_value=job.before)

        def check_profiles(current, *, primary_checked):
            current.scan_window.assert_called_once()
            self.assertFalse(primary_checked)
            raise CommandError('项目范围变化')

        job.check_projects_scope = check_profiles
        with patch.object(app, 'check_scope'), self.assertRaisesRegex(CommandError, '项目范围变化'):
            job.check(full=True)

    def test_migration_readback_rechecks_projects_before_confirming_batch(self):
        job = app.Rollout.__new__(app.Rollout)
        job.client, job.projects, job.flows = Mock(progress=None), {}, {}
        job.before = state.Window({'a': {}}, {'a': ({}, {'wake': {}})}, {}, 'same')

        def check_profiles(current, *, primary_checked):
            if current.client.called and not primary_checked:
                raise CommandError('回读期间项目范围变化')

        job.check_projects_scope = check_profiles
        with patch.object(app, 'check_scope'), patch.object(state, 'active', return_value=job.before.states['a']), \
                self.assertRaisesRegex(CommandError, '回读期间项目范围变化'):
            job.check()
        job.client.assert_called_once_with('issue', 'get', 'a')

    def test_package_checks_files_and_mounts_without_activity(self):
        job = app.Rollout.__new__(app.Rollout)
        item = dict(id='s', name='demo', enabled=True, description='旧说明')
        row = dict(id='agent', workspace_id='w', skills=[item])
        job.live_agents = {'agent': row}
        job.client = Mock(workspace='w', return_value=[row])
        job.path, job.receipts, job.sources = 'path', {}, {app.PLATFORM: 'source'}
        change = Mock(current='skill', action='升级')
        job.packages = {app.PLATFORM: change}
        with patch.object(app, 'skill_receipts', return_value=('path', {})), patch.object(
                app, 'read_package', return_value=(change.package_plan.before, {'body': 'old'})), patch.object(
                app, 'local_package', return_value={'body': 'new'}) as local:
            job.check_package(app.PLATFORM)
            job.client.assert_called_once_with('agent', 'list')
            reflected = dict(row, skills=[dict(item, description='同批更新的说明')])
            job.client.return_value = [reflected]
            job.check_package(app.PLATFORM)
            self.assertEqual(app.role_signature(row), app.role_signature(reflected))
            for changed in ([], [dict(item, id='x')], [dict(item, enabled=False)], [dict(item, name='other')]):
                with self.subTest(changed=changed), self.assertRaisesRegex(CommandError, '挂载'):
                    job.client.return_value = [dict(row, skills=changed)]
                    job.check_package(app.PLATFORM)
                self.assertNotEqual(app.role_signature(row), app.role_signature(dict(row, skills=changed)))
            local.return_value = {}
            with self.assertRaisesRegex(CommandError, '独有文件'):
                job.check_package(app.PLATFORM)

    def test_migration_cannot_read_unrelated_projects(self):
        read = Mock(workspace='w')
        read.return_value = dict(issues=[dict(id='i', workspace_id='w', project_id='other')],
                                 total=1, offset=0, has_more=False)
        with self.assertRaisesRegex(CommandError, '其他项目'):
            state.window(read, {'flow': dict(project_ids=['p'])})
        self.assertEqual(read.call_args.args[:4], ('issue', 'list', '--project', 'p'))

    def test_workflow_needs_all_consumer_roles_and_packages(self):
        job = app.Rollout.__new__(app.Rollout)
        key = 'feitato-analyst'
        role = agent_configs('codex')[key]
        job.squad, job.roles, job.ids = dict(members=[key]), {key: role}, {key: 'id'}
        actor = dict(role, id='id', workspace_id='w', description=app.description_with_release(
            role, {}, key, role['version']), skills=[dict(id='s', enabled=True)])
        actor['runtime_id'] = 'device'
        job.actors = {key: actor}
        job.client = Mock(workspace='w', return_value=[actor])
        inventory = job.client.for_runtime.return_value.runtime_skills
        inventory.return_value = []
        job.packages = {k: SimpleNamespace(action='跳过', installed=3, version=3) for k in role['workspace_skills']}
        with patch.object(job, 'role_dependencies') as packages:
            job.engineering_ready()
            packages.assert_called_once_with(key)
        inventory.assert_called_once_with('device')
        for field in ('visibility', 'runtime_id', 'permission_mode'):
            job.client.return_value = [dict(actor, **{field: 'drift'})]
            with self.assertRaisesRegex(CommandError, '角色或挂载'):
                job.engineering_flow({}, {})
        job.client.return_value = [actor]
        inventory.return_value = [dict(name='extra', root='provider', key='extra')]
        job.roles[key] = dict(role, inherit_runtime_skills=False)
        with self.assertRaisesRegex(CommandError, '本机技能'):
            job.engineering_flow({}, {})
        job.roles[key] = role
        inventory.return_value = []
        job.client.return_value = [dict(actor, instructions='未成功写入')]
        with self.assertRaisesRegex(CommandError, '角色或挂载'):
            job.engineering_flow({}, {})
        job.client.return_value = [actor]
        job.packages['feitato-worker-contract'].action = '升级'
        with self.assertRaisesRegex(CommandError, 'feitato-worker-contract'):
            job.engineering_flow({}, {})
        self.assertTrue(all(c.args == ('agent', 'list') for c in job.client.call_args_list))

    def test_shared_dependency_read_once_and_live_content_required(self):
        job = app.Rollout.__new__(app.Rollout)
        job.roles = {key: dict(workspace_skills=['shared']) for key in ('one', 'two')}
        job.actors = {key: dict(skills=[dict(id='s', enabled=True)]) for key in job.roles}
        receipt = dict(id='s')
        job.client, job.sources = Mock(), {'shared': None}
        job.packages = dict(shared=SimpleNamespace(action='跳过', installed=1, version=1,
                                                   package_plan=SimpleNamespace(before=receipt)))
        with patch.object(app, 'catalog_skill', return_value=receipt), \
                patch.object(app, 'local_package', return_value='target'), \
                patch.object(app, 'read_package', return_value=(receipt, 'target')) as read:
            job.role_dependencies(*job.roles)
            read.assert_called_once_with(job.client, receipt)
            read.return_value = (receipt, 'changed')
            with self.assertRaisesRegex(CommandError, 'shared'):
                job.role_dependencies(*job.roles)

    def test_each_shared_role_updates_while_tasks_continue(self):
        for key, role in agent_configs('codex').items():
            with self.subTest(key=key):
                row = dict(role, id=key, workspace_id='ws', updated_at='time', runtime_bound=True,
                           status='busy', instructions='old', description=app.description_with_release(
                               role, {}, key, role['version'] - 1))
                if 'conversation_starters' in row:
                    row['conversation_starters'] = [dict(i, prompt=i['prompt'].rstrip()) for i in row['conversation_starters']]
                calls = []
                def client(*args, **kwargs):
                    calls.append(args[:2])
                    if args[:2] == ('agent', 'get'):
                        return deepcopy(row)
                    self.assertEqual(args[:3], ('agent', 'update', key))
                    for option, value in zip(args[3::2], args[4::2]):
                        row[option[2:]] = value
                patch = app.role_patch(key, role, row)
                self.assertEqual(set(patch), {'description', 'instructions'})
                app.update_role(client, key, role, deepcopy(row), patch)
                self.assertEqual(calls, [('agent', 'get'), ('agent', 'update'), ('agent', 'get')])
                self.assertEqual(app.role_patch(key, role, row), {})

    def test_role_upgrade_and_repeat(self):
        key = 'feitato-verifier'
        role = agent_configs('codex')[key]
        row = dict(role, id='agent', runtime_bound=True, updated_at='t', workspace_id='ws',
                   description=f'[workbench agent key: {key} version: 1]', max_concurrent_tasks=8,
                   instructions='old')
        row['max_concurrent_tasks'] = role.get('max_concurrent_tasks', 8)
        task_reads = []
        calls = []
        def client(*args, **kw):
            if args[1] == 'get':
                return deepcopy(row)
            if args[1] == 'tasks':
                task_reads.append(args[2])
                return [dict(id='run', status='running', workspace_id='ws', agent_id='agent')]
            self.assertEqual(args[:3], ('agent', 'update', 'agent'))
            calls.append(args)
            for opt, value in zip(args[3::2], args[4::2]):
                row[opt[2:].replace('-', '_')] = int(value) if opt == '--max-concurrent-tasks' else value
        client.workspace = 'ws'
        updates = app.role_patch(key, role, row)
        with self.assertRaises(CommandError):
            app.update_role(client, key, role, dict(row, instructions='changed'), updates)
        with self.assertRaises(CommandError):
            limited = dict(role, max_concurrent_tasks=0)
            app.update_role(client, key, limited, deepcopy(row), app.role_patch(key, limited, row))
        app.update_role(client, key, role, deepcopy(row), updates)
        self.assertEqual(task_reads, ['agent'])
        self.assertFalse(app.role_patch(key, role, row))
        self.assertEqual(len(calls), 1)
        self.assertNotIn('--runtime-id', calls[0])

    def test_timer_preserved_and_drift_detected(self):
        timer = dict(kind='at', next_fire_at='original', revision=1, enabled=True, fire_count=0)
        for field in ('next_fire_at', 'enabled', 'revision', 'fire_count'):
            self.assertNotEqual(state.wake_signature(timer), state.wake_signature(dict(timer, **{field: 'other'})))
        dependency = dict(timer, kind='event', condition=dict(type='other_issue'))
        self.assertEqual(state.wake_signature(dependency),
                         state.wake_signature(dict(dependency, next_fire_at='next')))
        snapshot = state.Window({'a': {'revision': 1}}, {'a': ({}, {'w': timer})}, {}, '')
        with patch.object(state, 'active', return_value=({}, {})), self.assertRaises(CommandError):
            snapshot.recheck(lambda *args: {'revision': 1})

    def test_general_no_migration_or_duplicate_writes(self):
        spec = declarations()[1]
        old = pinned(dict(spec, version=1), '1' * 64)
        flow = dict(id='f', name='General', project_ids=['p'], is_default=False, workspace_id='ws',
                    description=workflow_description(old), steps=deepcopy(spec['steps']))
        for step in flow['steps']:
            step.setdefault('handler', {'type': 'none'})
            step.setdefault('instructions', '')
        flow['steps'][1]['instructions'] = flow['steps'][1]['instructions'].removesuffix(state.general_wait.ADDITION)
        snapshot = state.Window({'a': {'project_id': 'p'}}, {'a': ({}, {})},
                                {'a': ('general', '[g1:' + 'A' * 43 + ']')}, '')
        target = app.general_target(flow, spec, snapshot)
        self.assertIn(snapshot.waits['a'][1], target['description'])
        self.assertEqual(app.general_target(target, spec, snapshot), target)
        for count in (0, 1):
            read = Mock(return_value=dict(plan=dict(affected_issues=count, required=[])))
            with self.assertRaises(CommandError):
                app.switch_general(read, flow, target, Mock(side_effect=CommandError('复核失败')))
            self.assertEqual(read.call_count, 1)
            self.assertIn('--dry-run', read.call_args.args)
        for index in (1, 6):
            with patch.dict(flow['steps'][index], instructions='custom'), self.assertRaises(CommandError):
                app.general_target(flow, spec, snapshot)
        with patch.dict(flow, description='custom' + flow['description']), self.assertRaises(CommandError):
            app.general_target(flow, spec, snapshot)
        timer = {'id': dict(kind='at', mode='once', enabled=True)}
        with patch.dict(snapshot.states, a=({}, timer)), self.assertRaises(CommandError):
            app.general_target(flow, spec, snapshot)
        with patch.dict(snapshot.states, b=({}, timer)), patch.dict(snapshot.cards, b={'project_id': 'engineering'}):
            self.assertEqual(app.general_target(flow, spec, snapshot), target)
        snapshot.states['a'][0]['task'] = {}
        with self.assertRaises(CommandError):
            app.general_target(flow, spec, snapshot)

    def test_functional_requires_general_rejection(self):
        flow = {'description': '[workbench workflow key: kit-general]'}
        with patch.object(state.release, 'route', return_value=('f', [], 'delivery')), self.assertRaises(CommandError):
            state.functional(SimpleNamespace(workspace="ws"), {'p': {'workflow_id': 'f'}}, {'f': flow}, [])

    def test_retry_reads_only(self):
        native = Mock(side_effect=[CommandError('offline'), 'read', CommandError('unknown')])
        client = state.ReleaseClient(native)
        with patch.object(state, 'sleep'):
            self.assertEqual(client('issue', 'get', 'a'), 'read')
            with self.assertRaises(CommandError):
                client('agent', 'update', 'agent')
            self.assertEqual(native.call_count, 3)

    def test_healthy_repeat_has_no_mutations(self):
        job = app.Rollout.__new__(app.Rollout)
        job.stepped = False
        job.steps, job.errors, job.changed, job.journal = [], [], 0, None
        job.before, job.check = object(), Mock()
        job.projects, job.flows = {}, {}
        job.facts = {}
        job.ids = {k: k for k in agent_configs('codex')}
        job.client = job.engineering = job.versions = job.squad = job.roles = None
        with patch.object(app, 'local_revision', return_value='sha'), patch.object(app, 'verify_projects',
                return_value=0) as verify, patch.object(app, 'functional') as functional, patch.object(app, 'system_state'):
            for _ in range(2):
                job.execute('sha')
                job.verify('sha')
                job.test('sha')
                self.assertEqual(job.changed, 0)
            self.assertEqual((verify.call_count, functional.call_count), (2, 2))

    def test_new_activity_blocks_migration_write(self):
        job = app.Rollout.__new__(app.Rollout)
        write = Mock()
        job.steps, job.errors = [('包', write, ())], []
        job.client, job.flows, job.projects, job.journal = Mock(progress=None), {}, {}, None
        job.migrations = set()
        job.before = state.Window({'a': {'revision': 1}}, {'a': ({}, {})}, {}, 'same')
        for field, replacement in [('cards', {'a': {'revision': 2}}),
                                   ('states', {'a': ({'run': {}}, {})}),
                                   ('states', {'a': ({}, {'wake': {}})}), ('schedules', 'changed')]:
            new = deepcopy(job.before)
            setattr(new, field, replacement)
            with patch.object(app, 'window', return_value=new), patch.object(app, 'check_scope'), \
                    self.assertRaisesRegex(CommandError, '原卡'):
                job.execute('sha')
            write.assert_not_called()

    def test_explicit_step_confirmation_can_stop_after_each_stage(self):
        for stop in range(2):
            job = app.Rollout.__new__(app.Rollout)
            job.facts = {}
            job.steps, job.errors, job.changed = [('更新', None, ())], [], 1
            job.before, job.check, job.confirm_selection, job.execute = object(), Mock(), Mock(), Mock()
            job.projects, job.flows = {}, {}
            job.ids = {k: k for k in agent_configs('codex')}
            job.client = job.engineering = job.versions = job.squad = job.roles = None
            answers = ['分步'] + ['y'] * stop + ['n']
            with self.subTest(stop=stop), patch.object(app, 'release_lock'), patch.object(app, 'Journal'), \
                    patch.object(app, 'local_revision', return_value='sha'), patch.object(app, 'system_state'), \
                    patch.object(app, 'inspect_plan', return_value=(job, 'sha', 'key')) as scan, \
                    patch.object(app, 'verify_projects', return_value=0) as verify, \
                    patch.object(app, 'functional') as test, patch('builtins.input', side_effect=answers):
                if stop == 1:
                    self.assertEqual(app.rollout(*([None] * 6)), 0)
                else:
                    with self.assertRaisesRegex(CommandError, '已停止'):
                        app.rollout(*([None] * 6))
                job.execute.assert_called_once()
                self.assertEqual(verify.call_count, int(stop >= 1))
                self.assertEqual(test.call_count, int(stop >= 1))
                if test.called:
                    self.assertIsNone(test.call_args.args[-1])
                self.assertEqual(self.saved.call_args.args[1]['success'], stop == 1)
                scan.assert_called_once()

    def test_functional_scope(self):
        job = app.Rollout.__new__(app.Rollout)
        job.steps = [('普通包', job.package, ('feipi-reading-create-bilingual-html',))]
        self.assertFalse(job.needs_functional())
        for name in (app.PLATFORM, app.REQUIREMENTS, app.SCOPE, 'feitato-worker-contract'):
            job.steps.append(('机制', job.package, (name,)))
            self.assertTrue(job.needs_functional())
            job.steps.pop()
        job.steps.append(('工作流', job.general, ()))
        self.assertTrue(job.needs_functional())

    def test_plan_only_reads_main_and_reports(self):
        import main
        with patch.object(main, 'Multica'), patch.object(app, 'Rollout') as cls, \
                patch.object(app, 'release_lock') as lock, patch.object(app, 'local_revision', return_value='sha'), \
                patch.object(sys, 'argv', ['main.py', 'plan']), patch.object(app, 'report') as report, \
                patch('builtins.input', side_effect=AssertionError('计划不应要求写入确认')):
            job = cls.return_value
            job.errors = []
            self.assertEqual(main.main(), 0)
            report.assert_called_once_with(job, 'sha')
            report.side_effect = CommandError('受阻')
            self.assertEqual(main.main(), 1)
            lock.assert_not_called()
            job.execute.assert_not_called()
            job.verify.assert_not_called()

    def test_only_migration_plan_includes_activity(self):
        from lib.release_plan import plan_identity
        job = SimpleNamespace(client=SimpleNamespace(workspace='ws', server='cloud'), projects={}, flows={},
                              facts={}, receipts={}, steps=[], packages={}, before=state.Window({}, {}, {}, ''))
        first = plan_identity(job, 'A')
        self.assertEqual(first, plan_identity(job, 'A'))
        self.assertNotEqual(first, plan_identity(job, 'B'))
        job.before.states['issue'] = ({'run': {}}, {})
        self.assertNotEqual(first, plan_identity(job, 'A'))
        job.before = None
        first = plan_identity(job, 'A')
        job.facts['roles'] = {'role': {'instructions': 'changed'}}
        self.assertNotEqual(first, plan_identity(job, 'A'))

    def test_package_change_verifies_once_and_detects_new_activity(self):
        for drift in (False, True):
            job = app.Rollout.__new__(app.Rollout)
            job.facts = {}
            job.errors, job.changed, job.receipts, job.flows = [], 0, {}, {}
            job.before, job.client = object(), None
            job.package, job.verify, job.confirm_selection, job.test = Mock(), Mock(), Mock(), Mock()
            job.steps = [('普通包', job.package, ('reading',))]
            job.check = Mock(side_effect=[None, None, CommandError('新增执行') if drift else None])
            with self.subTest(drift=drift), patch.object(app, 'release_lock'), patch.object(app, 'Journal'), \
                    patch.object(app, 'local_revision', return_value='sha'), patch('builtins.input', return_value='y'), \
                    patch.object(app, 'inspect_plan', return_value=(job, 'sha', 'key')) as scan:
                if drift:
                    with self.assertRaisesRegex(CommandError, '新增执行'):
                        app.rollout(*([None] * 6))
                else:
                    self.assertEqual(app.rollout(*([None] * 6)), 0)
                scan.assert_called_once()
                job.confirm_selection.assert_called_once()
                job.package.assert_called_once_with('reading')
                job.verify.assert_called_once_with('sha')
                job.test.assert_not_called()
                job.check.assert_called_with(full=True)
                self.assertEqual(job.changed, 1)
                record = self.saved.call_args.args[1]
                self.assertEqual(record['success'], not drift)
                self.assertEqual([p['phase'] for p in record['phases']], [1, 2, 3])

    def test_default_refuses_failed_preflight_before_journal(self):
        job = Mock(errors=['权限异常'], steps=[('包', None, ())])
        with patch.object(app, 'release_lock'), patch.object(app, 'Journal') as journal, \
                patch.object(app, 'inspect_plan', return_value=(job, 'sha', None)):
            with self.assertRaises(CommandError):
                app.rollout(*([None] * 6))
            journal.assert_not_called()
            job.execute.assert_not_called()
