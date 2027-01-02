from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.config import AGENT_FIELDS, agent_configs
from lib.context_update import PRINCIPLE, SEATS, preview_context, sync_context
from lib.cli import CommandError


class ContextSync(unittest.TestCase):
    def setUp(self):
        self.roles = agent_configs('codex')
        self.rows = {}
        for key in SEATS:
            role = self.roles[key]
            text = role['instructions']
            sentence = next(s for s in text.split('。') if PRINCIPLE in s)
            fields = {k: role[k] for k in AGENT_FIELDS if k in role}
            self.rows[key] = dict(fields, id=key, workspace_id='w', updated_at='t', runtime_bound=True,
                                  description=f'[workbench agent key: {key} version: 9]',
                                  instructions=text.replace(sentence + '。', ''),
                                  visibility='private', permission_mode='private',
                                  skills=[dict(id='p', name=PRINCIPLE, enabled=True)])
        self.changes = {key: SimpleNamespace(current=row) for key, row in self.rows.items()}
        self.skill = SimpleNamespace(current=dict(id='p'), action='升级', selected=True, full_only=False)
        self.writes = []

        def call(_, action, *args, **kwargs):
            if action == 'list':
                return list(self.rows.values())
            if action == 'get':
                return self.rows[args[0]].copy()
            self.assertEqual(action, 'update')
            uid, flag, target = args
            self.assertEqual(flag, '--instructions')
            self.writes.append(uid)
            self.rows[uid]['instructions'] = target

        self.client = Mock(workspace='w', side_effect=call)

    def preview(self):
        return preview_context(self.client, self.roles, self.changes, self.skill)

    def test_idempotent_and_no_binding_change(self):
        updates = self.preview()
        sync_context(self.client, updates)
        self.assertFalse(self.writes)
        sync_context(self.client, updates, write=True)
        self.assertEqual(self.writes, list(SEATS))
        self.assertEqual(self.preview(), [])

    def test_interrupted_write_resumes_only_missing_seats(self):
        updates = self.preview()
        self.rows[SEATS[1]]['updated_at'] = 'new'
        with self.assertRaises(CommandError):
            sync_context(self.client, updates, write=True)
        self.assertEqual(self.writes, [SEATS[0]])
        sync_context(self.client, self.preview(), write=True)
        self.assertEqual(self.writes, list(SEATS))

    def test_drift_or_disabled_binding_stops_before_write(self):
        updates = self.preview()
        row = self.rows[SEATS[0]]
        row['updated_at'] = 'new'
        with self.assertRaises(CommandError):
            sync_context(self.client, updates, write=True)
        row['instructions'] += '自定义'
        with self.assertRaises(CommandError):
            self.preview()
        row['skills'][0]['enabled'] = False
        with self.assertRaises(CommandError):
            self.preview()
        self.assertFalse(self.writes)
