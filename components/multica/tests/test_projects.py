"""使用临时 profile 和原生接口替身验证项目切换、拒绝路径和恢复。"""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.bindings import LEGACY, SKILL, agent_fields, declarations, state_file, load_state
from lib.cli import CommandError
from lib.projects import projects
from lib.terminal import cells, table
from lib.workflow import workflow_marker


class Workspace:
    def __init__(self, root):
        self.config_path = root / 'config.json'
        self.workspace, self.server = 'workspace', 'https://example.test'
        self.runtime_candidates = {'runtime'}
        self.writes = []
        self.busy = self.move = self.fail = False
        self.default = dict(id='default', name='Default', is_default=True, workspace_id=self.workspace)
        self.flows, self.items, self.agents, self.resources = {}, {}, {}, {}
        self.skill = dict(id='new', name=SKILL, workspace_id=self.workspace, updated_at='time')
        self.add(root, '甲')
        self.add(root, '乙')

    def add(self, root, name):
        folder = root / name / 'repo'
        (folder / '.git').mkdir(parents=True)
        pid, aid = str(uuid4()), str(uuid4())
        p = self.items[name] = dict(id=pid, workspace_id=self.workspace, visibility='private', title=name,
                                    workflow_id=name, lead_type='agent', lead_id=aid)
        self.agents[aid] = dict(id=aid, workspace_id=self.workspace, name=name, runtime_id='runtime',
                                visibility='private', permission_mode='private', max_concurrent_tasks=1,
                                runtime_mode='local', runtime_bound=True, custom_env_key_count=10,
                                status='idle', description='负责' + name,
                                instructions=f'{name} {pid} 不读取原件 {LEGACY}', skills=[self.mount('old')])
        self.resources[pid] = [dict(project_id=pid, workspace_id=self.workspace, resource_type='local_directory',
                                    resource_ref=dict(local_path=str(folder), daemon_id='local', execution_mode='in_place'))]
        flow = self.flows[name] = dict(declarations()[1], id=p['workflow_id'], name=name,
                                       is_default=False, workspace_id=self.workspace, project_ids=[pid])
        flow['steps'][1]['handler'] = dict(type='agent', id=aid)
        flow['steps'][1]['instructions'] = '显式 main，默认只读'

    @staticmethod
    def mount(key):
        return dict(id=key, name=SKILL if key == 'new' else LEGACY, enabled=True)

    def load_runtimes(self):
        pass

    def __call__(self, *args, **kwargs):
        return deepcopy(self.command(*args))

    def command(self, noun, verb, *args):
        if noun == 'issue':
            return dict(issues=[dict(id='ticket', status='done')], has_more=False, total=1)
        if verb == 'list':
            return {'project': list(self.items.values()), 'agent': list(self.agents.values()),
                    'workflow': [self.default, *self.flows.values()], 'skill': [self.skill, dict(id='old', name=LEGACY, workspace_id=self.workspace)]}[noun]
        if noun == 'daemon':
            return dict(daemon_id='local', status='running', active_task_count=int(self.busy),
                        resource_wait_task_count=0, pending_terminal_report_count=0, failed_terminal_report_count=0)
        if noun == 'skill':
            return {**self.skill, 'files': [dict(path='agents/openai.yaml', content='version: 1\n')]}
        if noun == 'workflow':
            if verb == 'get':
                return self.flows[args[0]]
            assert verb == 'create'
            self.writes.append('create')
            wid = str(uuid4())
            self.flows[wid] = dict(id=wid, workspace_id=self.workspace, is_default=False, project_ids=[],
                                   name=args[1], description=args[3], steps=json.loads(Path(args[5]).read_text()))
            return self.flows[wid]
        if noun == 'project':
            if verb == 'resource':
                return self.resources[args[1]]
            if verb == 'get':
                return next(p for p in self.items.values() if p['id'] == args[0])
            p = self.command('project', 'get', args[1])
            w = self.flows[p['workflow_id']]
            if args[0] == 'get':
                return dict(workflow=w, project_id=p['id'], uses_default=False)
            if args[-1] == '--dry-run':
                if callback := getattr(self, 'during_preview', None):
                    callback()
                return dict(dry_run=True, plan=dict(affected_issues=int(self.move), required=[],
                                                    total_issues=1, unchanged=[dict(issue_count=1)]))
            if getattr(self, 'fail_switch', False):
                raise CommandError('模拟流程写入中断')
            self.writes.append(p['title'])
            w['project_ids'].remove(p['id'])
            p['workflow_id'] = args[2]
            self.flows[args[2]]['project_ids'].append(p['id'])
            return
        if noun == 'agent':
            if verb == 'get':
                return self.agents[args[0]]
            if verb == 'skills':
                a = self.agents[args[1]]
                if args[0] == 'list':
                    return a['skills']
                self.writes.append('skills')
                a['skills'] = [self.mount(i) for i in args[2].split('=')[1].split(',')]
                return
            assert verb == 'update'
            if self.fail:
                raise CommandError('模拟中断')
            self.writes.append('agent')
            self.agents[args[0]].update(instructions=args[2], description=args[4])
            return
        raise AssertionError((noun, verb))


