"""从公开装配入口及 Skill 自带脚本验收 Multica 工程行为。"""
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).with_name('fixtures') / 'native_cli.py'
DELIVERY = ROOT / 'skills/collaboration/feipi-multica-manage-tasks/scripts/delivery.py'
WORKSPACE = '00000000-0000-4000-8000-000000000001'
SECOND_WORKSPACE = '00000000-0000-4000-8000-000000000002'
RUNTIME = '00000000-0000-4000-8003-000000000001'
SECOND_RUNTIME = '00000000-0000-4000-8003-000000000002'
PROJECT = '00000000-0000-4000-8002-000000000001'
AGENT = '00000000-0000-4000-8000-000000000009'
HEAD, MERGE, TIP = ('1' * 40, '2' * 40, '3' * 40)
GENERAL_EXECUTOR = 'General Task Executor'
ENGINEERING_SKILL_ADDITIONS = {
    'feitato-analyst': {'feipi-writing-refine-text', 'feipi-mermaid-generate-diagram', 'feipi-video-read-url'},
    'feitato-implementer': {
        'feipi-mermaid-generate-diagram', 'feipi-drawio-generate-diagram', 'feipi-plantuml-generate-diagram',
        'feipi-image-localize-text', 'feipi-skill-govern',
    },
    'feitato-verifier': {'feipi-interaction-review-output', 'feipi-skill-govern'},
    'feitato-coordinator': {'feipi-interaction-review-output', 'feipi-writing-refine-text'},
}
ENGINEERING_SKILL_EXCLUSIONS = {'feipi-techreport-ppt-skill', 'feipi-xiaohongshu-read-note'}
ROLE_MODES = {role: role.replace('feitato-', 'feitato-mode-') for role in ENGINEERING_SKILL_ADDITIONS}
CONFIRM_EXISTING_AGENTS = 'y\n' * (len(ROLE_MODES) + 1)
WORKER_CONTRACT = 'feitato-worker-contract'
WORKER_PLAYBOOKS = {'pause-safely', 'session-pickup'}
ROLE_PLAYBOOKS = {
    'feitato-analyst': {'investigation', 'trace-forensics'},
    'feitato-implementer': {
        'authoring-a-skill', 'bug-fix', 'feature', 'hillclimb-trial', 'opening-a-pr', 'perf-issue',
        'prototype', 'refactoring', 'runtime-forensics',
    },
    'feitato-verifier': {'eval', 'performance-verification', 'verification', 'visual-parity'},
    'feitato-coordinator': {
        'autonomous-run', 'autopilot-full', 'autopilot-stack', 'babysit', 'hillclimb', 'intake',
        'multi-phase-plan', 'shipping',
    },
}
ROLE_PRINCIPLES = {
    'feitato-analyst': {'principle-experience-first', 'principle-never-block-on-the-human'},
    'feitato-implementer': {'principle-fix-root-causes', 'principle-prove-it-works'},
    'feitato-verifier': {'principle-explain-the-number', 'principle-prove-it-works'},
    'feitato-coordinator': {'principle-never-block-on-the-human', 'principle-prove-it-works'},
}
GENERAL_SKILLS = (
    'feipi-multica-manage-tasks',
    'feipi-writing-refine-text',
    'feipi-interaction-review-output',
    'feipi-mermaid-generate-diagram',
    'feitato-record-task-progress',
)


