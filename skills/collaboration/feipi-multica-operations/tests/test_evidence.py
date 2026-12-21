"""只读交接不代替验证、授权或结卡。"""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class Evidence(unittest.TestCase):
    def setUp(self):
        module = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/delivery.py'))
        self.run_check = module['evidence']
        self.args = SimpleNamespace(issue='card', comment='note', candidate='site/manual@r7')
        self.current = dict(id='card', workspace_id='space', status='delivery')
        self.start = dict(actor_id='maker', actor_type='agent', created_at='2026-01-10T10:00:00Z',
                          action='status_changed', details={'from': 'in_progress', 'to': 'in_review',
                                                           'handoff_to_type': 'agent', 'handoff_to_id': 'tester'})
        self.finish = dict(self.start, actor_id='tester', created_at='2026-01-10T10:03:00Z',
                           details={'from': 'in_review', 'to': 'delivery'})
        self.run_info = dict(id='run', workspace_id='space', issue_id='card', agent_id='tester',
                             status='completed', started_at='2026-01-10T10:00:01Z')
        self.file = dict(id='file', filename='report.xml', comment_id='note', uploader_type='agent',
                         uploader_id='tester', issue_id='card', workspace_id='space')
        self.post = dict(id='note', issue_id='card', author_id='tester', author_type='agent',
                         revision=1, source_task_id='run', created_at='2026-01-10T10:02:00Z',
                         content='- **实测对象** `site/manual@r7`\n- 尚未通过', attachments=[self.file])
        replies = {('issue', 'get', 'card'): self.current,
                   ('issue', 'runs', 'card'): [self.run_info],
                   ('issue', 'timeline', 'card', '--action', 'status_changed', '--tail', '2'): [self.start, self.finish],
                   ('issue', 'comment', 'list', 'card', '--thread', 'note', '--tail', '0'): [self.post]}
        self.enterContext(patch.dict(self.run_check.__globals__, client=lambda *args: replies[args]))
        self.enterContext(patch.dict('os.environ', MULTICA_WORKSPACE_ID='space'))

    def test_returns_original_even_when_review_did_not_pass(self):
        with redirect_stdout(StringIO()) as output:
            self.run_check(self.args)
        result = json.loads(output.getvalue())
        self.assertEqual(result['content'], self.post['content'])
        self.assertEqual(result['attachments'], [dict(id='file', filename='report.xml')])
        self.assertEqual(result['run'], 'run')
        self.assertNotIn('passed', result)

    def test_foreign_stale_or_ambiguous_source(self):
        for target, change in [
            (self.current, dict(workspace_id='other')), (self.current, dict(status='done')),
            (self.start, dict(issue_id='foreign')), (self.finish, dict(workspace_id='other')),
            (self.post, dict(workspace_id='other')), (self.post, dict(deleted_at='2026-01-10T10:04:00Z')),
            (self.run_info, dict(completed_at='2026-01-10T10:01:59Z')),
            (self.start, dict(actor_id='tester')), (self.start['details'], dict(handoff_to_id='other')),
            (self.finish['details'], {'from': 'blocked'}), (self.post, dict(author_id='maker')),
            (self.post, dict(content_truncated=True)), (self.file, dict(deleted_at='now')),
            (self.post, dict(attachments=[self.file, dict(self.file)])),
            (self.post, dict(revision=2)), (self.post, dict(parent_id='another')),
            (self.post, dict(issue_id='other')), (self.post, dict(source_task_id=None)),
            (self.post, dict(created_at='2026-01-10T10:03:01Z')), (self.run_info, dict(status='failed')),
            (self.run_info, dict(started_at='2026-01-10T09:59:59Z')), (self.run_info, dict(issue_id='other')),
            (self.run_info, dict(agent_id='other')), (self.file, dict(comment_id='other')),
            (self.file, dict(uploader_id='maker')), (self.post, dict(content='以前的交接')),
            (self.post, dict(content=self.post['content']+'\n- **实测对象** `site/manual@r8`')),
            (self.post, dict(content='- **实测对象** `site/manual@r70`'))]:
            with self.subTest(change=change), patch.dict(target, change), self.assertRaises(ValueError):
                self.run_check(self.args)

    def test_evidence_files_are_fetched_after_source_check(self):
        from tempfile import TemporaryDirectory
        from hashlib import sha256
        with TemporaryDirectory() as folder:
            root = Path(folder) / 'source'
            self.args.output_dir = root
            self.file['size_bytes'] = 3

            def fetch(cmd, *, output):
                self.assertFalse(output)
                self.assertIn(cmd[3], ('file', 'another'))
                self.assertEqual(cmd[1:5], ['attachment', 'download', cmd[3], '--output-dir'])
                (Path(cmd[-1]) / 'report.xml').write_bytes(b'raw')

            with patch.dict(self.run_check.__globals__, run_json=fetch):
                with patch.object(self.args, 'candidate', 'site/manual@r6'), self.assertRaises(ValueError):
                    self.run_check(self.args)
                self.assertFalse(root.exists())
                with redirect_stdout(StringIO()) as output:
                    self.run_check(self.args)
                record = json.loads(output.getvalue())
                self.assertNotIn('passed', record)
                item, = record['attachments']
                self.assertEqual(item['sha256'], sha256(b'raw').hexdigest())
                self.assertEqual(Path(item['path']).read_bytes(), b'raw')
                with self.assertRaises(FileExistsError):
                    self.run_check(self.args)
                self.assertEqual(Path(item['path']).read_bytes(), b'raw')
                self.args.output_dir = Path(folder) / 'same-name'
                with patch.dict(self.post, attachments=[self.file, dict(self.file, id='another')]), redirect_stdout(StringIO()) as output:
                    self.run_check(self.args)
                self.assertEqual(len({a['path'] for a in json.loads(output.getvalue())['attachments']}), 2)
                self.args.output_dir = Path(folder) / 'short'
                self.file['size_bytes'] += 1
                with self.assertRaisesRegex(ValueError, '大小'):
                    self.run_check(self.args)
