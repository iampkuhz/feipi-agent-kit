"""从公开装配入口及 Skill 自带脚本验收 Multica 工程行为。"""
from copy import deepcopy
import json
import os
from pathlib import Path
import posixpath
import re
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).with_name('fixtures') / 'native_cli.py'
DELIVERY = ROOT / 'skills/collaboration/feipi-multica-operations/scripts/delivery.py'
WORKSPACE = '00000000-0000-4000-8000-000000000001'
SECOND_WORKSPACE = '00000000-0000-4000-8000-000000000002'
RUNTIME = '00000000-0000-4000-8003-000000000001'
SECOND_RUNTIME = '00000000-0000-4000-8003-000000000002'
PROJECT = '00000000-0000-4000-8002-000000000001'
AGENT = '00000000-0000-4000-8000-000000000009'
HEAD, MERGE, TIP = ('1' * 40, '2' * 40, '3' * 40)
GENERAL_EXECUTOR = 'General Task Executor'
MAINTAINER = '项目维护员'
MANAGER = 'Multica Requirements Manager'
INTAKE_SKILLS = ['feipi-multica-manage-requirements', 'feipi-requirements-define-scope', 'feipi-multica-operations']
ENGINEERING_VERSION = 12
GENERAL_VERSION = 4
ENGINEERING_SKILL_ADDITIONS = {
    'feitato-analyst': {'feipi-writing-compose-text', 'feipi-mermaid-generate-diagram', 'feipi-video-read-url'},
    'feitato-implementer': {
        'feipi-mermaid-generate-diagram', 'feipi-drawio-generate-diagram', 'feipi-plantuml-generate-diagram',
        'feipi-image-localize-text', 'feipi-skill-govern', 'feipi-writing-compose-text',
    },
    'feitato-verifier': {'feipi-interaction-review-output', 'feipi-skill-govern'},
    'feitato-coordinator': {'feipi-interaction-review-output', 'feipi-writing-compose-text'},
}
ENGINEERING_SKILL_EXCLUSIONS = {'feipi-techreport-ppt-skill', 'feipi-xiaohongshu-read-note', 'feipi-writing-refine-text'}
ROLE_MODES = {role: role.replace('feitato-', 'feitato-mode-') for role in ENGINEERING_SKILL_ADDITIONS}
CONFIRM_NEW = '\n' * 4 + 'y\n'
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
    'feipi-multica-operations',
    'feipi-writing-compose-text',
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
        self.env.update(HOME=str(self.directory), MULTICA_FIXTURE=str(self.path), MULTICA_FIXTURE_API='inline',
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
                                       'name': 'feipi-writing-compose-text', 'can_disable': True},
                                      {'provider': 'codex', 'root': 'provider', 'key': 'legacy/writing',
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

    def apply(self, *args, status=0, stdin=CONFIRM_NEW):
        return self.run_cli(str(ROOT / 'workbench'), 'multica', *args, status=status, stdin=stdin)

    def install(self, *, status=0, stdin=CONFIRM_NEW, workspace=''):
        return self.apply('apply', status=status, stdin=workspace + stdin)

    def install_operations(self):
        name = 'feipi-multica-operations'
        catalog = ROOT / 'components/multica/runtime/config/workspace-skills.json'
        number = sorted(json.loads(catalog.read_text())).index(name) + 1
        self.install(stdin=f'{number}\nnone\nnone\nnone\ny\n')
        self.assertEqual(self.state()['writes'], [['import', name]])

    def gate(self, *args, status=0):
        return self.run_cli(sys.executable, str(DELIVERY), *args, '--issue', 'T-1', status=status)

    def test_default_install_stops_when_first_project_appears(self):
        self.save(dict(self.state(), project_during_confirmation=True))
        result = self.install(status=1)
        self.assertIn('确认期间工作区项目范围变化', result.stderr)
        self.assertEqual(self.state()['writes'], [])

    def test_apply_publishes_workspace_workflows_without_project_binding(self):
        self.env['MULTICA_FIXTURE_API'] = '1'
        output = self.install().stdout
        self.assertTrue(output.startswith('发布工作区：Kit 测试工作区 · CLI profile desktop\n'))
        self.assertNotIn('选择要发布的工作区', output)
        self.assertNotIn('选择 Agent 的目标 Runtime', output)
        first = self.state()
        self.assertEqual(len(first['properties']), 3)
        workspace_cli = ('multica', '--workspace-id', WORKSPACE)
        published_agents = json.loads(self.run_cli(*workspace_cli, 'agent', 'list', '--output', 'json').stdout)
        agents = {agent['name']: agent for agent in published_agents}
        self.assertEqual(len(agents), 7)
        general_id = agents[GENERAL_EXECUTOR]['id']
        squad, = first['squads'].values()
        self.assertEqual(squad['name'], '工程协作')
        self.assertEqual(squad['leader_id'], agents['Kit Feitato Coordinator']['id'])
        self.assertRegex(squad['description'], r'\[workbench squad key: kit-engineering\]\n\[workbench squad version: 1\]$')
        self.assertEqual({row['member_id'] for row in first['squad_members'][squad['id']].values()},
                         {agent['id'] for agent in agents.values()} - {general_id, agents[MANAGER]['id'], agents[MAINTAINER]['id']})
        self.assertIn('Squad  新建  工程协作 · v1', output)
        skills = {skill['name']: skill for skill in first['skills'].values()}
        declared = json.loads((ROOT / 'components/multica/runtime/config/workspace-skills.json').read_text())
        self.assertCountEqual((item['name'] for item in first['skills'].values()), declared)
        self.assertNotIn('feitato-remove-ai-patterns', skills)
        self.assertNotIn('feipi-writing-refine-text', skills)
        writing = {item['path']: item['content'] for item in skills['feipi-writing-compose-text']['files']}
        technical = {item['path']: item['content'] for item in skills['feitato-review-technical-docs']['files']}
        self.assertEqual(writing['references/line-editing/guide.md'], technical['line-editing/guide.md'])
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
            if declaration.parent.name in ROLE_MODES:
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
        excluded = {(root, key) for root in ('provider', 'universal') for key in ('shared/slides', 'shared/notes', 'legacy/writing')}
        parent_blocked = excluded | {(root, 'feitato-mode') for root in ('provider', 'universal')}
        analyst_blocked = parent_blocked | {(root, 'kit/structure') for root in ('provider', 'universal')}
        peer_mode = {(root, 'feitato-mode-analyst') for root in ('provider', 'universal')}
        fully_blocked = excluded | {(root, key) for root in ('provider', 'universal')
                                    for key in ('feitato-mode', 'kit/structure', 'shared/writing')} | peer_mode
        expected_disabled = {GENERAL_EXECUTOR: fully_blocked, MANAGER: fully_blocked, MAINTAINER: fully_blocked,
                             'Kit Feitato Analyst': analyst_blocked,
                             'Kit Feitato Verifier': fully_blocked,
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
        by_name = {w['name']: w for w in first['workflows'].values()}
        self.assertEqual(set(by_name), {'工程审查与交付', 'General'})
        self.assertEqual(by_name['General']['steps'][1]['handler'], {'type': 'project_lead'})
        self.assertNotIn('project_ids', by_name['General'])
        workflow_id = by_name['工程审查与交付']['id']
        workflow = json.loads(self.run_cli(*workspace_cli, 'workflow', 'get', workflow_id, '--output', 'json').stdout)
        self.assertNotIn('project_ids', workflow)
        self.assertNotIn(general_id, {(step.get('handler') or {}).get('id') for step in workflow['steps']})
        self.assertTrue(workflow['description'].endswith('[workbench workflow version: 9]\n[workbench workflow key: kit-engineering]'))
        task_skill = skills['feipi-multica-operations']
        task_files = {item['path'] for item in task_skill['files']}
        self.assertTrue({'references/mentions.md', 'scripts/mentions.py', 'scripts/project.py'} <= task_files)
        self.assertTrue({'references/engineering-release.md', 'scripts/release.py'} <= task_files)
        self.assertTrue({'references/engineering-delivery.md', 'scripts/delivery.py'} <= task_files)
        self.assertNotIn('engineering-release', json.dumps(by_name['General']))
        steps = {step['status_key']: step for step in workflow['steps']}
        self.assertEqual(list(steps), ['backlog', 'todo', 'in_progress', 'in_review', 'delivery',
                                       'blocked', 'done', 'cancelled'])
        self.assertIn('核对本轮验收', steps['delivery']['instructions'])
        for status, role, next_status, back_status, playbook in (
            ('todo', 'analyst', 'in_progress', 'backlog', 'investigation'),
            ('in_progress', 'implementer', 'in_review', 'todo', None),
            ('in_review', 'verifier', 'delivery', 'in_progress', 'verification'),
            ('delivery', 'coordinator', 'done', 'in_review', 'shipping'),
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
                self.assertEqual(role_calls, [
                    WORKER_CONTRACT,
                    ROLE_MODES[f'feitato-{role}'],
                    'principle-guard-the-context-window',
                    task_skill['name'],
                ])
                self.assertIn('references/engineering-waits.md', agent['instructions'])
                calls = list(re.finditer(skill_call, instructions))[:3]
                self.assertEqual([call[1] for call in calls], [WORKER_CONTRACT, ROLE_MODES[f'feitato-{role}'], task_skill['name']])
                worker_call, mode_call, task_call = calls
                worker_read = instructions[worker_call.end():mode_call.start()]
                mode_read = instructions[mode_call.end():task_call.start()]
                task_read = instructions[task_call.end():]
                self.assertRegex(worker_read, r'完整读[^。]*`worker\.md`')
                self.assertIn('完整读命中的 Playbook', mode_read)
                for name in role_calls:
                    self.assertTrue(skills[name]['content'].strip())
                for source in (instructions, agent['instructions']):
                    self.assertNotRegex(source, r'完整读[^。]*`SKILL\.md`')
                if playbook:
                    route = f'playbooks/{playbook}.md'
                    self.assertIn(route, mode_read)
                    self.assertIn(route, {item['path'] for item in skills[role_calls[1]]['files']})
                else:
                    self.assertIn('按来件选路', mode_read)

                self.assertIn('references/engineering-release.md', task_read)
                self.assertIn('references/engineering-waits.md', task_files)
                self.assertIn('scripts/project.py', task_files)
                self.assertIn('项目核查外部结果', task_read)
                self.assertIn('scripts/archive.py', task_files)
                self.assertIn('references/engineering-archive.md', task_files)
                if role != 'analyst':
                    self.assertIn('references/engineering-repair.md', agent['instructions'])
                    self.assertIn('references/engineering-repair.md', task_files)
                    self.assertIn('scripts/repair.py', task_files)
                if role in ('implementer', 'verifier'):
                    self.assertIn('references/engineering-repair.md', task_read)
                self.assertIn('`references/engineering-waits.md`', task_read)
                self.assertIn('scripts/project.py handoff', task_read)
                self.assertIn('交还写域后结束 Run', task_read)
                templates = [f'templates/{role}-handoff.md']
                if role == 'analyst':
                    templates.append('templates/task.md')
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
        merge = steps['delivery']
        self.assertIn('--until-pr checks --mode once', merge['instructions'])
        self.assertIn('原生子任务完成事件', merge['instructions'])
        steady = {**first, 'forbid_skill_details': True, 'forbid_agent_skill_details': True}
        self.save(steady)
        output = self.install(stdin='\n\n').stdout
        self.assertIn('没有选中的变更', output)
        self.assertIn('7 个 Agent 均已绑定此执行机', output)
        self.assertNotIn('选择要切换 Runtime', output)
        self.assertNotIn('Agent 目标 Runtime', output)
        self.assertEqual(self.state(), steady)

        drifted = self.state()
        drifted['workflows'][workflow['id']]['name'] = '线上改过的名称'
        verifier_id = agents['Kit Feitato Verifier']['id']
        drifted['agents'][verifier_id]['instructions'] = '线上改过的指令'
        self.save(drifted)
        self.install(stdin='\n\n')
        self.assertEqual(self.state(), drifted)

    def test_upgrade_canonical_delivery_after_runtime_switch(self):
        self.save(dict(self.state(), statuses=[], expected_runtime=SECOND_RUNTIME))
        self.install()
        initial = self.state()
        self.assertEqual([s['key'] for s in initial['statuses']], ['delivery'])
        workflow, = [w for w in initial['workflows'].values() if w['name'] == '工程审查与交付']
        flow_id = workflow['id']
        initial['workflows'] = {flow_id: workflow}
        initial['writes'] = []
        self.assertEqual(len(initial['agents']), 7)
        self.assertEqual({a['runtime_id'] for a in initial['agents'].values()}, {SECOND_RUNTIME})
        workflow['description'] = '[workbench workflow key: kit-engineering]'
        workflow['project_ids'] = [PROJECT]
        initial['issue'].update(status='delivery', project_id=PROJECT)
        wrong = deepcopy(initial)
        wrong['statuses'][0]['key'] = 'foreign'
        self.save(wrong)
        result = self.install(stdin='all\nnone\ny\n', status=1)
        self.assertIn('受管迁移', result.stderr)
        self.assertEqual(self.state()['writes'], [])
        self.save(initial)
        self.install(stdin='all\nnone\ny\n')
        saved = self.state()
        self.assertEqual(saved['workflows'][flow_id]['steps'], workflow['steps'])
        self.assertEqual(saved['statuses'], initial['statuses'])
        self.assertEqual(saved['issue'], initial['issue'])
        self.assertEqual(saved['agents'], initial['agents'])
        self.assertEqual([op for op, _ in saved['writes']], ['update-workflow', 'create-workflow'])
        self.install(stdin='\n\n')
        self.assertEqual(self.state(), saved)

        self.save(dict(initial, first_projects=[PROJECT, '00000000-0000-4000-8002-000000000019']))
        drift = self.install(stdin='all\nnone\ny\n', status=1)
        self.assertIn('项目关联', drift.stderr)
        self.assertEqual(self.state()['writes'], [])

        self.save(dict(initial, projects_after_update=[]))
        result = self.install(stdin='all\nnone\ny\n', status=1)
        self.assertIn('项目关联', result.stderr)
        self.assertEqual(self.state()['writes'], [['update-workflow', flow_id]])
        self.assertEqual(set(self.state()['workflows']), {flow_id})
        self.assertEqual(self.state()['workflows'][flow_id]['project_ids'], [PROJECT])
        self.assertEqual(self.state()['agents'], initial['agents'])

        interrupted = self.state()
        retry = self.install(stdin='all\nnone\ny\n', status=1)
        self.assertIn('项目关联', retry.stderr)
        self.assertEqual(self.state(), interrupted)
        interrupted.pop('projects_after_update')
        self.save(interrupted)
        self.install(stdin='all\nnone\ny\n')
        self.assertEqual(self.state(), saved)

        initial['fail_workflow'] = True
        self.save(initial)
        self.install(stdin='all\nnone\ny\n', status=1)
        partial = self.state()
        self.assertEqual(partial['writes'], [])
        partial.pop('fail_workflow')
        self.save(partial)
        self.install(stdin='all\nnone\ny\n')
        self.assertEqual(self.state(), saved)

        initial.pop('fail_workflow')
        initial['expected_runtime'] = RUNTIME
        for change in (dict(handler=workflow['steps'][1]['handler']), dict(next_status_key='done')):
            with patch.dict(workflow['steps'][2], change):
                self.save(initial)
                result = self.install(stdin='all\nnone\nall\ny\n', status=1)
                self.assertIn('路由或接手人不符', result.stderr)
                self.assertEqual(self.state()['writes'], [])
                self.assertEqual(self.state()['agents'], initial['agents'])

        initial['statuses'][0]['category'] = 'done'
        self.save(initial)
        result = self.install(stdin='all\nnone\nall\ny\n', status=1)
        self.assertIn('类别冲突', result.stderr)
        self.assertEqual(self.state()['writes'], [])
        self.assertEqual(self.state()['agents'], initial['agents'])
        self.install(stdin='2\nnone\n\ny\n')
        general_only = self.state()
        self.assertEqual([op for op, _ in general_only['writes']], ['create-workflow'])
        self.assertEqual(general_only['workflows'][flow_id], workflow)

    def test_apply_adopts_existing_squad_then_skips_same_or_newer_version(self):
        initial = self.state()
        squad_id = '00000000-0000-4000-8004-000000000009'
        initial['squads'][squad_id] = {'id': squad_id, 'workspace_id': WORKSPACE, 'name': '工程协作',
                                        'description': '旧小队', 'leader_id': AGENT, 'handoff_mode': 'direct'}
        initial['squad_members'][squad_id] = {
            f'agent:{AGENT}': {'squad_id': squad_id, 'member_id': AGENT, 'member_type': 'agent', 'role': 'leader'},
        }
        initial['fail_squad_member'] = 'add'
        self.save(initial)
        self.assertIn('squad member 失败', self.install(status=1, stdin='\n1\n\n\ny\n').stderr)
        partial = self.state()
        self.assertNotEqual(partial['squads'][squad_id]['leader_id'], AGENT)
        self.assertEqual(partial['squads'][squad_id]['description'], '旧小队')
        self.assertIn(f'agent:{AGENT}', partial['squad_members'][squad_id])
        del partial['fail_squad_member']
        self.save(partial)
        output = self.install(stdin='1\n\nnone\ny\n').stdout
        self.assertIn('Squad  登记并升级  工程协作 · 未登记 → v1', output)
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
        self.install(stdin='\n\n')
        self.assertEqual(self.state(), drifted)

        drifted['squads'][squad_id]['description'] = drifted['squads'][squad_id]['description'].replace(
            '[workbench squad version: 1]', '[workbench squad version: 2]')
        self.save(drifted)
        self.assertIn('v2 · 已高于 v1', self.install(stdin='\n\n').stdout)
        self.assertEqual(self.state(), drifted)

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
            'name': 'Feipi Agent Kit · 原生审查与交付', 'description': '', 'steps': [], 'project_ids': [],
        }
        self.save(initial)
        result = self.run_cli(sys.executable, str(runtime / 'main.py'), 'apply', stdin='\n\n1\n\ny\n', status=1)
        self.assertIn('缺少操作包', result.stderr)
        self.assertEqual(self.state(), initial)
        self.install_operations()
        self.run_cli(sys.executable, str(runtime / 'main.py'), 'apply', stdin='\n\n1\n\ny\n')
        configured = self.state()
        self.assertEqual(set(configured['workflows']), {legacy_id})
        self.assertEqual(configured['workflows'][legacy_id]['name'], definition['name'])
        self.assertEqual([entry for entry in configured['writes'] if entry[0].endswith('-workflow')],
                         [['update-workflow', legacy_id]])

        definition['name'] = '再次改名'
        definition['version'] += 1
        path.write_text(json.dumps(definition), encoding='utf-8')
        configured.update(runtime_rows=[], admin_requests=[])
        self.save(configured)
        self.run_cli(sys.executable, str(runtime / 'main.py'), 'apply', stdin='1\nnone\ny\n')
        self.assertEqual(set(self.state()['workflows']), {legacy_id})
        self.assertEqual(self.state()['workflows'][legacy_id]['name'], definition['name'])
        self.assertEqual(self.state()['admin_requests'], [])

        before = self.state()
        skill = 'feipi-multica-operations'
        source = self.directory / f'skills/collaboration/{skill}'
        metadata = source / 'agents/openai.yaml'
        header, _, rest = metadata.read_text(encoding='utf-8').partition('\n')
        version = int(header.split(':', 1)[1]) + 1
        metadata.write_text(f'version: {version}\n{rest}', encoding='utf-8')
        self.run_cli(sys.executable, str(runtime / 'main.py'), 'apply', stdin='\nnone\nnone\ny\n')
        after = self.state()
        self.assertEqual(after['writes'][len(before['writes']):], [['import', skill]])
        self.assertEqual(after['skills'][skill]['revision'], before['skills'][skill]['revision'] + 1)
        published = next(item['content'] for item in after['skills'][skill]['files']
                         if item['path'] == 'agents/openai.yaml')
        self.assertTrue(published.startswith(f'version: {version}\n'))

        with (source / 'SKILL.md').open('a', encoding='utf-8') as file:
            file.write('\n测试正文变化，发布版本保持原样。\n')
        self.run_cli(sys.executable, str(runtime / 'main.py'), 'apply', stdin='none\nnone\n')
        self.assertEqual(self.state(), after)

        before = self.state()
        definition['schema_version'] = 2
        path.write_text(json.dumps(definition), encoding='utf-8')
        result = self.run_cli(sys.executable, str(runtime / 'main.py'), 'apply', stdin='', status=1)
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
        cancelled = self.apply('apply', status=1, stdin='')
        self.assertIn('未选择工作区，发布已取消', cancelled.stderr)
        self.assertEqual(self.state(), initial)

        output = self.install(workspace='9\n2\n').stdout
        self.assertIn('1. 个人工作区', output)
        self.assertIn('2. 研发工作区 · CLI profile desktop, team', output)
        self.assertNotIn('未连接工作区', output)
        self.assertIn('请输入 1 到 2 之间的序号', output)
        self.assertIn('发布工作区：研发工作区', output)
        state = self.state()
        self.assertEqual({w['workspace_id'] for w in state['workflows'].values()}, {SECOND_WORKSPACE})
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
        result = self.install(workspace='2\n', status=1)
        self.assertIn('1. team-workspace · CLI profile desktop', result.stdout)
        unknown_workspace = 'team-workspace · CLI profile team'
        self.assertIn(f'2. {unknown_workspace}', result.stdout)
        self.assertIn(f'发布工作区：{unknown_workspace}', result.stdout)
        self.assertIn('无法取得 Agent Runtime「Codex」的本机 Skill 清单', result.stderr)
        self.assertEqual(self.state(), initial)

    def test_apply_uses_slugs_to_disambiguate_workspaces_with_the_same_name(self):
        initial = self.state()
        initial.update(daemon_workspaces={'desktop': [
            {'id': WORKSPACE, 'runtimes': [RUNTIME]},
            {'id': SECOND_WORKSPACE, 'runtimes': [SECOND_RUNTIME]},
        ]}, workspace_names=[
            {'id': WORKSPACE, 'name': '研发', 'slug': 'dev'},
            {'id': SECOND_WORKSPACE, 'name': '研发', 'slug': 'release'},
        ])
        self.save(initial)
        result = self.apply('apply', status=1, stdin='')
        self.assertIn('1. 研发（dev）', result.stdout)
        self.assertIn('2. 研发（release）', result.stdout)
        self.assertNotIn(SECOND_WORKSPACE, result.stdout)

    def test_workspace_discovery_uses_one_cli_and_never_fetches_details(self):
        sys.path.insert(0, str(ROOT / 'components/multica/runtime'))
        self.addCleanup(sys.path.pop, 0)
        from lib import cli

        workspace = 'aaaaaaaa-0000-4000-8000-000000000001'
        server = 'https://multica.invalid'
        daemon = dict(status='running', server_url=server,
                      workspaces=[dict(id=workspace, runtimes=[RUNTIME])])
        with patch.dict(os.environ, {'HOME': str(self.directory / 'empty'), 'MULTICA_CLI_PATH': 'terminal'}, clear=True), \
                patch.object(cli, 'daemon_cli', return_value='desktop'), patch('sys.stderr') as stderr:
            for rows, label in (([dict(id=workspace.upper(), name='研发')], '研发'),
                                ([], '工作区名称未取得'),
                                (cli.CommandError('退出码 1'), '工作区名称未取得')):
                with patch.object(cli, 'run_json', side_effect=[daemon, rows]) as run:
                    client = cli.Multica(purpose=None)
                    self.assertEqual(client.workspace_label, label)
                    self.assertEqual(client.command[0], 'desktop')
                    self.assertEqual([call.args[0] for call in run.call_args_list], [
                        ['terminal', 'daemon', 'status', '--output', 'json'],
                        ['terminal', '--server-url', server, 'workspace', 'list', '--output', 'json'],
                    ])
            self.assertIn('workspace list 失败（退出码 1）', str(stderr.write.call_args_list))

    def test_apply_disambiguates_workspaces_when_the_list_has_no_names(self):
        initial = self.state()
        initial.update(daemon_workspaces={'desktop': [
            {'id': WORKSPACE, 'runtimes': [RUNTIME]},
            {'id': SECOND_WORKSPACE, 'runtimes': [SECOND_RUNTIME]},
        ]}, workspace_names=[], expected_workspace=SECOND_WORKSPACE)
        picks = '1\nnone\nnone\nnone\nn\n'
        self.save(initial)
        output = self.install(workspace='2\n', stdin=picks).stdout
        self.assertIn('1. 工作区名称未取得 · multica.invalid · 标识末尾 00000001', output)
        self.assertIn('发布工作区：工作区名称未取得 · multica.invalid · 标识末尾 00000002', output)
        self.assertNotIn(SECOND_WORKSPACE, output)
        self.assertEqual(self.state(), initial)

        initial['daemon_workspaces']['desktop'][1]['id'] = '00000001-0000-4000-8000-000000000001'
        self.save(initial)
        result = self.apply('apply', status=1, stdin='')
        self.assertIn('无法区分同名工作区', result.stderr)
        self.assertEqual(self.state(), initial)

    def test_apply_merges_duplicate_profiles_for_one_workspace_and_runtime(self):
        self.add_profile('team', token='team-admin')
        connected = [{'id': WORKSPACE, 'runtimes': [RUNTIME]}]
        initial = self.state()
        initial['daemon_workspaces'] = {'desktop': connected, 'team': connected}
        initial['expected_profile'] = 'desktop'
        self.save(initial)

        output = self.install().stdout
        self.assertNotIn('选择要发布的工作区', output)
        self.assertNotIn('选择 Agent 的目标 Runtime', output)
        self.assertIn('发布工作区：Kit 测试工作区 · CLI profile desktop', output)
        self.assertEqual({agent['runtime_id'] for agent in self.state()['agents'].values()}, {RUNTIME})

    def test_fallback_profile_cannot_hide_projects_or_pending_imports(self):
        self.add_profile('team')
        initial = self.state()
        initial.update(daemon_workspaces={'desktop': [dict(id=WORKSPACE, runtimes=[])],
                                          'team': [dict(id=WORKSPACE, runtimes=[RUNTIME])]},
                       runtime_list_profiles=['desktop', 'team'], failed_workflow_profiles=['desktop'],
                       visible_projects={'team': [dict(id=PROJECT)]})
        self.save(initial)
        self.assertIn('在用项目不一致', self.install(status=1).stderr)
        self.assertEqual(self.state()['writes'], [])
        del initial['visible_projects']
        self.save(initial)
        path = self.directory / '.multica/profiles/team' / f'kit-skill-releases-{WORKSPACE}.json'
        pending = {'pending': {'feipi-video-read-url': dict(id='old', target='unconfirmed')}}
        path.write_text(json.dumps(pending))
        self.assertIn('未确认的导入', self.install(status=1).stderr)
        self.assertEqual(self.state()['writes'], [])
        self.assertEqual(json.loads(path.read_text()), pending)

    def test_apply_uses_an_equivalent_profile_if_runtime_lookup_fails(self):
        self.add_profile('team', token='team-admin')
        connected = [{'id': WORKSPACE, 'runtimes': [RUNTIME]}]
        initial = self.state()
        initial.update(daemon_workspaces={'desktop': connected, 'team': connected},
                       runtime_list_profiles=['desktop', 'team'], failed_runtime_profiles=['desktop'],
                       expected_profile='team', expected_token='team-admin', workspace_read_profiles=['desktop', 'team'])
        self.save(initial)

        output = self.install().stdout
        self.assertNotIn('选择要发布的工作区', output)
        self.assertNotIn('选择 Agent 的目标 Runtime', output)
        self.assertIn('Agent 目标 Runtime：', output)
        self.assertIn('· CLI profile team', output)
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
        cancelled = self.install(status=1, stdin='\n' * 4)
        self.assertIn('未选择 Runtime，发布已取消', cancelled.stderr)
        self.assertEqual(self.state(), initial)

        output = self.install(stdin='\n' * 4 + '9\n2\ny\n').stdout
        self.assertNotIn('选择要发布的工作区', output)
        for number in (1, 2, 3):
            self.assertRegex(output, rf'(?m)^  {number}\. Codex（\d+）$')
        for runtime_id in (RUNTIME, SECOND_RUNTIME, team_runtime):
            self.assertNotIn(runtime_id, output)
        self.assertIn('请输入 1 到 3 之间的序号', output)
        for excluded in (other_workspace, offline, remote, claude):
            self.assertNotIn(excluded, output)

        published = self.state()
        inventory = [path for method, path in published['admin_requests'] if method == 'POST']
        self.assertEqual(inventory, [f'/api/runtimes/{SECOND_RUNTIME}/local-skills'])
        self.assertEqual({agent['runtime_id'] for agent in published['agents'].values()}, {SECOND_RUNTIME})

        initial.update(expected_profile='team', expected_token='team-admin', expected_runtime=team_runtime,
                       workspace_read_profiles=['desktop', 'team'])
        self.save(initial)
        output = self.install(stdin='\n' * 4 + '3\ny\n').stdout
        self.assertIn('Agent 目标 Runtime：', output)
        self.assertIn('· CLI profile team', output)
        self.assertEqual({agent['runtime_id'] for agent in self.state()['agents'].values()}, {team_runtime})

    def test_apply_stops_before_inventory_and_writes_when_no_runtime_matches(self):
        initial = self.state()
        initial.update(runtime_rows=[], admin_requests=[])
        self.save(initial)
        result = self.install(status=1)
        self.assertIn('当前 daemon 和所选工作区没有符合条件的在线本地 Codex runtime', result.stderr)
        self.assertEqual(self.state(), initial)

    def test_apply_selects_skill_without_runtime_and_confirms_before_writes(self):
        initial = self.state()
        initial.update(runtime_rows=[], fail_inventory=True, admin_requests=[])
        self.save(initial)
        picks = '1\nnone\nnone\nnone\n'
        cancelled = self.install(stdin=picks + 'n\n')
        self.assertIn('已取消发布', cancelled.stdout)
        self.assertEqual(self.state(), initial)
        output = self.install(stdin=picks + 'y\n').stdout
        self.assertNotIn('Agent 目标 Runtime', output)
        saved = self.state()
        self.assertEqual(len(saved['skills']), 1)
        self.assertEqual(saved['admin_requests'], [])
        self.assertEqual(len(saved['writes']), 1)

    def test_device_stays_on_new_local_runtime(self):
        def device(answers, status=0):
            # 测试进程需加载 PYTHONPATH 中的本地管理接口替身。
            return self.run_cli(sys.executable, '-B', str(ROOT / 'components/multica/maintenance/operate.py'),
                                'device', stdin=answers, status=status)

        state = self.state()
        state['properties']['工程交付分支'] = {
            'id': 'existing-field', 'name': '工程交付分支', 'type': 'text',
            'description': '旧字段说明',
        }
        self.save(state)
        self.install()
        base = self.state()
        field = base['properties']['工程交付分支']
        self.assertEqual(field['id'], 'existing-field')
        self.assertEqual(field['description'], '工单确认的实际 PR 目标分支')
        for flow in base['workflows'].values():
            flow['is_default'] = False
        self.save(base)
        self.assertIn('未创建副本', device('y\ny\n').stdout)
        self.assertEqual(self.state(), base)
        base.update(expected_runtime=SECOND_RUNTIME)
        self.save(base)
        self.assertIn('只读预览', device('y\nn\n').stdout)
        self.assertEqual(self.state(), base)
        device('n\ny\n')
        single = self.state()
        self.assertEqual(len(single['agents']), len(base['agents']) + 1)
        self.assertEqual(single['workflows'], base['workflows'])
        device('y\ny\n')
        saved = self.state()
        for key in ('agents', 'workflows', 'skills', 'squads', 'properties'):
            for uid, row in base[key].items():
                self.assertEqual(saved[key][uid], row)
        copies = [v for uid, v in saved['agents'].items() if uid not in base['agents']]
        self.assertEqual(len(copies), 5)
        for row in copies:
            self.assertEqual(row['runtime_id'], SECOND_RUNTIME)
            self.assertEqual(row['permission_mode'], 'private')
            self.assertEqual(row['max_concurrent_tasks'], 1)
            self.assertNotIn('custom_env', row)
        route, = [row for uid, row in saved['workflows'].items() if uid not in base['workflows']]
        receivers = {s['handler']['id'] for s in route['steps'] if s.get('handler')}
        self.assertEqual(receivers, {r['id'] for r in copies if r['name'].startswith('Kit Feitato')})
        device('y\ny\n')
        self.assertEqual(self.state(), saved)
        route['project_ids'] = []
        route['description'] = re.sub(r'workflow version: \d+', 'workflow version: 1', route['description'])
        saved['writes'] = []
        self.save(saved)
        device('y\ny\n')
        saved = self.state()
        self.assertEqual(saved['writes'], [['update-workflow', route['id']]])
        copies = [v for uid, v in saved['agents'].items() if uid not in base['agents']]
        copies[0]['runtime_id'] = RUNTIME
        self.save(saved)
        device('y\ny\n', status=1)
        self.assertEqual(self.state(), saved)

    def test_component_selection_does_not_overwrite_same_version_drift(self):
        name = 'feipi-multica-operations'
        self.install_operations()
        before = self.state()
        result = self.install(stdin='none\nnone\nnone\nnone\nn\n')
        self.assertRegex(result.stdout, rf'跳过 +{name} · v\d+ · 版本相同，可复用')
        self.assertEqual(self.state(), before)
        for target in ('entry', 'file'):
            state = self.state()
            row = state['skills'][name]
            row['updated_at'] = '2'
            if target == 'entry':
                row['content'] += '\nold'
            else:
                row['files'][0]['content'] += '\nold'
            self.save(state)
            result = self.install(stdin='none\nnone\nnone\nnone\nn\n')
            self.assertRegex(result.stdout, rf'受阻 +{name} .*同版内容不符.*原发布回执与线上修订或内容不符')
            self.assertEqual(self.state()['skills'][name], row)

    def test_component_preview_checks_receipt_before_showing_same_version_update(self):
        sys.path.insert(0, str(ROOT / 'components/multica/runtime'))
        self.addCleanup(sys.path.pop, 0)
        from lib.skills import PLATFORM, VERSION_PATH, manifest, package_contents
        self.install_operations()
        state = self.state()
        row = state['skills'][PLATFORM]
        files = [f for f in row['files'] if f['path'] != VERSION_PATH]
        for item in files[:10]:
            item['content'] += '\n旧内容'
        self.save(state)
        path = self.directory / '.multica/profiles/desktop' / f'kit-skill-releases-{WORKSPACE}.json'
        saved = json.loads(path.read_text())
        saved['skills'][PLATFORM]['manifest'] = manifest(package_contents(row))
        path.write_text(json.dumps(saved))

        output = self.install(stdin='none\nnone\nnone\nnone\n').stdout
        self.assertRegex(output, rf'\[↻\] 同版更新 +{PLATFORM} .*原发布回执匹配，仅随全量升级（需在用项目） .*差异 10 项')
        self.assertIn('随全量升级', output.split('\nAgent\n')[1])
        self.assertNotIn('受阻', output)
        empty = self.install(stdin='\n' * 4, status=1)
        self.assertIn('工作区没有在用项目，无法全量更新同版 Skill', empty.stderr)
        self.assertEqual(self.state(), state)
        self.assertEqual(json.loads(path.read_text()), saved)

    def test_apply_aligns_skill_choices_and_hides_ids_from_the_plan(self):
        initial = self.state()
        names = ('feipi-drawio-generate-diagram', 'feipi-mermaid-generate-diagram')
        versions = []
        sys.path.insert(0, str(ROOT / 'components/multica/runtime'))
        self.addCleanup(sys.path.pop, 0)
        from lib.skills import stage_skill
        for number, name in enumerate(names, 1):
            metadata = ROOT / 'skills/diagram' / name / 'agents/openai.yaml'
            version = int(re.search(r'(?m)^version: (\d+)$', metadata.read_text())[1])
            versions.append(version)
            existing = version - 1 if number == 1 else version
            skill_id = f'00000000-0000-4000-8005-{number:012}'
            package = stage_skill(metadata.parents[1], self.directory / name)
            if existing != version:
                package['agents/openai.yaml'] = f'version: {existing}\n'
            initial['skills'][skill_id] = {
                'id': skill_id, 'name': name, 'workspace_id': WORKSPACE, 'updated_at': '1',
                'content': package.pop('SKILL.md'),
                'files': [dict(path=k, content=v) for k, v in package.items()]}
        self.save(initial)
        output = self.install(stdin='1\nnone\nnone\nnone\nn\n').stdout
        choices = output.split('工作区 Skill\n', 1)[1].split('选择 工作区 Skill', 1)[0]
        indices = re.findall(r'(?m)^  (.{2})\. \[[x -]\]', choices)
        self.assertEqual(indices, [f'{number:2}' for number in range(1, len(indices) + 1)])
        self.assertGreater(len(indices), 2)
        self.assertRegex(choices, rf'(?m)^   1\. \[x\] 升级 +{names[0]} · v{versions[0] - 1} → v{versions[0]}')
        self.assertRegex(choices, rf'(?m)^  \d+\. \[-\] 跳过 +{names[1]} · v{versions[1]}')
        plan = output.split('发布计划\n', 1)[1].split('确认发布', 1)[0]
        self.assertIn(f'{names[0]} · v{versions[0] - 1} → v{versions[0]}', plan)
        self.assertNotIn(names[1], plan)
        self.assertNotRegex(output, r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')
        self.assertEqual(self.state(), initial)

    def test_action_colors_distinguish_skip_upgrade_and_rebind(self):
        terminal = ROOT / 'components/multica/runtime/lib/terminal.py'
        action_line = runpy.run_path(str(terminal))['action_line']
        with patch.dict(os.environ, {'TERM': 'xterm-256color'}, clear=True), patch('sys.stdout') as stdout:
            stdout.isatty.return_value = True
            self.assertEqual(action_line('跳过', '工作区 Skill · v1'), '\033[90m跳过  工作区 Skill · v1\033[0m')
            self.assertEqual(action_line('升级', 'v1 → v2'), '\033[32m升级  v1 → v2\033[0m')
            self.assertEqual(action_line('同版更新', 'v18'), '\033[36m同版更新  v18\033[0m')
            self.assertEqual(action_line('受阻', 'v18'), '\033[31m受阻  v18\033[0m')
            self.assertEqual(action_line('覆盖', '旧执行机 → 新执行机'), '\033[35m覆盖  旧执行机 → 新执行机\033[0m')
            with patch.dict(os.environ, {'NO_COLOR': '1'}):
                self.assertEqual(action_line('覆盖', '新执行机'), '覆盖  新执行机')
            stdout.isatty.return_value = False
            self.assertEqual(action_line('升级', 'v2'), '升级  v2')

    def test_shared_maintainer_has_no_project_or_runtime_dependencies(self):
        self.install(stdin='none\nnone\nnone\n7\ny\n')
        saved = self.state()
        agent, = saved['agents'].values()
        self.assertEqual(agent['name'], MAINTAINER)
        self.assertEqual(agent['max_concurrent_tasks'], 1)
        self.assertEqual(agent['permission_mode'], 'private')
        self.assertNotIn('custom_env', agent)
        self.assertEqual(set(saved['skills']), {'feipi-multica-operations'})
        self.assertFalse(saved['workflows'] or saved['squads'])
        self.assertIn('../project-run', agent['instructions'])
        self.assertLess(len(agent['instructions']), 300)

    def test_maintenance_definition_has_no_issue_fields_or_fixed_agent(self):
        self.install(stdin='none\nnone\n2\nnone\ny\n')
        saved = self.state()
        flow, = saved['workflows'].values()
        self.assertEqual(flow['steps'][1]['handler'], {'type': 'project_lead'})
        for key in ('agents', 'properties', 'skills', 'squads'):
            self.assertFalse(saved[key])

    def test_manager_only_installs_three_skills_and_no_workflow(self):
        self.install(stdin='none\nnone\nnone\n6\ny\n')
        saved = self.state()
        manager, = saved['agents'].values()
        self.assertEqual(manager['name'], MANAGER)
        self.assertEqual(manager['permission_mode'], 'private')
        self.assertEqual(manager['max_concurrent_tasks'], 1)
        starters = manager['conversation_starters']
        self.assertEqual([s['label'] for s in starters], ['讨论一个想法', '登记或补充需求', '推进一个需求'])
        self.assertTrue(all(s['prompt'].strip() for s in starters))
        mounted = {s['id'] for s in manager['skills'] if s['enabled']}
        self.assertEqual(mounted, set(saved['skills']))
        packages = {s['name']: s for s in saved['skills'].values()}
        self.assertEqual(set(packages), set(INTAKE_SKILLS))
        self.assertIn('$' + INTAKE_SKILLS[0], manager['instructions'])
        entry = packages[INTAKE_SKILLS[0]]['content']
        for name in INTAKE_SKILLS[1:]:
            self.assertIn('$' + name, entry)
        self.assertNotIn('multica', packages[INTAKE_SKILLS[1]]['content'].lower())
        self.assertFalse(saved['squads'] or saved['workflows'])
        self.install(stdin='none\nnone\nnone\nnone\nnone\n')
        self.assertEqual(saved, self.state())

    def test_precreate_general_without_operations(self):
        self.install(stdin='none\nnone\n2\nnone\ny\n')
        saved = self.state()
        flow, = saved['workflows'].values()
        self.assertEqual(flow['name'], 'General')
        self.assertEqual(saved['writes'], [['create-workflow', flow['id']]])

    def test_bound_workflow_needs_operations_even_without_agent_changes(self):
        platform = 'feipi-multica-operations'
        self.install(stdin='none\nnone\nall\nnone\ny\n')
        initial = self.state()
        initial['writes'] = []
        for flow in initial['workflows'].values():
            flow['project_ids'] = []
        for name in ('General', '工程审查与交付'):
            with self.subTest(name=name):
                state = deepcopy(initial)
                flow, = [w for w in state['workflows'].values() if w['name'] == name]
                flow['project_ids'] = [PROJECT]
                flow['description'] = re.sub(r'workflow version: \d+', 'workflow version: 1', flow['description'])
                original = deepcopy(state)
                package = state['skills'][platform]
                package.update(updated_at='old')
                version, = [f for f in package['files'] if f['path'] == 'agents/openai.yaml']
                version['content'] = 'version: 1\n'
                self.save(state)
                # 同一工作区仍有未选的新包和角色，已登记的工程四席均复用。
                select = 'none\nnone\nall\nnone\n'
                self.install(stdin=select + 'n\n')
                self.assertEqual(self.state(), state)
                result = self.install(stdin=select + 'y\n', status=1)
                self.assertIn(platform, result.stderr)
                self.assertEqual(self.state(), state)
                # list 和 get 均隐藏真实关联。即使有同修订回执，缺件也不能放行。
                damaged = deepcopy(original)
                files = damaged['skills'][platform]['files']
                files.remove(next(f for f in files if f['path'].startswith('references/')))
                for fault, broken in (('旧版', state), ('同版缺件', damaged)):
                    with self.subTest(fault=fault):
                        broken['hide_workflow_projects'] = True
                        self.save(broken)
                        self.install(stdin=select + 'y\n', status=1)
                        self.assertEqual(self.state(), broken)
                self.save(original)
                self.install(stdin=select + 'y\n')
                saved = self.state()
                self.assertEqual(saved['writes'], [['update-workflow', flow['id']]])
                self.assertEqual(saved['workflows'][flow['id']]['project_ids'], [PROJECT])
                self.assertEqual(saved['agents'], initial['agents'])
                self.install(stdin='none\nnone\nnone\nnone\n')
                self.assertEqual(self.state(), saved)

    def test_apply_workflow_includes_only_its_missing_agents_and_skills(self):
        output = self.install(stdin='none\nnone\nall\nnone\ny\n').stdout
        self.assertIn(f'Kit Feitato Analyst\n      新建  v{ENGINEERING_VERSION} · 依赖', output)
        saved = self.state()
        self.assertEqual(len(saved['workflows']), 2)
        self.assertEqual(len(saved['agents']), 4)
        self.assertFalse(saved['squads'])
        mounted = {item['id'] for agent in saved['agents'].values() for item in agent['skills']}
        self.assertEqual(set(saved['skills']), mounted)

    def legacy_engineering(self):
        initial = self.state()
        flow_id = '00000000-0000-4000-8001-000000000009'
        initial['workflows'][flow_id] = {
            'id': flow_id, 'workspace_id': WORKSPACE, 'name': '工程审查与交付', 'steps': [], 'project_ids': [],
            'description': '[workbench workflow key: kit-engineering]',
        }
        for number, role in enumerate(('Analyst', 'Coordinator', 'Implementer', 'Verifier'), 10):
            agent_id = f'00000000-0000-4000-8000-{number:012}'
            initial['agents'][agent_id] = {
                'id': agent_id, 'name': f'Kit Feitato {role}', 'workspace_id': WORKSPACE,
                'runtime_id': RUNTIME, 'instructions': '外部同名角色',
            }
        return initial

    def test_dependency_can_switch_runtime_after_add(self):
        initial = self.legacy_engineering()
        agent = next(iter(initial['agents'].values()))
        agent['runtime_id'] = None
        self.save(initial)
        output = self.install(stdin='none\nall\nnone\nnone\nadd\nall\nn\n').stdout
        self.assertLess(output.index('输入 add'), output.index('选择要切换 Runtime'))
        self.assertIn('确认发布', output)
        self.assertEqual(self.state(), initial)

    def test_apply_requires_a_decision_before_a_partial_plan(self):
        initial = self.legacy_engineering()
        self.save(initial)
        for decision in ('\n', 'y\n', 'add\nn\n'):
            with self.subTest(decision=decision):
                output = self.install(stdin='\nnone\n\n\n' + decision).stdout
                self.assertIn('Workflow「工程审查与交付」缺少已登记且可用的 Agent', output)
                self.assertIn('已取消发布', output)
                if decision.startswith('add'):
                    self.assertIn('工程审查与交付 · 未登记 → v9', output.split('发布计划')[1])
                else:
                    self.assertNotIn('确认发布', output)
                    self.assertNotIn('发布计划', output)
                self.assertEqual(self.state(), initial)

    def test_apply_explicitly_skips_squad_and_workflow_without_adopting_agents(self):
        initial = self.legacy_engineering()
        initial.update(runtime_rows=[], admin_requests=[])
        self.save(initial)
        output = self.install(stdin='none\nall\n1\nnone\nskip\nskip\n').stdout
        self.assertEqual(output.count('缺少已登记且可用的 Agent'), 2)
        self.assertIn('本次已跳过：Squad「工程协作」、Workflow「工程审查与交付」', output)
        self.assertIn('没有选中的变更', output)
        self.assertEqual(self.state(), initial)
        output = self.install(stdin='none\nnone\nall\nnone\nskip\ny\n').stdout
        self.assertIn('本次已跳过：Workflow「工程审查与交付」', output)
        self.assertIn('发布计划（部分发布）', output)
        self.assertIn('确认仅发布以上剩余变更', output)
        saved = self.state()
        self.assertEqual(saved['agents'], initial['agents'])
        self.assertEqual([w[0] for w in saved['writes']], ['create-workflow'])
        self.assertEqual(saved['workflows'][saved['writes'][0][1]]['name'], 'General')

    def test_apply_adds_only_missing_agents_once_for_both_consumers(self):
        self.install_operations()
        initial = self.legacy_engineering()
        initial['agents'][AGENT] = dict(id=AGENT, name=GENERAL_EXECUTOR, workspace_id=WORKSPACE,
                                        runtime_id=RUNTIME, instructions='不参与本次登记')
        initial['expected_runtime'] = SECOND_RUNTIME
        for agent in initial['agents'].values():
            agent['runtime_id'] = SECOND_RUNTIME
        self.save(initial)
        output = self.install(stdin='none\nall\nall\nnone\nadd\ny\n').stdout
        self.assertEqual(output.count('缺少已登记且可用的 Agent'), 1)
        plan = output.split('发布计划')[1].split('确认发布')[0]
        self.assertIn('工程审查与交付 · 未登记 → v9', plan)
        self.assertIn('General', plan)
        self.assertEqual(plan.count('登记并升级'), 4)
        saved = self.state()
        self.assertEqual(saved['agents'].keys(), initial['agents'].keys())
        self.assertEqual(saved['agents'][AGENT], initial['agents'][AGENT])
        flow = saved['workflows'][next(iter(initial['workflows']))]
        handlers = {step['status_key']: step['handler']['id'] for step in flow['steps'] if step.get('handler')}
        roles = ('Analyst', 'Implementer', 'Verifier', 'Coordinator')
        for status, role in zip(('todo', 'in_progress', 'in_review', 'delivery'), roles):
            agent_id = handlers[status]
            self.assertEqual(initial['agents'][agent_id]['name'], f'Kit Feitato {role}')
            agent = saved['agents'][agent_id]
            self.assertEqual(agent['runtime_id'], SECOND_RUNTIME)
            self.assertIn(f'[workbench agent key: feitato-{role.lower()} version: {ENGINEERING_VERSION}]', agent['description'])
            self.assertEqual(saved['writes'].count(['skills', agent_id]), 1)
        self.install(stdin='none\nnone\nnone\n')
        self.assertEqual(self.state(), saved)

    def test_apply_supplements_archived_role_and_reuses_registered_agent(self):
        self.install_operations()
        initial = self.legacy_engineering()
        analyst, coordinator, implementer, verifier = initial['agents'].values()
        analyst['description'] = f'[workbench agent key: feitato-analyst version: {ENGINEERING_VERSION}]'
        coordinator['archived_at'] = '2026-01-01'
        del initial['agents'][verifier['id']]
        self.save(initial)
        inputs = 'none\nnone\n1\n2\n'
        self.install(stdin=inputs + '\n')
        self.assertEqual(self.state(), initial)
        output = self.install(stdin=inputs + 'add\ny\n').stdout
        missing = output.split('缺少已登记且可用的 Agent')[1].split('输入 add')[0]
        self.assertIn('已归档，选择后恢复', missing)
        self.assertIn(coordinator['name'], missing)
        self.assertNotIn(analyst['name'], missing)
        self.assertNotIn(implementer['name'], missing)
        saved = self.state()
        self.assertEqual(saved['agents'][analyst['id']], analyst)
        self.assertEqual(saved['writes'].count(['restore', coordinator['id']]), 1)
        self.assertEqual(len(saved['agents']), 4)
        flow, = saved['workflows'].values()
        self.assertEqual({s['handler']['id'] for s in flow['steps'] if s.get('handler')}, set(saved['agents']))

    def test_apply_cannot_add_ambiguous_agent_or_leak_dependencies_on_skip(self):
        initial = self.legacy_engineering()
        analyst, _, _, verifier = initial['agents'].values()
        initial['agents'][AGENT] = dict(analyst, id=AGENT)
        del initial['agents'][verifier['id']]
        self.save(initial)
        output = self.install(stdin='none\nnone\nall\nnone\nadd\nskip\ny\n').stdout
        self.assertIn('存在不可选的 Agent', output)
        self.assertNotIn('输入 add 补选', output)
        saved = self.state()
        self.assertEqual(saved['agents'], initial['agents'])
        self.assertFalse(saved['skills'])
        self.assertEqual([w[0] for w in saved['writes']], ['create-workflow'])

    def test_apply_keeps_agent_runtime_on_upgrade_then_supports_rebind_only(self):
        initial = self.state()
        initial['agents'][AGENT] = {
            'id': AGENT, 'name': GENERAL_EXECUTOR, 'workspace_id': WORKSPACE,
            'runtime_id': SECOND_RUNTIME, 'instructions': '线上的旧指令', 'description': '旧描述',
        }
        old_runtime = {'id': SECOND_RUNTIME, 'name': '旧执行机', 'workspace_id': WORKSPACE,
                       'provider': 'codex', 'runtime_mode': 'local', 'status': 'online'}
        new_runtime = dict(old_runtime, id=RUNTIME, name='新执行机')
        initial.update(expected_runtime=SECOND_RUNTIME, runtime_rows=[old_runtime, new_runtime], admin_requests=[])
        self.save(initial)
        # 四个待创建角色排在通用执行 Agent 之前。只选通用执行 Agent。
        output = self.install(stdin='none\nnone\nnone\n5\ny\n').stdout
        self.assertIn('登记并升级', output)
        self.assertNotIn('Agent 目标 Runtime', output)
        upgraded = self.state()
        self.assertEqual(set(upgraded['agents']), {AGENT})
        agent = upgraded['agents'][AGENT]
        self.assertEqual(agent['runtime_id'], SECOND_RUNTIME)
        self.assertIn(f'[workbench agent key: general-task-executor version: {GENERAL_VERSION}]', agent['description'])
        self.assertEqual(len(agent['skills']), len(GENERAL_SKILLS))

        upgraded.update(expected_runtime=RUNTIME, admin_requests=[])
        self.save(upgraded)
        output = self.install(stdin='none\nnone\nnone\nnone\n7\ny\n').stdout
        self.assertIn('覆盖  Runtime 旧执行机 → 新执行机', output)
        current_group = output.split('\nAgent\n', 1)[1].split('发布计划\n', 1)[0]
        self.assertRegex(current_group, rf'(?m)^   7\. \[-\] 跳过 +{GENERAL_EXECUTOR} · v{GENERAL_VERSION} · Runtime 旧执行机')
        self.assertIn('可切换到', current_group)
        self.assertRegex(current_group, rf'7 +│ {GENERAL_EXECUTOR} +│ 旧执行机 +│ 新执行机')
        self.assertLess(current_group.index('新执行机'), current_group.index('选择要切换 Runtime'))
        self.assertNotIn('\nWorkflow\n', current_group)
        self.assertNotRegex(output, r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')
        plan = output.split('发布计划\n', 1)[1].split('确认发布', 1)[0]
        self.assertEqual(plan.count(GENERAL_EXECUTOR), 1)
        self.assertIn('本机 Skill 全部禁用', plan)
        self.assertNotIn('feipi-', plan)
        rebound = self.state()['agents'][AGENT]
        self.assertEqual(rebound['runtime_id'], RUNTIME)
        for field in ('description', 'instructions', 'skills'):
            self.assertEqual(rebound[field], agent[field])

    def test_only_sync_current_runtime_skills_is_opt_in(self):
        initial = self.state()
        initial['admin_requests'] = []
        initial['agents'][AGENT] = {
            'id': AGENT, 'name': GENERAL_EXECUTOR, 'workspace_id': WORKSPACE, 'runtime_id': RUNTIME,
            'description': f'[workbench agent key: general-task-executor version: {GENERAL_VERSION}]',
        }
        self.save(initial)
        output = self.install(stdin='none\nnone\nnone\nnone\nall\nn\n').stdout
        self.assertIn('只同步当前执行机', output)
        self.assertNotIn('选择要切换 Runtime', output)
        self.assertEqual(self.state(), initial)
        output = self.install(stdin='none\nnone\nnone\nnone\nall\ny\n').stdout
        self.assertIn('本机技能策略已同步', output)
        saved = self.state()
        self.assertEqual(saved['agents'][AGENT]['runtime_id'], RUNTIME)
        self.assertEqual({(kind, aid) for kind, aid, *_ in saved['writes']}, {('disable-skill', AGENT)})
        self.assertTrue(any(method == 'PUT' for method, _ in saved['admin_requests']))

    def test_apply_chooses_and_uses_a_separate_runtime_for_each_agent_rebind(self):
        self.add_profile('team', token='team-admin')
        initial = self.state()
        coordinator = '00000000-0000-4000-8000-000000000010'
        implementer = '00000000-0000-4000-8000-000000000011'
        previous = '00000000-0000-4000-8003-000000000003'
        for agent_id, role in ((AGENT, 'Analyst'), (coordinator, 'Coordinator')):
            initial['agents'][agent_id] = {
                'id': agent_id, 'name': f'Kit Feitato {role}', 'workspace_id': WORKSPACE,
                'runtime_id': previous, 'description': f'[workbench agent key: feitato-{role.lower()} version: {ENGINEERING_VERSION}]',
            }
        initial['agents'][implementer] = {
            'id': implementer, 'name': 'Kit Feitato Implementer', 'workspace_id': WORKSPACE,
            'runtime_id': SECOND_RUNTIME, 'description': '[workbench agent key: feitato-implementer version: 4]',
        }
        runtime = {'workspace_id': WORKSPACE, 'provider': 'codex', 'runtime_mode': 'local', 'status': 'online'}
        initial.update(
            daemon_workspaces={'desktop': [{'id': WORKSPACE, 'runtimes': [RUNTIME]}],
                               'team': [{'id': WORKSPACE, 'runtimes': [SECOND_RUNTIME]}]},
            runtime_rows=[dict(runtime, id=RUNTIME, name='执行机 A'), dict(runtime, id=SECOND_RUNTIME, name='执行机 B'),
                          dict(runtime, id=previous, name='旧执行机', status='offline')],
            expected_profile='desktop', runtime_list_profiles=['desktop', 'team'],
            expected_runtime_profiles={RUNTIME: 'desktop', SECOND_RUNTIME: 'team'},
            expected_runtime_tokens={RUNTIME: 'test-admin', SECOND_RUNTIME: 'team-admin'},
            admin_requests=[],
        )
        self.save(initial)
        selections = 'none\n' * 3 + '1\n6,7\n'
        cancelled = self.install(stdin=selections + '1\n', status=1)
        self.assertIn('选择 Kit Feitato Coordinator 的目标 Runtime', cancelled.stdout)
        self.assertEqual(self.state(), initial)

        self.env.update(MULTICA_FIXTURE_TTY='1', TERM='xterm-256color')
        self.env.pop('NO_COLOR', None)
        output = self.install(stdin=selections + '1\n2\ny\n').stdout
        self.assertIn('选择 Kit Feitato Analyst 的目标 Runtime', output)
        self.assertIn('选择 Kit Feitato Coordinator 的目标 Runtime', output)
        self.assertRegex(output, rf'\033\[90m跳过 +Kit Feitato Analyst · v{ENGINEERING_VERSION} · Runtime 旧执行机 · 版本相同，可复用\033\[0m')
        plan = output.split('发布计划\n', 1)[1].split('确认发布', 1)[0]
        for role, target in (('Analyst', '执行机 A'), ('Coordinator', '执行机 B')):
            self.assertIn(f'Kit Feitato {role}\n      \033[35m覆盖  Runtime 旧执行机 → {target}\033[0m', plan)
        self.assertIn(f'Kit Feitato Implementer\n      \033[32m升级  v4 → v{ENGINEERING_VERSION}\033[0m\n      Runtime  执行机 B', plan)
        saved = self.state()
        self.assertEqual({agent_id: agent['runtime_id'] for agent_id, agent in saved['agents'].items()},
                         {AGENT: RUNTIME, coordinator: SECOND_RUNTIME, implementer: SECOND_RUNTIME})
        self.assertIn(f'feitato-implementer version: {ENGINEERING_VERSION}]', saved['agents'][implementer]['description'])
        inventory = [path for method, path in saved['admin_requests'] if method == 'POST']
        self.assertEqual(inventory, [f'/api/runtimes/{runtime_id}/local-skills'
                                     for runtime_id in (RUNTIME, SECOND_RUNTIME)])

    def test_existing_agent_profile_protects_reused_dependency(self):
        self.install_operations()
        self.add_profile('team', token='team-admin')
        initial = self.state()
        initial['agents'][AGENT] = {
            'id': AGENT, 'name': 'Kit Feitato Analyst', 'workspace_id': WORKSPACE, 'runtime_id': SECOND_RUNTIME,
            'description': '[workbench agent key: feitato-analyst version: 4]',
        }
        initial.update(daemon_workspaces={'desktop': [dict(id=WORKSPACE, runtimes=[RUNTIME])],
                                          'team': [dict(id=WORKSPACE, runtimes=[SECOND_RUNTIME])]},
                       runtime_rows=[dict(id=rid, name=rid, provider='codex', runtime_mode='local',
                                          status='online', workspace_id=WORKSPACE) for rid in (RUNTIME, SECOND_RUNTIME)],
                       runtime_list_profiles=['desktop', 'team'], expected_runtime_tokens={SECOND_RUNTIME: 'team-admin'},
                       admin_requests=[], writes=[])
        self.save(initial)
        path = self.directory / '.multica/profiles/team' / f'kit-skill-releases-{WORKSPACE}.json'
        pending = {'pending': {'feipi-multica-operations': dict(id='lost', target='unconfirmed')}}
        path.write_text(json.dumps(pending))
        result = self.install(stdin='none\nnone\nnone\n1\n\ny\n', status=1)
        self.assertIn('未确认的导入', result.stderr)
        self.assertEqual(self.state()['writes'], [])
        self.assertEqual(json.loads(path.read_text()), pending)

    def test_apply_upgrades_a_registered_agent_using_its_existing_runtime(self):
        initial = self.state()
        initial['agents'][AGENT] = {
            'id': AGENT, 'name': 'Kit Feitato Analyst', 'workspace_id': WORKSPACE,
            'runtime_id': SECOND_RUNTIME, 'instructions': '旧版指令',
            'description': '[workbench agent key: feitato-analyst version: 4]',
        }
        initial.update(expected_runtime=SECOND_RUNTIME, runtime_rows=[], admin_requests=[])
        self.save(initial)
        output = self.install(stdin='none\nnone\nnone\n1\ny\n').stdout
        self.assertIn(f'Kit Feitato Analyst · v4 → v{ENGINEERING_VERSION}', output)
        self.assertNotIn('Agent 目标 Runtime', output)
        saved = self.state()
        self.assertEqual(set(saved['agents']), {AGENT})
        self.assertEqual(saved['agents'][AGENT]['runtime_id'], SECOND_RUNTIME)
        self.assertEqual(saved['agents'][AGENT]['description'], f'[workbench agent key: feitato-analyst version: {ENGINEERING_VERSION}]')
        self.assertEqual([path for method, path in saved['admin_requests'] if method == 'POST'],
                         [f'/api/runtimes/{SECOND_RUNTIME}/local-skills'])

    def test_apply_rechecks_confirmed_agents_before_workspace_writes(self):
        initial = self.state()
        initial['agents'][AGENT] = {'id': AGENT, 'name': GENERAL_EXECUTOR, 'workspace_id': WORKSPACE,
                                    'runtime_id': RUNTIME, 'instructions': '原有配置', 'updated_at': '确认前'}
        initial['change_agent_during_inventory'] = AGENT
        self.save(initial)
        result = self.install(status=1, stdin='none\nnone\nnone\n5\ny\n')
        self.assertIn(f'Agent 在确认后发生变化，请重新运行 apply：{GENERAL_EXECUTOR}', result.stderr)
        initial['agents'][AGENT]['updated_at'] = '清单查询期间更新'
        self.assertEqual(self.state(), initial)

    def test_apply_restores_an_archived_agent_only_when_selected(self):
        initial = self.state()
        initial['agents'][AGENT] = {
            'id': AGENT, 'name': GENERAL_EXECUTOR, 'workspace_id': WORKSPACE, 'runtime_id': RUNTIME,
            'archived_at': '2026-01-01', 'instructions': '归档前的配置',
        }
        self.save(initial)
        output = self.install(stdin='none\nnone\nnone\n5\ny\n').stdout
        self.assertIn('已归档，选择后恢复', output)
        saved = self.state()
        self.assertIsNone(saved['agents'][AGENT]['archived_at'])
        self.assertNotEqual(saved['agents'][AGENT]['instructions'], '归档前的配置')
        self.assertLess(saved['writes'].index(['skills', AGENT]), saved['writes'].index(['restore', AGENT]))

    def test_apply_lists_ambiguous_agent_without_blocking_unrelated_skills(self):
        initial = self.state()
        for number in (9, 10):
            agent_id = f'00000000-0000-4000-8000-{number:012}'
            initial['agents'][agent_id] = {'id': agent_id, 'name': GENERAL_EXECUTOR, 'workspace_id': WORKSPACE,
                                           'runtime_id': RUNTIME}
        self.save(initial)
        result = self.install(stdin='1\nnone\nnone\nnone\ny\n')
        self.assertIn(f'存在多个同名或同角色键 Agent：{GENERAL_EXECUTOR}', result.stdout)
        self.assertEqual(self.state()['agents'], initial['agents'])
        self.assertEqual(len(self.state()['skills']), 1)

    def declared_roles(self):
        sys.path.insert(0, str(ROOT / 'components/multica/runtime'))
        self.addCleanup(sys.path.pop, 0)
        from lib.config import agent_configs
        fields = ('version', 'name', 'workspace_skills', 'inherit_runtime_skills', 'forbidden')
        return {role: {k: data[k] for k in fields} for role, data in agent_configs('codex').items()}

    def test_local_mount_list_without_platform_writes(self):
        before = self.state()
        roles = self.declared_roles()
        allowed = {name for row in roles.values() for name in row['workspace_skills']}
        declared = json.loads((ROOT / 'components/multica/runtime/config/workspace-skills.json').read_text())
        self.assertEqual(allowed, set(declared) - {'feitato-mode', 'feipi-multica-consult-peer'})
        self.assertNotIn('feipi-multica-consult-peer', allowed)
        self.assertEqual(roles.pop('project-maintainer'), {
            'name': MAINTAINER, 'version': 2, 'workspace_skills': ['feipi-multica-operations'],
            'inherit_runtime_skills': False, 'forbidden': []})
        self.assertEqual(roles.pop('multica-requirements-manager'), {
            'version': 3, 'name': MANAGER, 'workspace_skills': INTAKE_SKILLS,
            'inherit_runtime_skills': False, 'forbidden': [],
        })
        self.assertEqual(roles.pop('general-task-executor'), {
            'version': GENERAL_VERSION,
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
        self.assertEqual({role['version'] for role in roles.values()}, {ENGINEERING_VERSION})
        self.assertLessEqual({'feipi-writing-compose-text', 'feitato-remove-ai-patterns'},
                             set(roles['feitato-verifier']['forbidden']))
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
        roles = self.declared_roles()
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

    def test_apply_requires_an_admin_terminal_and_running_daemon(self):
        initial = self.state()
        initial['stopped'] = True
        self.save(initial)
        self.install(status=1)
        self.assertEqual(self.state(), initial)
        self.env['MULTICA_TASK_ENV_FILE'] = str(self.directory / 'task-env')
        self.assertIn('管理员终端', self.install(status=1).stderr)
        self.assertEqual(self.state(), initial)

    def test_apply_stops_before_writes_when_skill_inventory_fails(self):
        self.env['MULTICA_FIXTURE_API'] = '1'
        initial = self.state()
        initial['fail_inventory'] = True
        self.save(initial)
        self.install(status=1)
        self.assertEqual(self.state(), initial)

    def test_gate_refuses_wrong_branch_or_role_and_open_candidate_cannot_close(self):
        self.env['MULTICA_FIXTURE_API'] = '1'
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
        self.assertEqual(json.loads(self.gate(*review).stdout)['status'], 'delivery')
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