class MulticaCase(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix='kit-multica-test-')
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name).resolve()
        self.path = self.directory / 'platform.json'
        for name in ('multica', 'gh'):
            executable = self.directory / name
            shutil.copyfile(FIXTURE, executable)
            executable.chmod(0o700)
        self.add_profile('desktop')
        self.env = {key: value for key, value in os.environ.items() if not key.startswith('MULTICA_')}
        self.env.update(HOME=str(self.directory), MULTICA_FIXTURE=str(self.path), MULTICA_FIXTURE_API='1',
                        PYTHONPATH=str(FIXTURE.parent), PATH=str(self.directory) + os.pathsep + os.environ['PATH'])
        self.save({'agents': {}, 'skills': {}, 'properties': {}, 'workflows': {},
                   'squads': {}, 'squad_members': {}, 'writes': [],
                   'tip': TIP, 'comparison': 'ahead',
                   'runtime_skills': [{'provider': 'codex', 'root': 'provider', 'key': 'feitato-mode',
                                       'name': 'feitato-mode', 'can_disable': True},
                                      {'provider': 'codex', 'root': 'provider', 'key': 'feitato-mode-analyst',
                                       'name': 'feitato-mode-analyst', 'can_disable': True},
                                      {'provider': 'codex', 'root': 'provider', 'key': 'kit/structure',
                                       'name': 'feitato-design-code-structure', 'can_disable': True},
                                      {'provider': 'codex', 'root': 'universal', 'key': 'shared/writing',
                                       'name': 'feipi-writing-refine-text', 'can_disable': True},
                                      {'provider': 'codex', 'root': 'provider', 'key': 'shared/slides',
                                       'name': 'feipi-techreport-ppt-skill', 'can_disable': True},
                                      {'provider': 'codex', 'root': 'universal', 'key': 'shared/notes',
                                       'name': 'feipi-xiaohongshu-read-note', 'can_disable': True}],
                   'pr': {'base': {'repo': {'full_name': 'owner/repo'}, 'ref': 'develop'},
                          'head': {'sha': HEAD}, 'state': 'open', 'merged': False, 'merge_commit_sha': MERGE},
                   'issue': {'id': 'issue-id', 'workspace_id': WORKSPACE, 'project_id': PROJECT,
                             'assignee_id': AGENT, 'status': 'in_review',
                             'properties': {'工程交付仓库': 'owner/repo', '工程交付分支': 'develop'}}})

    def add_profile(self, name, *, server='https://multica.invalid', token='test-admin'):
        profile = self.directory / '.multica/profiles' / name
        profile.mkdir(parents=True)
        (profile / 'config.json').write_text(json.dumps({'server_url': server, 'token': token}), encoding='utf-8')

    def save(self, data):
        self.path.write_text(json.dumps(data), encoding='utf-8')

    def state(self):
        return json.loads(self.path.read_text(encoding='utf-8'))

    def run_cli(self, *args, status=0, stdin=''):
        result = subprocess.run(args, cwd=self.directory, env=self.env, input=stdin,
                                capture_output=True, text=True, timeout=40)
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def apply(self, *args, status=0, stdin=''):
        return self.run_cli(str(ROOT / 'workbench'), 'multica', *args, status=status, stdin=stdin)

    def gate(self, *args, status=0):
        return self.run_cli(sys.executable, str(DELIVERY), *args, '--issue', 'T-1', status=status)

    def test_apply_publishes_one_workspace_workflow_without_project_binding(self):
        output = self.apply('apply').stdout
        self.assertTrue(output.startswith(f'发布工作区：Kit 测试工作区（{WORKSPACE}） · CLI profile desktop\n'))
        self.assertNotIn('选择要发布的工作区', output)
        self.assertNotIn('选择目标 runtime', output)
        first = self.state()
        self.assertEqual(len(first['skills']), 54)
        self.assertEqual(len(first['properties']), 3)
        workspace_cli = ('multica', '--workspace-id', WORKSPACE)
        published_agents = json.loads(self.run_cli(*workspace_cli, 'agent', 'list', '--output', 'json').stdout)
        agents = {agent['name']: agent for agent in published_agents}
        self.assertEqual(len(agents), 5)
        general_id = agents[GENERAL_EXECUTOR]['id']
        squad, = first['squads'].values()
        self.assertEqual(squad['name'], '工程协作')
        self.assertEqual(squad['leader_id'], agents['Kit Feitato Coordinator']['id'])
        self.assertRegex(squad['description'], r'\[workbench squad key: kit-engineering\]\n\[workbench squad version: 1\]$')
        self.assertEqual({row['member_id'] for row in first['squad_members'][squad['id']].values()},
                         {agent['id'] for agent in agents.values()} - {general_id})
        self.assertIn(f'工程 Squad 已创建：kit-engineering · 工程协作 v1（{squad["id"]}）', output)
        skills = {skill['name']: skill for skill in first['skills'].values()}
        mode_ids = {skills[mode]['id'] for mode in ('feitato-mode', *ROLE_MODES.values())}
        shared = skills[WORKER_CONTRACT]
        shared_files = {entry['path']: entry['content'] for entry in shared['files']}
        self.assertEqual({path for path in shared_files if path.startswith('playbooks/')},
                         {f'playbooks/{route}.md' for route in WORKER_PLAYBOOKS})
        for path in ('worker.md', 'references/project-tool-boundary.md', 'references/delegation.md',
                     'references/execution-triggers.md', 'references/forensics.md'):
            self.assertIn(path, shared_files)
        self.assertIn('已分派的 Multica 工程阶段', skills['feitato-mode']['content'])
        role_root = ROOT / 'components/multica/runtime/config/agents'
        for declaration in role_root.glob('*/agent.json'):
            settings = json.loads(declaration.read_text(encoding='utf-8'))
            name = settings['name']
            expected = declaration.with_name('instructions.md').read_text(encoding='utf-8').strip()
            self.assertEqual(agents[name]['instructions'], expected, name)
            self.assertEqual(agents[name].get('custom_args'), settings.get('custom_args'), name)
            if name != GENERAL_EXECUTOR:
                role = declaration.parent.name
                mode = ROLE_MODES[role]
                self.assertIn(f'`${mode}`', agents[name]['instructions'], name)
                mounted = {item['id'] for item in agents[name]['skills'] if item.get('enabled')}
                self.assertEqual(mode_ids & mounted, {skills[mode]['id']}, name)
                self.assertIn(shared['id'], mounted, name)
                entry = skills[mode]['content']
                files = {item['path']: item['content'] for item in skills[mode]['files']}
                playbooks = {f'playbooks/{route}.md' for route in ROLE_PLAYBOOKS[role]}
                self.assertEqual(playbooks, {path for path in files if path.startswith('playbooks/')}, name)
                self.assertEqual(playbooks, set(re.findall(r'\]\((playbooks/[^)]+)\)', entry)), name)
                published = {'SKILL.md': entry, **{path: text for path, text in files.items()
                                                   if path.startswith(('playbooks/', 'references/'))}}
                for path, text in published.items():
                    for link in re.findall(r'\]\(([^)]+\.md)\)', text):
                        target = posixpath.normpath(posixpath.join(posixpath.dirname(path), link))
                        self.assertIn(target, published, (mode, path, link))
                calls = set(re.findall(r'\$(?:feipi|feitato|principle)-[a-z0-9-]+', '\n'.join(published.values())))
                active = {f'${skill_name}' for skill_name, skill in skills.items() if skill['id'] in mounted}
                self.assertLessEqual(calls, active, (mode, sorted(calls - active)))
                self.assertLessEqual({f'${principle}' for principle in ROLE_PRINCIPLES[role]}, calls, mode)
        excluded = {(root, key) for root in ('provider', 'universal') for key in ('shared/slides', 'shared/notes')}
        parent_blocked = excluded | {(root, 'feitato-mode') for root in ('provider', 'universal')}
        analyst_blocked = parent_blocked | {(root, 'kit/structure') for root in ('provider', 'universal')}
        peer_mode = {(root, 'feitato-mode-analyst') for root in ('provider', 'universal')}
        fully_blocked = excluded | {(root, key) for root in ('provider', 'universal')
                                    for key in ('feitato-mode', 'kit/structure', 'shared/writing')} | peer_mode
        expected_disabled = {GENERAL_EXECUTOR: fully_blocked,
                             'Kit Feitato Analyst': analyst_blocked,
                             'Kit Feitato Implementer': parent_blocked | peer_mode}
        for name, agent in agents.items():
            disabled = {(item['root'], item['key']) for item in agent.get('disabled_runtime_skills', [])}
            self.assertEqual(disabled, expected_disabled.get(name, analyst_blocked | peer_mode), name)
        names = {skill['id']: skill['name'] for skill in first['skills'].values()}
        self.assertEqual({names[row['id']] for row in agents[GENERAL_EXECUTOR]['skills']}, set(GENERAL_SKILLS))
        analyst = {names[row['id']] for row in agents['Kit Feitato Analyst']['skills']}
        verifier = {names[row['id']] for row in agents['Kit Feitato Verifier']['skills']}
        self.assertIn('feitato-teach-code', analyst)
        self.assertIn('feitato-verify-benchmarks', verifier)
        self.assertNotIn('feitato-teach-code', verifier)
        self.assertNotIn('feitato-review-code-comments', verifier)
        self.assertIn('principle-guard-the-context-window', analyst & verifier)
        workflow_id, = first['workflows']
        workflow = json.loads(self.run_cli(*workspace_cli, 'workflow', 'get', workflow_id, '--output', 'json').stdout)
        self.assertNotIn('project_ids', workflow)
        self.assertNotIn(general_id, {(step.get('handler') or {}).get('id') for step in workflow['steps']})
        self.assertTrue(workflow['description'].endswith('\n\n[workbench workflow key: kit-engineering]'))
        task_skill = skills['feipi-multica-manage-tasks']
        task_files = {item['path'] for item in task_skill['files']}
        steps = {step['status_key']: step for step in workflow['steps']}
        self.assertEqual(list(steps), ['backlog', 'todo', 'in_progress', 'in_review', 'started_2',
                                       'blocked', 'done', 'cancelled'])
        for status, role, next_status, back_status, playbook in (
            ('todo', 'analyst', 'in_progress', 'backlog', 'investigation'),
            ('in_progress', 'implementer', 'in_review', 'todo', None),
            ('in_review', 'verifier', 'started_2', 'in_progress', 'verification'),
            ('started_2', 'coordinator', 'done', 'in_review', 'shipping'),
        ):
            with self.subTest(status=status):
                step = steps[status]
                agent = agents[f'Kit Feitato {role.title()}']
                self.assertEqual(step['handler'], {'type': 'agent', 'id': agent['id']})
                self.assertEqual((step['next_status_key'], step['back_status_key']), (next_status, back_status))
                self.assertIn(task_skill['id'], {item['id'] for item in agent['skills'] if item.get('enabled')})

                instructions = step['instructions']
                skill_call = r'`\$([a-z0-9-]+)`'
                role_calls = re.findall(skill_call, agent['instructions'])
                self.assertEqual(role_calls, [WORKER_CONTRACT, ROLE_MODES[f'feitato-{role}']])
                calls = list(re.finditer(skill_call, instructions))[:3]
                self.assertEqual([call[1] for call in calls], [*role_calls, task_skill['name']])
                worker_call, mode_call, task_call = calls
                worker_read = instructions[worker_call.end():mode_call.start()]
                mode_read = instructions[mode_call.end():task_call.start()]
                task_read = instructions[task_call.end():]
                self.assertRegex(worker_read, r'完整读[^。]*`SKILL\.md`[^。]*`worker\.md`')
                self.assertRegex(mode_read, r'完整读[^。]*`SKILL\.md`[^。]*完整读命中的 Playbook')
                if playbook:
                    route = f'playbooks/{playbook}.md'
                    self.assertIn(route, mode_read)
                    self.assertIn(route, {item['path'] for item in skills[role_calls[1]]['files']})
                else:
                    self.assertIn('按来件选路', mode_read)

                templates = [f'templates/{role}-handoff.md']
                if role == 'analyst':
                    templates.append('templates/task.md')
                self.assertRegex(task_read, r'完整读[^。]*`SKILL\.md`')
                for template in templates:
                    self.assertIn(template, task_files)
                    self.assertIn(f'`{template}`', task_read)
                _, publication, handoff = task_read.partition('「回复与发布材料」静默发布并读回')
                self.assertTrue(publication, status)
                if role == 'coordinator':
                    self.assertIn('「核实合入」结卡', handoff)
                    self.assertIn('按 back_status_key 退回重验', handoff)
                else:
                    self.assertIn('「推进与退回」', handoff)
        merge = steps['started_2']
        self.assertIn('--until-pr checks --mode once', merge['instructions'])
        self.assertIn('原生子任务完成事件', merge['instructions'])
        steady = {**first, 'forbid_skill_details': True, 'forbid_agent_skill_details': True}
        self.save(steady)
        declined = self.apply('apply').stdout
        self.assertEqual(declined.count('已取消替换 Agent'), len(agents))
        self.assertEqual(self.state(), steady)
        self.assertIn('工程 Squad 已同步', self.apply('apply', stdin=CONFIRM_EXISTING_AGENTS).stdout)
        self.assertEqual(self.state(), steady)
        self.save(first)

        drifted = self.state()
        drifted['workflows'][workflow['id']]['name'] = '线上改过的名称'
        drifted['workflows'][workflow['id']]['description'] = '旧 Workflow 说明\n\n[workbench workflow key: kit-engineering]'
        verifier_id = agents['Kit Feitato Verifier']['id']
        verifier_mounts = drifted['agents'][verifier_id]['skills']
        next(item for item in verifier_mounts if item['id'] == skills['feitato-mode-verifier']['id'])['id'] = (
            skills['feitato-mode']['id'])
        drifted['agents'][verifier_id]['disabled_runtime_skills'].append(
            {'runtime_id': RUNTIME, 'provider': 'codex', 'root': 'universal', 'key': 'shared/writing',
             'name': 'feipi-writing-refine-text', 'plugin': ''})
        self.save(drifted)
        self.apply('apply', stdin=CONFIRM_EXISTING_AGENTS)
        repaired = self.state()
        self.assertEqual(repaired['workflows'], first['workflows'])
        self.assertEqual(repaired['agents'], first['agents'])
        self.assertEqual(repaired['writes'][len(first['writes']):],
                         [['skills', verifier_id], ['enable-skill', verifier_id, 'shared/writing'],
                          ['update-workflow', workflow['id']]])

        baseline = self.state()
        receipts = self.directory / f'.multica/profiles/desktop/kit-skill-releases-{WORKSPACE}.json'
        receipts.unlink()
        self.apply('apply', stdin=CONFIRM_EXISTING_AGENTS)
        self.assertEqual(self.state(), baseline)

    def test_apply_adopts_existing_squad_then_repairs_drift_by_key(self):
        initial = self.state()
        squad_id = '00000000-0000-4000-8004-000000000009'
        initial['squads'][squad_id] = {'id': squad_id, 'workspace_id': WORKSPACE, 'name': '工程协作',
                                        'description': '旧小队', 'leader_id': AGENT, 'handoff_mode': 'direct'}
        initial['squad_members'][squad_id] = {
            f'agent:{AGENT}': {'squad_id': squad_id, 'member_id': AGENT, 'member_type': 'agent', 'role': 'leader'},
        }
        initial['fail_squad_member'] = 'add'
        self.save(initial)
        self.assertIn('squad member 失败', self.apply('apply', status=1).stderr)
        partial = self.state()
        self.assertNotEqual(partial['squads'][squad_id]['leader_id'], AGENT)
        self.assertEqual(partial['squads'][squad_id]['description'], '旧小队')
        self.assertIn(f'agent:{AGENT}', partial['squad_members'][squad_id])
        del partial['fail_squad_member']
        self.save(partial)
        output = self.apply('apply', stdin=CONFIRM_EXISTING_AGENTS).stdout
        self.assertIn(f'工程 Squad 已更新：kit-engineering · 工程协作 v1（{squad_id}）', output)
        applied = self.state()
        self.assertEqual(list(applied['squads']), [squad_id])
        self.assertEqual(applied['squads'][squad_id]['handoff_mode'], 'leader')
        self.assertEqual(len(applied['squad_members'][squad_id]), 4)
        self.assertNotIn(f'agent:{AGENT}', applied['squad_members'][squad_id])
        self.assertLess(applied['writes'].index(['update-squad', squad_id]),
                        applied['writes'].index(['remove-squad-member', AGENT]))

        drifted = self.state()
        drifted['squads'][squad_id]['name'] = '线上临时名称'
        member = next(iter(drifted['squad_members'][squad_id].values()))
        member['role'] = '过期职责'
        self.save(drifted)
        self.apply('apply', stdin=CONFIRM_EXISTING_AGENTS)
        repaired = self.state()
        self.assertEqual(repaired['squads'], applied['squads'])
        self.assertEqual(repaired['squad_members'], applied['squad_members'])
        self.assertEqual(repaired['writes'][len(applied['writes']):],
                         [['set-role-squad-member', member['member_id']], ['update-squad', squad_id]])

        repaired['squads'][squad_id]['description'] = repaired['squads'][squad_id]['description'].replace(
            '[workbench squad version: 1]', '[workbench squad version: 2]')
        self.save(repaired)
        self.assertIn('已发布 v2', self.apply('apply', status=1, stdin=CONFIRM_EXISTING_AGENTS).stderr)
        self.assertEqual(self.state(), repaired)

    def test_apply_adopts_legacy_uuid_even_when_declaration_is_renamed(self):
        runtime = self.directory / 'components/multica/runtime'
        shutil.copytree(ROOT / 'components/multica/runtime', runtime)
        for relative in ('skills', 'assets/skill-icons'):
            shutil.copytree(ROOT / relative, self.directory / relative, symlinks=True)
        (self.directory / 'scripts').mkdir()
        for relative in ('workbench', 'scripts/package_skill.py', 'LICENSE', 'THIRD-PARTY-NOTICES'):
            shutil.copyfile(ROOT / relative, self.directory / relative)
        path = runtime / 'config/workflows/engineering.json'
        definition = json.loads(path.read_text(encoding='utf-8'))
        legacy_id = '00000000-0000-4000-8001-000000000009'
        initial = self.state()
        initial['workflows'][legacy_id] = {
            'id': legacy_id, 'workspace_id': WORKSPACE,
            'name': 'Feipi Agent Kit · 原生审查与交付', 'description': '', 'steps': [],
        }
        self.save(initial)
        self.run_cli(sys.executable, str(runtime / 'main.py'), 'apply')
        configured = self.state()
        self.assertEqual(set(configured['workflows']), {legacy_id})
        self.assertEqual(configured['workflows'][legacy_id]['name'], definition['name'])
        self.assertEqual([entry for entry in configured['writes'] if entry[0].endswith('-workflow')],
                         [['update-workflow', legacy_id]])

        definition['name'] = '再次改名'
        path.write_text(json.dumps(definition), encoding='utf-8')
        self.run_cli(sys.executable, str(runtime / 'main.py'), 'apply', stdin=CONFIRM_EXISTING_AGENTS)
        self.assertEqual(set(self.state()['workflows']), {legacy_id})
        self.assertEqual(self.state()['workflows'][legacy_id]['name'], definition['name'])

        before = self.state()
        skill = 'feipi-multica-manage-tasks'
        source = self.directory / f'skills/collaboration/{skill}'
        metadata = source / 'agents/openai.yaml'
        header, _, rest = metadata.read_text(encoding='utf-8').partition('\n')
        version = int(header.split(':', 1)[1]) + 1
        metadata.write_text(f'version: {version}\n{rest}', encoding='utf-8')
        self.run_cli(sys.executable, str(runtime / 'main.py'), 'apply', stdin=CONFIRM_EXISTING_AGENTS)
        after = self.state()
        self.assertEqual(after['writes'][len(before['writes']):], [['import', skill]])
        self.assertEqual(after['skills'][skill]['revision'], before['skills'][skill]['revision'] + 1)
        published = next(item['content'] for item in after['skills'][skill]['files']
                         if item['path'] == 'agents/openai.yaml')
        self.assertTrue(published.startswith(f'version: {version}\n'))

        with (source / 'SKILL.md').open('a', encoding='utf-8') as file:
            file.write('\n测试正文变化，发布版本保持原样。\n')
        self.run_cli(sys.executable, str(runtime / 'main.py'), 'apply', stdin=CONFIRM_EXISTING_AGENTS)
        self.assertEqual(self.state(), after)

        before = self.state()
        definition['schema_version'] = 2
        path.write_text(json.dumps(definition), encoding='utf-8')
        result = self.run_cli(sys.executable, str(runtime / 'main.py'), 'apply', status=1)
        self.assertIn('schema_version 有误', result.stderr)
        self.assertNotIn('发布工作区', result.stdout)
        self.assertEqual(self.state(), before)

    def test_apply_uses_only_the_selected_workspace(self):
        self.add_profile('team')
        first = {'id': WORKSPACE, 'runtimes': [RUNTIME]}
        second = {'id': SECOND_WORKSPACE, 'runtimes': [SECOND_RUNTIME]}
        initial = self.state()
        initial.update(
            daemon_workspaces={'desktop': [first, second], 'team': [second, first]},
            workspace_names=[{'id': WORKSPACE, 'name': '个人工作区'},
                             {'id': SECOND_WORKSPACE, 'name': '研发工作区'},
                             {'id': '00000000-0000-4000-8000-000000000003', 'name': '未连接工作区'}],
            expected_workspace=SECOND_WORKSPACE,
            expected_runtime=SECOND_RUNTIME,
            expected_profile='desktop',
        )
        self.save(initial)
        cancelled = self.apply('apply', status=1)
        self.assertIn('未选择工作区，发布已取消', cancelled.stderr)
        self.assertEqual(self.state(), initial)

        output = self.apply('apply', stdin='9\n2\n').stdout
        self.assertIn('1. 个人工作区', output)
        self.assertIn(f'2. 研发工作区（{SECOND_WORKSPACE}） · CLI profile desktop, team', output)
        self.assertNotIn('未连接工作区', output)
        self.assertIn('请输入 1 到 2 之间的序号', output)
        self.assertIn(f'发布工作区：研发工作区（{SECOND_WORKSPACE}）', output)
        state = self.state()
        workflow, = state['workflows'].values()
        self.assertEqual(workflow['workspace_id'], SECOND_WORKSPACE)
        self.assertEqual({agent['runtime_id'] for agent in state['agents'].values()}, {SECOND_RUNTIME})

    def test_apply_uses_the_selected_profiles_credentials(self):
        self.add_profile('team', server='https://team.multica.invalid', token='team-admin')
        initial = self.state()
        initial.update(
            daemon_workspaces={'desktop': [{'id': WORKSPACE, 'runtimes': [RUNTIME]}],
                               'team': [{'id': WORKSPACE, 'runtimes': [RUNTIME]}]},
            daemon_servers={'team': 'https://team.multica.invalid'},
            workspace_names=[{'id': WORKSPACE, 'slug': 'team-workspace'}],
            expected_profile='team',
            expected_host='team.multica.invalid',
            expected_token='team-admin',
            fail_inventory=True,
        )
        self.save(initial)
        result = self.apply('apply', stdin='2\n', status=1)
        self.assertIn(f'1. 工作区名称未取得（{WORKSPACE}） · CLI profile desktop', result.stdout)
        unknown_workspace = f'工作区名称未取得（{WORKSPACE}） · CLI profile team'
        self.assertIn(f'2. {unknown_workspace}', result.stdout)
        self.assertIn(f'发布工作区：{unknown_workspace}', result.stdout)
        self.assertIn('无法取得目标 runtime 的本机 Skill 清单', result.stderr)
        self.assertEqual(self.state(), initial)

    def test_apply_merges_duplicate_profiles_for_one_workspace_and_runtime(self):
        self.add_profile('team', token='team-admin')
        connected = [{'id': WORKSPACE, 'runtimes': [RUNTIME]}]
        initial = self.state()
        initial['daemon_workspaces'] = {'desktop': connected, 'team': connected}
        initial['expected_profile'] = 'desktop'
        self.save(initial)

        output = self.apply('apply').stdout
        self.assertNotIn('选择要发布的工作区', output)
        self.assertNotIn('选择目标 runtime', output)
        self.assertIn(f'发布工作区：Kit 测试工作区（{WORKSPACE}） · CLI profile desktop', output)
        self.assertEqual({agent['runtime_id'] for agent in self.state()['agents'].values()}, {RUNTIME})

    def test_apply_uses_an_equivalent_profile_if_runtime_lookup_fails(self):
        self.add_profile('team', token='team-admin')
        connected = [{'id': WORKSPACE, 'runtimes': [RUNTIME]}]
        initial = self.state()
        initial.update(daemon_workspaces={'desktop': connected, 'team': connected},
                       runtime_list_profiles=['desktop', 'team'], failed_runtime_profiles=['desktop'],
                       expected_profile='team', expected_token='team-admin')
        self.save(initial)

        output = self.apply('apply').stdout
        self.assertNotIn('选择要发布的工作区', output)
        self.assertNotIn('选择目标 runtime', output)
        self.assertIn(f'发布工作区：Kit 测试工作区（{WORKSPACE}） · CLI profile team', output)
        self.assertEqual({agent['runtime_id'] for agent in self.state()['agents'].values()}, {RUNTIME})

    def test_apply_uses_the_chosen_runtime_for_inventory_and_new_agents(self):
        self.add_profile('team', token='team-admin')
        team_runtime, other_workspace, offline, remote, claude = (
            f'00000000-0000-4000-8003-{number:012}' for number in range(3, 8))
        first = {'id': RUNTIME, 'name': 'Codex', 'provider': 'codex', 'runtime_mode': 'local',
                 'workspace_id': WORKSPACE, 'status': 'online'}
        initial = self.state()
        initial.update(
            daemon_workspaces={'desktop': [{'id': WORKSPACE, 'runtimes': [
                RUNTIME, SECOND_RUNTIME, other_workspace, offline, remote, claude]}],
                               'team': [{'id': WORKSPACE, 'runtimes': [RUNTIME, team_runtime]}]},
            runtime_rows=[first, dict(first, id=SECOND_RUNTIME), dict(first, id=team_runtime),
                          dict(first, id=other_workspace, workspace_id=SECOND_WORKSPACE),
                          dict(first, id=offline, status='offline'), dict(first, id=remote, runtime_mode='remote'),
                          dict(first, id=claude, provider='claude')],
            runtime_list_profiles=['desktop', 'team'],
            expected_profile='desktop',
            expected_runtime=SECOND_RUNTIME,
            admin_requests=[],
        )
        self.save(initial)
        cancelled = self.apply('apply', status=1)
        self.assertIn('未选择 runtime，发布已取消', cancelled.stderr)
        self.assertEqual(self.state(), initial)

        output = self.apply('apply', stdin='9\n2\n').stdout
        self.assertNotIn('选择要发布的工作区', output)
        self.assertIn(f'  1. Codex（{RUNTIME}）', output.splitlines())
        self.assertIn(f'  2. Codex（{SECOND_RUNTIME}）', output.splitlines())
        self.assertIn(f'  3. Codex（{team_runtime}）', output.splitlines())
        self.assertEqual(output.count(RUNTIME), 1)
        self.assertIn('请输入 1 到 3 之间的序号', output)
        for excluded in (other_workspace, offline, remote, claude):
            self.assertNotIn(excluded, output)

        published = self.state()
        inventory = [path for method, path in published['admin_requests'] if method == 'POST']
        self.assertEqual(inventory, [f'/api/runtimes/{SECOND_RUNTIME}/local-skills'])
        self.assertEqual({agent['runtime_id'] for agent in published['agents'].values()}, {SECOND_RUNTIME})

        initial.update(expected_profile='team', expected_token='team-admin', expected_runtime=team_runtime)
        self.save(initial)
        output = self.apply('apply', stdin='3\n').stdout
        self.assertIn(f'发布工作区：Kit 测试工作区（{WORKSPACE}） · CLI profile team', output)
        self.assertEqual({agent['runtime_id'] for agent in self.state()['agents'].values()}, {team_runtime})

    def test_apply_stops_before_inventory_and_writes_when_no_runtime_matches(self):
        initial = self.state()
        initial.update(runtime_rows=[], admin_requests=[])
        self.save(initial)
        result = self.apply('apply', status=1)
        self.assertIn('当前 daemon 和所选工作区没有符合条件的在线本地 Codex runtime', result.stderr)
        self.assertEqual(self.state(), initial)

    def test_apply_confirms_same_name_agents_individually_and_rebinds_the_accepted_agent(self):
        initial = self.state()
        analyst_id = '00000000-0000-4000-8000-000000000010'
        coordinator_id = '00000000-0000-4000-8000-000000000011'
        for agent_id, name in ((analyst_id, 'Kit Feitato Analyst'), (coordinator_id, 'Kit Feitato Coordinator'),
                               (AGENT, GENERAL_EXECUTOR.lower())):
            initial['agents'][agent_id] = {'id': agent_id, 'name': name, 'workspace_id': WORKSPACE,
                                           'runtime_id': SECOND_RUNTIME, 'instructions': '原有配置'}
        for agent_id, skill, version in ((analyst_id, ROLE_MODES['feitato-analyst'], 999),
                                         (coordinator_id, ROLE_MODES['feitato-coordinator'], 1)):
            initial['skills'][skill] = {'id': skill, 'name': skill, 'workspace_id': WORKSPACE, 'updated_at': '1',
                                        'files': [{'path': 'agents/openai.yaml', 'content': f'version: {version}\n'}]}
            initial['agents'][agent_id]['skills'] = [{'id': skill, 'enabled': True}]
        self.save(initial)
        output = self.apply('apply', stdin='\nn\nYES\n').stdout
        self.assertEqual(output.count('替换配置？[y/N]'), 3)
        self.assertIn(f'切换 runtime {SECOND_RUNTIME} → {RUNTIME}', output)
        self.assertIn('工程 Squad 已跳过', output)
        self.assertIn('工程 Workflow 已跳过', output)

        saved = self.state()
        for agent_id in (analyst_id, coordinator_id):
            self.assertEqual(saved['agents'][agent_id], initial['agents'][agent_id])
        for skill in initial['skills']:
            self.assertEqual(saved['skills'][skill], initial['skills'][skill])
        self.assertEqual(len(saved['agents']), 5)
        self.assertEqual(saved['agents'][AGENT]['name'], GENERAL_EXECUTOR)
        self.assertEqual(saved['agents'][AGENT]['runtime_id'], RUNTIME)
        self.assertNotEqual(saved['agents'][AGENT]['instructions'], '原有配置')
        self.assertIn(['update', AGENT], saved['writes'])
        self.assertFalse(saved['squads'])
        self.assertFalse(saved['workflows'])

    def test_apply_rechecks_confirmed_agents_before_workspace_writes(self):
        initial = self.state()
        initial['agents'][AGENT] = {'id': AGENT, 'name': GENERAL_EXECUTOR, 'workspace_id': WORKSPACE,
                                    'runtime_id': RUNTIME, 'instructions': '原有配置', 'updated_at': '确认前'}
        initial['change_agent_during_inventory'] = AGENT
        self.save(initial)
        result = self.apply('apply', status=1, stdin='y\n')
        self.assertIn(f'Agent 在确认后发生变化，请重新运行 apply：{GENERAL_EXECUTOR}', result.stderr)
        initial['agents'][AGENT]['updated_at'] = '清单查询期间更新'
        self.assertEqual(self.state(), initial)

    def test_apply_restores_an_archived_agent_after_updating_its_configuration(self):
        initial = self.state()
        initial['agents'][AGENT] = {
            'id': AGENT, 'name': GENERAL_EXECUTOR, 'workspace_id': WORKSPACE,
            'runtime_id': RUNTIME, 'instructions': '归档前的配置', 'archived_at': '2026-01-01',
        }
        self.save(initial)
        output = self.apply('apply', stdin='y\n').stdout
        self.assertIn('已归档，替换后恢复', output)
        saved = self.state()
        self.assertIsNone(saved['agents'][AGENT]['archived_at'])
        self.assertNotEqual(saved['agents'][AGENT]['instructions'], '归档前的配置')
        self.assertLess(saved['writes'].index(['skills', AGENT]), saved['writes'].index(['restore', AGENT]))

    def test_apply_rejects_ambiguous_same_name_agents_before_writing(self):
        initial = self.state()
        for number in (9, 10):
            agent_id = f'00000000-0000-4000-8000-{number:012}'
            initial['agents'][agent_id] = {'id': agent_id, 'name': GENERAL_EXECUTOR, 'workspace_id': WORKSPACE,
                                           'runtime_id': RUNTIME}
        self.save(initial)
        result = self.apply('apply', status=1, stdin='y\n')
        self.assertIn(f'无法确定替换对象：{GENERAL_EXECUTOR}', result.stderr)
        self.assertNotIn('替换配置？', result.stdout)
        self.assertEqual(self.state(), initial)

    def test_preview_uses_local_mount_list_without_platform_writes(self):
        before = self.state()
        roles = json.loads(self.apply('apply', '--preview').stdout)
        allowed = {name for row in roles.values() for name in row['workspace_skills']}
        self.assertEqual(len(allowed), 53)
        self.assertEqual(roles.pop('general-task-executor'), {
            'version': 1,
            'name': GENERAL_EXECUTOR,
            'workspace_skills': list(GENERAL_SKILLS),
            'inherit_runtime_skills': False,
            'forbidden': [],
        })
        added = set().union(*ENGINEERING_SKILL_ADDITIONS.values())
        for key, role in roles.items():
            self.assertEqual(set(role['workspace_skills']) & added, ENGINEERING_SKILL_ADDITIONS[key], key)
            self.assertLessEqual(ENGINEERING_SKILL_EXCLUSIONS, set(role['forbidden']), key)
            self.assertEqual(set(role), {'version', 'name', 'workspace_skills',
                                         'inherit_runtime_skills', 'forbidden'})
            self.assertTrue(role['inherit_runtime_skills'])
            self.assertTrue(role['forbidden'])
            self.assertFalse(set(role['forbidden']) & set(role['workspace_skills']))
            self.assertIn(ROLE_MODES[key], role['workspace_skills'])
            self.assertLessEqual({'feitato-mode', *ROLE_MODES.values()} - {ROLE_MODES[key]},
                                 set(role['forbidden']), key)
        self.assertEqual({role['version'] for role in roles.values()}, {4})
        self.assertEqual(self.state(), before)

    def test_role_playbooks_cover_the_parent_routes_and_worker_contract(self):
        root = ROOT / 'skills/feitato'
        parent = root / 'feitato-mode'
        parent_routes = {path.stem for path in (parent / 'playbooks').glob('*.md')}
        remaining_in_parent = {'worktree-cleanup'}
        mapped = set.union(*ROLE_PLAYBOOKS.values()) | WORKER_PLAYBOOKS | remaining_in_parent
        self.assertEqual(parent_routes - mapped, set())
        migration = (ROOT / 'components/multica/maintenance/feitato-mode-migration.md').read_text(encoding='utf-8')
        self.assertEqual(parent_routes, set(re.findall(r'^\| ([a-z][a-z-]*) \|', migration, re.M)))

        skill_id = r'\$((?:feipi|feitato|principle)-[a-z0-9-]+)'
        original_index = (parent / 'SKILL.md').read_text(encoding='utf-8').split('## 原则索引', 1)[1]
        original_principles = set(re.findall(skill_id, original_index.split('## 派工与回接', 1)[0]))
        worker = root / WORKER_CONTRACT
        shared_docs = [worker / 'SKILL.md', worker / 'worker.md', *worker.glob('playbooks/*.md'),
                       *worker.glob('references/*.md')]
        shared_calls = set(re.findall(skill_id, '\n'.join(path.read_text(encoding='utf-8')
                                                        for path in shared_docs)))
        routed = set(shared_calls)
        roles = json.loads(self.apply('apply', '--preview').stdout)
        for role, mode in ROLE_MODES.items():
            role_skills = set(roles[role]['workspace_skills'])
            self.assertLessEqual(shared_calls | {WORKER_CONTRACT}, role_skills, role)
            entry = (root / mode / 'SKILL.md').read_text(encoding='utf-8')
            index = entry.split('## 本席原则索引', 1)[1]
            calls = set(re.findall(skill_id, index))
            self.assertLessEqual(calls, role_skills, role)
            routed.update(calls)
            instructions = ROOT / 'components/multica/runtime/config/agents' / role / 'instructions.md'
            instructions = instructions.read_text(encoding='utf-8')
            self.assertLess(instructions.index(WORKER_CONTRACT), instructions.index(mode), role)
        self.assertLessEqual(original_principles, routed)

    def test_apply_updates_field_description_without_recreating_the_field(self):
        state = self.state()
        state['properties']['工程交付分支'] = {
            'id': 'existing-field', 'name': '工程交付分支', 'type': 'text',
            'description': '旧字段说明',
        }
        self.save(state)
        self.apply('apply')
        field = self.state()['properties']['工程交付分支']
        self.assertEqual(field['id'], 'existing-field')
        self.assertEqual(field['description'], '工单确认的实际 PR 目标分支')

    def test_apply_requires_an_admin_terminal_and_running_daemon(self):
        initial = self.state()
        initial['stopped'] = True
        self.save(initial)
        self.apply('apply', status=1)
        self.assertEqual(self.state(), initial)
        self.env['MULTICA_TASK_ENV_FILE'] = str(self.directory / 'task-env')
        self.assertIn('管理员终端', self.apply('apply', status=1).stderr)
        self.assertEqual(self.state(), initial)

    def test_apply_stops_before_writes_when_skill_inventory_fails(self):
        initial = self.state()
        initial['fail_inventory'] = True
        self.save(initial)
        self.apply('apply', status=1)
        self.assertEqual(self.state(), initial)

    def test_gate_refuses_wrong_branch_or_role_and_open_candidate_cannot_close(self):
        self.env.update(MULTICA_TASK_ENV_FILE=str(self.directory / 'task-env'),
                        MULTICA_WORKSPACE_ID=WORKSPACE, MULTICA_AGENT_ID=AGENT)
        review = ('review', '--pr', '9', '--head', HEAD)
        state = self.state()
        state['pr']['base']['ref'] = 'main'
        self.save(state)
        self.assertIn('PR 目标不匹配', self.gate(*review, status=1).stderr)
        self.assertEqual(self.state(), state)
        state['pr']['base']['ref'] = 'develop'
        state['issue']['assignee_id'] = 'different-agent'
        self.save(state)
        self.assertIn('其他角色', self.gate(*review, status=1).stderr)
        state['issue']['assignee_id'] = AGENT
        self.save(state)
        self.assertEqual(json.loads(self.gate(*review).stdout)['status'], 'started_2')
        state = self.state()
        self.assertIn('尚无实际合入', self.gate('close', status=1).stderr)
        self.assertEqual(self.state(), state)
        state['pr']['merged'] = True
        state['comparison'] = 'diverged'
        self.save(state)
        self.assertIn('无法到达合入提交', self.gate('close', status=1).stderr)
        state['comparison'] = 'ahead'
        self.save(state)
        self.assertEqual(json.loads(self.gate('close').stdout)['status'], 'done')
        self.assertEqual(self.state()['issue']['status'], 'done')
