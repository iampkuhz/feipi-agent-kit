import json
from pathlib import Path
import shlex
import sys
import unittest
from uuid import uuid4

COMPONENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(COMPONENT / 'maintenance' / 'feitato-trial'))
import preview as trial


class Workspace:
    def __init__(self):
        self.workspace, self.runtime = str(uuid4()), str(uuid4())
        self.command = ['multica', '--workspace-id', self.workspace]
        self.device = dict(id=self.runtime, workspace_id=self.workspace, provider='codex',
                           status='online', runtime_mode='local', metadata={'capabilities': ['local-worktree-v1']})
        self.workflow = dict(workspace_id=self.workspace, is_default=True, steps=[
            dict(status_key=key, handler={'type': 'none'}) for key in ('todo', 'in_progress', 'done', 'blocked')])
        names = trial.load_skill_policy(trial.HERE / 'skills.toml')['workspace_skills']
        self.catalog = [dict(workspace_id=self.workspace, name=name, id=str(uuid4())) for name in names]
        self.agents = []

    def __call__(self, *args):
        rows = {('runtime', 'list'): [self.device], ('workflow', 'get', 'default'): self.workflow,
                ('skill', 'list'): self.catalog, ('agent', 'list'): self.agents}
        for row in self.agents:
            rows['agent', 'get', row['id']] = row
        return rows[args]

    def create_from_preview(self, name=None):
        command = shlex.split(trial.preview(self, self.runtime, name))
        prefix = [*self.command, 'agent', 'create']
        assert command[:len(prefix)] == prefix
        params = iter(command[len(prefix):])
        fields = {key[2:].replace('-', '_'): value for key, value in zip(params, params, strict=True)}
        fields['custom_args'] = json.loads(fields['custom_args'])
        fields['max_concurrent_tasks'] = int(fields['max_concurrent_tasks'])
        row = dict(fields, id=str(uuid4()), workspace_id=self.workspace, skills=[], archived_at=None,
                   has_custom_env=False, mcp_config=None, mcp_config_redacted=False, runtime_config={},
                   disabled_runtime_skills=[])
        self.agents.append(row)
        return row


class DirectTrial(unittest.TestCase):
    def test_create_resume_and_verify(self):
        client = Workspace()
        alias = "Feitato 'Trial' $(date)"
        agent = client.create_from_preview(alias)
        self.assertEqual((agent['name'], agent['runtime_id'], agent['permission_mode']),
                         (alias, client.runtime, 'private'))
        self.assertEqual((agent['model'], agent['thinking_level'], agent['service_tier'],
                          agent['max_concurrent_tasks']), ('gpt-6.2-sol', 'medium', 'default', 3))
        self.assertEqual(agent['custom_args'], ['-c', 'agents.enabled=true', '-c', 'features.multi_agent=true',
                                               '-c', 'features.multi_agent_v2.enabled=true',
                                               '-c', 'features.respect_system_proxy=true'])
        self.assertIn('$feitato-mode', agent['instructions'])
        self.assertEqual(len(client.catalog), 50)
        self.assertTrue({'feitato-worker-contract', 'feitato-mode', 'feipi-multica-operations'}
                        <= {s['name'] for s in client.catalog})
        agent['skills'] = [dict(s, enabled=True) for s in client.catalog[:2]]
        add = shlex.split(trial.preview(client, client.runtime, alias))
        self.assertEqual(add[:-1], [*client.command, 'agent', 'skills', 'add', agent['id'], '--skill-ids'])
        self.assertCountEqual(add[-1].split(','), [s['id'] for s in client.catalog[2:]])
        agent['skills'] = [dict(s, enabled=True) for s in client.catalog]
        self.assertIsNone(trial.preview(client, client.runtime, alias))
        agent['skills'][0]['enabled'] = False
        with self.assertRaisesRegex(trial.CommandError, '停用'):
            trial.preview(client, client.runtime, alias)

    def test_block_unsafe_targets(self):
        client = Workspace()
        for alias in ('  ', '  --help'):
            with self.assertRaisesRegex(trial.CommandError, '试用名'):
                trial.preview(client, client.runtime, alias)
        agent = client.create_from_preview()
        for row, key, value, label in (
                (client.device, 'status', 'offline', '在线'),
                (client.workflow['steps'][0]['handler'], 'type', 'agent', '自动接力'),
                (client.catalog[0], 'workspace_id', str(uuid4()), '缺少'),
                (client.catalog[0], 'name', client.catalog[1]['name'], '重名'),
                (agent, 'runtime_id', str(uuid4()), 'runtime_id'),
                (agent, 'has_custom_env', True, '额外配置'),
                (agent, 'permission_mode', 'public_to', 'permission_mode')):
            with self.subTest(key=key):
                before = row[key]
                row[key] = value
                with self.assertRaisesRegex(trial.CommandError, label):
                    trial.preview(client, client.runtime)
                row[key] = before

    def test_trial_outside_managed_roles(self):
        from lib.config import agent_configs
        self.assertNotIn('Feitato', [a['name'] for a in agent_configs('codex').values()])
