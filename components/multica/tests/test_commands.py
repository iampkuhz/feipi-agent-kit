"""从 Workbench 公开入口验收当前 Multica 命令。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).with_name('fixtures') / 'native_cli.py'
PROJECT = '00000000-0000-4000-8002-000000000001'
HEAD, MERGE, TIP = ('1'*40, '2'*40, '3'*40)


class WorkbenchMultica(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix='kit-multica-test-')
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name).resolve()
        self.state_file = self.directory / 'platform.json'
        self.cli = self.directory / 'multica'
        for executable in (self.cli, self.directory / 'gh'):
            shutil.copyfile(FIXTURE, executable)
            executable.chmod(0o700)
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(('MULTICA_', 'GIT_CONFIG_COUNT'))}
        self.env.update(MULTICA_FIXTURE=str(self.state_file),
                        PATH=str(self.directory) + os.pathsep + os.environ['PATH'])
        self.save({'agents': {}, 'workflows': {}, 'writes': [], 'tip': TIP, 'comparison': 'ahead',
                   'pr': {'base': {'repo': {'full_name': 'owner/repo'}, 'ref': 'main'},
                          'head': {'sha': HEAD}, 'merged': True, 'merge_commit_sha': MERGE}})

    def save(self, data):
        self.state_file.write_text(json.dumps(data), encoding='utf-8')

    def state(self):
        return json.loads(self.state_file.read_text(encoding='utf-8'))

    def invoke(self, *args, expected=0, kit=ROOT):
        result = subprocess.run([str(kit/'workbench'), 'multica', *args], cwd=self.directory,
                                env=self.env, capture_output=True, text=True, timeout=35)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result.stdout

    def target(self):
        return ['--workspace', '试点', '--runtime', '试点执行机', '--cli', str(self.cli)]

    def test_agent_roles_reuse_instances_and_apply_precise_skills(self):
        args = ['agent', 'apply', *self.target()]
        self.invoke(*args, '--preview')
        self.assertEqual(self.state()['writes'], [])
        self.invoke(*args)
        original = self.state()
        self.assertEqual(len(original['agents']), 4)
        implementer = next(row for row in original['agents'].values() if row['name'] == 'Feitato Implementer')
        self.assertIn('负责实现和自测', implementer['instructions'])
        self.assertEqual(implementer['skills'], [{'id': 'skill-id', 'enabled': True}])
        result = self.invoke(*args, '--role', 'feitato-implementer')
        self.assertIn('feitato-implementer', result)
        self.assertEqual(self.state(), original)

    def test_workflow_uses_real_role_ids_and_stops_before_binding_on_failure(self):
        self.invoke('agent', 'apply', *self.target())
        args = ['workflow', 'apply', *self.target(), '--name', '独立试点', '--project', PROJECT]
        state = self.state()
        self.invoke(*args, '--preview')
        self.assertEqual(self.state(), state)
        self.invoke(*args)
        state = self.state()
        workflow = next(iter(state['workflows'].values()))
        self.assertEqual(workflow['project_ids'], [PROJECT])
        self.assertEqual({step['handler']['id'] for step in workflow['steps'] if 'handler' in step},
                         set(state['agents']))
        self.invoke(*args[:-2], expected=1)
        self.invoke(*args[:-1], '00000000-0000-4000-8002-000000000002', expected=1)
        self.assertEqual(self.state(), state)
        state['fail_workflow'] = True
        self.save(state)
        self.invoke(*args, expected=1)
        self.assertEqual(self.state(), state)

    def test_verify_merge_checks_expected_head_base_and_actual_landing(self):
        args = ['verify', 'merge', '--repo', 'owner/repo', '--pr', '9', '--head', HEAD]
        self.assertEqual(json.loads(self.invoke(*args, '--base', 'main'))['merge_commit'], MERGE)
        state = self.state()
        state['pr']['base']['ref'] = 'develop/v2'
        self.save(state)
        self.invoke(*args, '--base', 'main', expected=1)
        self.assertEqual(json.loads(self.invoke(*args, '--base', 'develop/v2'))['base'], 'develop/v2')
        state['comparison'] = 'diverged'
        self.save(state)
        self.invoke(*args, '--base', 'develop/v2', expected=1)
        state['comparison'] = 'ahead'
        state['pr']['merged'] = False
        self.save(state)
        self.invoke(*args, '--base', 'develop/v2', expected=1)
        state['pr']['merged'] = True
        state['pr']['head']['sha'] = '4'*40
        self.save(state)
        self.invoke(*args, '--base', 'develop/v2', expected=1)

    def test_feitato_prepare_uses_launch_context_and_pinned_kit(self):
        launch = self.directory / 'launch'
        checkout = launch / 'project'
        checkout.mkdir(parents=True)
        context = launch / '.multica/project/resources.json'
        context.parent.mkdir(parents=True)
        args = ['feitato', 'prepare', '--launch', str(launch), '--checkout', str(checkout)]
        context.write_text('{}')
        self.assertEqual(json.loads(self.invoke(*args)), {'status': 'disabled'})

        def git(where, *argv):
            return subprocess.check_output(['git', '-C', str(where), *argv], env=self.env,
                                           stderr=subprocess.PIPE, text=True).strip()

        git(checkout, 'init', '-q')
        git(checkout, 'remote', 'add', 'origin', 'https://github.com/example/project.git')
        (checkout / '.gitignore').write_text('/.agents/skills/\n')
        git(checkout, 'add', '.gitignore')
        git(checkout, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
            '-c', 'commit.gpgSign=false', 'commit', '-qm', 'fixture')
        data = {'project_id': PROJECT, 'resources': [{'id': 'resource', 'resource_type': 'github_repo',
                 'resource_ref': {'url': 'https://github.com/example/project.git', 'ref': git(checkout, 'rev-parse', 'HEAD')}}]}
        kit = self.directory / 'kit'
        git(self.directory, 'clone', '--quiet', '--shared', str(ROOT), str(kit))
        pins = {'kit_commit': git(kit, 'rev-parse', 'HEAD'),
                'mode_tree': git(kit, 'rev-parse', 'HEAD:skills/feitato/feitato-mode')}
        data['project_description'] = 'feitato-mode-bootstrap: '+json.dumps(pins)
        context.write_text(json.dumps(data))
        self.invoke(*args, expected=1, kit=kit)
        git(kit, 'remote', 'set-url', 'origin', 'https://github.com/iampkuhz/feipi-agent-kit.git')
        first = json.loads(self.invoke(*args, kit=kit))
        self.assertEqual(first['status'], 'installed')
        self.assertEqual(json.loads(self.invoke(*args, kit=kit))['status'], 'unchanged')
        self.assertEqual(git(checkout, 'status', '--porcelain'), '')
        pins['mode_tree'] = '0'*40
        data['project_description'] = 'feitato-mode-bootstrap: '+json.dumps(pins)
        context.write_text(json.dumps(data))
        self.invoke(*args, expected=1, kit=kit)