class TestProjects(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.c = Workspace(Path(temp.name).resolve())

    def deploy(self, *names, apply=True, restore=False, confirm='y', preview=False):
        args = SimpleNamespace(names=names, apply=apply and not restore, restore=restore, preview=preview)
        with patch('builtins.input', return_value=confirm) as prompt, redirect_stdout(StringIO()) as output:
            projects(self.c, args, {}, {}, {SKILL: 1})
            if preview:
                prompt.assert_not_called()
        return output.getvalue()

    def test_preview_cancel_and_implicit_scope_never_adopt(self):
        self.deploy('甲', apply=False)
        self.deploy('甲', confirm='')
        self.deploy(confirm='')
        self.assertEqual(self.c.writes, [])
        self.assertFalse(state_file(self.c).exists())

    def test_restore_preview_describes_exact_scope_without_writes(self):
        self.deploy('甲')
        self.c.writes.clear()
        saved = state_file(self.c).read_bytes()
        text = self.deploy('甲', restore=True, preview=True)
        for term in ('恢复后', '首次登记前', 'Agent 描述', 'Agent 指令', '本机登记', SKILL, LEGACY, '工作流', '保留负责人'):
            self.assertIn(term, text)
        self.assertNotIn('不读取原件', text)
        self.deploy('甲', restore=True, confirm='')
        self.assertEqual(saved, state_file(self.c).read_bytes())
        self.assertEqual(self.c.writes, [])

    def test_no_change_has_one_status_and_no_transition_or_order(self):
        self.deploy('甲', '乙')
        self.c.items['公开项目'] = dict(id='third', title='公开项目', workspace_id=self.c.workspace,
                                       visibility='workspace', workflow_id=None, lead_id=None)
        self.c.default['steps'] = [dict(handler=dict(type='none'))]
        self.c.agents['general'] = dict(
            id='general', name='General', workspace_id=self.c.workspace, instructions='任务',
            description='[workbench agent key: general-task-executor version: 2]', skills=[self.c.mount('new')])
        args = SimpleNamespace(names=[], apply=False, restore=False)
        roles = {'general-task-executor': dict(instructions='任务', workspace_skills=[SKILL], version=2)}
        with redirect_stdout(StringIO()) as output:
            projects(self.c, args, roles, {}, {SKILL: 1})
        for term in ('3 个一致', '当前工作流', '手动指派', '通用执行员', '只读'):
            self.assertIn(term, output.getvalue())
        for term in ('已核对', '运维最后', '执行顺序', '→', '--apply'):
            self.assertNotIn(term, output.getvalue())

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

    def test_serial_install_idempotence_and_scoped_restore(self):
        old = deepcopy(self.c.agents)
        self.deploy('乙', '甲')
        self.assertEqual(self.c.writes, ['create', 'skills', 'agent', 'skills', '乙',
                                         'skills', 'agent', 'skills', '甲'])
        self.assertEqual(state_file(self.c).stat().st_mode & 0o777, 0o600)
        for p in self.c.items.values():
            agent = self.c.agents[p['lead_id']]
            self.assertIn('不读取原件', agent['instructions'])
            self.assertIn('显式 main，默认只读', agent['instructions'])
            self.assertIn(p['id'], agent['instructions'])
            self.assertNotIn(LEGACY, agent['instructions'])
            self.assertEqual(agent_fields(agent)['skills'], ['new'])
            flow = self.c.flows[p['workflow_id']]
            self.assertEqual(flow['steps'][1]['handler'], {'type': 'project_lead'})
            self.assertIn(workflow_marker(declarations()[1]), flow['description'])
        self.c.writes.clear()
        self.deploy()
        self.assertEqual(self.c.writes, [])
        self.deploy('乙', restore=True)
        aid = self.c.items['乙']['lead_id']
        self.assertEqual(old[aid], self.c.agents[aid])
        self.assertEqual(self.c.items['乙']['workflow_id'], '乙')
        self.assertEqual(list(load_state(self.c)['projects']), [self.c.items['甲']['id']])

    def test_choose_by_number_and_preserve_input_order(self):
        with patch('lib.projects.read_selection', side_effect=['2，1', 'y']):
            self.deploy()
        self.assertEqual([n for n in self.c.writes if n in self.c.items], ['乙', '甲'])

    def test_operator_keeps_audit_requirements_and_always_goes_last(self):
        ops = self.c.items['甲']
        ref = self.c.resources[ops['id']][0]
        ref.update(resource_type='github_repo',
                   resource_ref=dict(url='https://github.com/example/feipi-agent-kit', ref='main'))
        a = self.c.agents[ops['lead_id']]
        a['instructions'] += ' example/feipi-agent-kit 独立复核'
        output = self.deploy('甲', '乙')
        self.assertIn('执行顺序  乙 → 甲', output)
        self.assertIn('运维项目排在最后', output)
        self.assertNotIn('排在最后', self.deploy('甲', apply=False))
        self.assertEqual(self.c.writes[-1], '甲')
        self.assertIn('全局配置变更', a['instructions'])
        self.assertIn('独立复核', a['instructions'])
        self.assertNotIn('全局配置变更', self.c.agents[self.c.items['乙']['lead_id']]['instructions'])

    def test_reject_cross_workspace_duplicate_archive_and_missing_original_skill(self):
        a = self.c.agents[self.c.items['甲']['lead_id']]
        self.c.agents['other'] = {**a, 'id': 'other', 'archived_at': 'past'}
        with self.assertRaises(CommandError):
            self.deploy('甲')
        del self.c.agents['other']
        a['workspace_id'] = 'foreign'
        with self.assertRaises(CommandError):
            self.deploy('甲')
        a['workspace_id'] = self.c.workspace
        a['skills'][0]['id'] = 'missing'
        with self.assertRaises(CommandError):
            self.deploy('甲')
        self.assertFalse(self.c.writes)

    def test_wrong_lead_and_extra_handler_fail_before_writes(self):
        self.c.flows['乙']['steps'][2]['handler'] = {'type': 'project_lead'}
        with self.assertRaises(CommandError):
            self.deploy('甲', '乙')
        self.c.items['甲']['lead_id'] = self.c.items['乙']['lead_id']
        with self.assertRaises(CommandError):
            self.deploy('甲')
        self.assertFalse(self.c.writes)

    def test_stops_before_agent_or_project_on_busy_or_required_migration(self):
        self.c.busy = True
        with self.assertRaises(CommandError):
            self.deploy('甲')
        self.assertFalse(self.c.writes)
        self.c.busy, self.c.move = False, True
        with self.assertRaises(CommandError):
            self.deploy('甲', '乙')
        self.assertEqual(self.c.writes, ['create'])
        self.assertEqual(load_state(self.c)['projects'], {})
        self.c.move = False
        self.deploy(confirm='')
        self.assertEqual(self.c.writes, ['create'])

    def test_resume_interrupted_restore_after_each_phase(self):
        for stage in ('fail', 'fail_switch'):
            with self.subTest(stage=stage):
                self.deploy('甲')
                setattr(self.c, stage, True)
                with self.assertRaises(CommandError):
                    self.deploy('甲', restore=True)
                setattr(self.c, stage, False)
                self.deploy('甲', restore=True)
                self.assertEqual(load_state(self.c)['projects'], {})
                self.assertEqual(self.c.items['甲']['workflow_id'], '甲')

    def test_check_other_fixed_handlers_even_when_not_selected(self):
        other = self.c.flows['乙']['steps'][1]
        other['handler']['id'] = self.c.items['甲']['lead_id']
        with self.assertRaises(CommandError):
            self.deploy('甲')
        self.assertFalse(self.c.writes)

    def test_drift_or_new_run_during_dry_run_blocks_agent_writes(self):
        agent = self.c.agents[self.c.items['甲']['lead_id']]
        self.c.during_preview = lambda: agent.update(instructions=agent['instructions'] + ' 新限制')
        with self.assertRaises(CommandError):
            self.deploy('甲')
        self.assertTrue(agent['instructions'].endswith('新限制'))
        self.c.during_preview = lambda: setattr(self.c, 'busy', True)
        with self.assertRaises(CommandError):
            self.deploy('甲')
        self.assertEqual(self.c.writes, ['create'])
        self.assertEqual(load_state(self.c)['projects'], {})

    def test_cancel_pending_install_without_implicit_retry(self):
        self.c.fail = True
        with self.assertRaises(CommandError):
            self.deploy('甲')
        self.c.fail = False
        self.deploy(confirm='')
        self.assertEqual(self.c.writes, ['create', 'skills'])
        self.deploy('甲', restore=True)
        self.assertEqual(load_state(self.c)['projects'], {})
        self.assertEqual(self.c.items['甲']['workflow_id'], '甲')

    def test_resume_after_double_mount_and_refuse_unrelated_changes(self):
        self.c.fail = True
        with self.assertRaises(CommandError):
            self.deploy('甲', '乙')
        self.assertEqual(self.c.writes, ['create', 'skills'])
        self.c.fail = False
        self.deploy('甲')
        self.c.agents[self.c.items['甲']['lead_id']]['instructions'] += '其他编辑'
        with self.assertRaises(CommandError):
            self.deploy('甲', restore=True)
        self.assertNotIn('乙', self.c.writes)
