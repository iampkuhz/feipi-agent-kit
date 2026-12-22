import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import tasks
from drive import Failure

LINK = 'https://pan.baidu.com/s/fixture?pwd=demo'


class TestPan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='pan test ')
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.output = self.home/'取回'
        self.output.mkdir()
        self.file = self.output/'孔明传.apk'
        self.mode = self.home/'mode'
        self.calls = self.home/'calls'
        shutil.copyfile(ROOT/'tests/fixture.py', self.home/'bdpan')
        (self.home/'bdpan').chmod(0o700)
        self.env = dict(os.environ, HOME=str(self.home), XDG_STATE_HOME=str(self.home/'state'),
                        PATH=str(self.home)+os.pathsep+os.environ['PATH'])

    def invoke(self, *args, ok=True, link=LINK):
        result = subprocess.run([sys.executable, '-IB', ROOT/'scripts/pan.py', *args], cwd=self.output,
                                env=self.env, input=link, capture_output=True, text=True, timeout=45)
        self.assertEqual(result.returncode, 0 if ok else 1, result.stdout+result.stderr)
        self.assertNotIn(LINK, result.stdout+result.stderr)
        return json.loads(result.stdout)

    def choose(self):
        report = self.invoke('share', '--dir', '/资源', '--filter', '孔明传')
        self.assertEqual(report['types'], {'目录': 217, '.apk': 465, '.apks': 4})
        self.assertEqual((report['pages'], report['scanned'], len(report['items'])), (7, 686, 2))
        return report['items'][0]['selection']

    def transfer(self, mode='', ok=True):
        key = self.choose()
        self.mode.write_text(mode)
        report = self.invoke('transfer', key, '--dir', '/资源', ok=ok)
        if ok:
            self.assertEqual(report['phase'], 'pending' if mode == 'pending' else 'ready')
            self.assertNotEqual(report['task'], key)
            return report['task']
        return key

    def test_authorization_and_search(self):
        self.mode.write_text('logged-out')
        self.assertEqual(self.invoke('login')['status'], 'confirmation_required')
        self.assertEqual(self.invoke('login', '--confirmed')['status'], 'authorization_required')
        self.mode.write_text('')
        self.assertEqual(self.invoke('login')['status'], 'authenticated')
        report = self.invoke('search', '海风[720p]01.avi', '--dir', '/剧集/海风')
        self.assertEqual([i['name'] for i in report['items']], ['海风[720P]01.avi'])
        self.assertTrue(report['warnings'])
        self.assertEqual(report['items'][0]['view'], 'https://pan.baidu.com/view')
        self.assertEqual(len(self.invoke('search', '海风[720p]01.avi')['items']), 2)

    def test_browse_and_errors_are_read_only(self):
        self.assertNotIn('selection', self.invoke('share')['items'][0])
        key = self.choose()
        other = self.invoke('share', '--dir', '/资源/子目录1')['items'][0]
        self.assertNotEqual(other['selection'], key)
        self.invoke('share', link='https://example.org/s/sample', ok=False)
        for error in ('失效', '提取码', '权限'):
            self.mode.write_text(error)
            self.assertIn(error, self.invoke('share', ok=False)['error'])
        self.mode.write_text('changed')
        self.invoke('transfer', key, '--dir', '/资源', ok=False)
        self.mode.write_text('')
        self.invoke('transfer', key, '--dir', '/资源', link=LINK.replace('fixture', 'other'), ok=False)
        self.assertNotIn('select', self.calls.read_text())

    def test_uncertain_response_does_not_resubmit(self):
        key = self.transfer('timeout', ok=False)
        self.mode.write_text('')
        task = self.invoke('status', '--selection', key)
        self.assertEqual(task['phase'], 'ready')
        self.assertEqual(self.invoke('transfer', key, '--dir', '/资源')['task'], task['task'])
        self.assertEqual(self.calls.read_text().count('select'), 1)
        record = next((self.home/'state').rglob('*.json'))
        self.assertFalse(record.stat().st_mode & 0o077)
        self.assertNotIn('demo', record.read_text())
        self.assertNotIn('/s/fixture', record.read_text())

    def test_old_cleanup_cannot_target_a_new_transfer(self):
        first = self.transfer()
        self.invoke('cleanup', first)
        second = self.transfer()
        self.assertNotEqual(first, second)
        self.invoke('cleanup', first, '--local')
        self.invoke('cleanup', self.choose(), ok=False)
        self.assertEqual(self.invoke('status', second)['phase'], 'ready')
        self.assertEqual(self.calls.read_text().count('rm '), 2)

    def test_failed_removal_rechecks_identity_before_retry(self):
        key = self.transfer()
        self.invoke('download', key, self.output)
        self.mode.write_text('remove-failed')
        self.invoke('cleanup', key, ok=False)
        for change in ('new-file', 'new-folder', 'extra'):
            self.mode.write_text(change)
            self.invoke('cleanup', key, '--local', ok=False)
            self.assertEqual(self.file.read_bytes(), b'abc')
        self.assertEqual(self.calls.read_text().count('rm '), 1)
        self.mode.write_text('remove-lost')
        self.invoke('cleanup', key, ok=False)
        self.mode.write_text('new-folder')
        self.invoke('cleanup', key, '--local', ok=False)
        self.assertEqual(self.file.read_bytes(), b'abc')
        self.mode.write_text('')
        self.assertEqual(self.invoke('cleanup', key, '--local')['phase'], 'removed')
        self.assertFalse(self.file.exists())
        self.assertEqual(self.calls.read_text().count('rm '), 3)

    def test_pending_requires_readback(self):
        key = self.transfer('pending')
        self.invoke('download', key, self.output, ok=False)
        self.invoke('cleanup', key, ok=False)
        self.mode.write_text('')
        self.assertEqual(self.invoke('status', key)['phase'], 'ready')

    def test_reorder_download_cleanup(self):
        key = self.transfer('reverse')
        self.file.write_text('旧文件')
        self.invoke('download', key, self.output, ok=False)
        self.assertEqual(self.file.read_text(), '旧文件')
        self.file.unlink()
        for mode in ('partial', 'interrupted'):
            self.mode.write_text(mode)
            self.invoke('download', key, self.output, ok=False)
            self.assertEqual(list(self.output.iterdir()), [])
        self.mode.write_text('')
        record = self.invoke('download', key, self.output)['local']
        self.assertFalse(record['md5_verified'])
        self.assertEqual(self.file.read_bytes(), b'abc')
        self.assertEqual(record['sha256'], 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')
        self.assertEqual(self.invoke('cleanup', key)['phase'], 'removed')
        self.assertTrue(self.file.exists())
        self.assertIsNone(self.invoke('cleanup', key, '--local')['local'])
        self.assertFalse(self.file.exists())
        self.assertFalse((self.home/'cloud').exists())
        self.assertEqual(self.calls.read_text().count('rm '), 2)

    def test_replacement_during_local_hash_blocks_cloud_removal(self):
        key = self.transfer()
        self.invoke('download', key, self.output)
        original = tasks.checksums

        def replace_cloud(file):
            self.mode.write_text('new-file')
            return original(file)

        for retry in (False, True):
            if retry:
                self.mode.write_text('remove-failed')
                self.invoke('cleanup', key, ok=False)
            self.mode.write_text('')
            with patch.dict(os.environ, self.env), patch.object(tasks, 'checksums', replace_cloud):
                with self.assertRaisesRegex(Failure, '云端副本已变化'):
                    tasks.task('cleanup', key, local=True)
            self.assertEqual(self.file.read_bytes(), b'abc')
            self.assertEqual(self.calls.read_text().count('rm '), int(retry))

    def test_local_modification_during_cloud_removal_is_preserved(self):
        key = self.transfer()
        self.invoke('download', key, self.output)
        original = tasks.remove_cloud

        def change_local(path, state):
            self.file.write_bytes(b'new')
            original(path, state)

        with patch.dict(os.environ, self.env), patch.object(tasks, 'remove_cloud', change_local):
            with self.assertRaisesRegex(Failure, '本地副本已改变'):
                tasks.task('cleanup', key, local=True)
        self.assertEqual(self.file.read_bytes(), b'new')
        self.assertEqual(self.invoke('status', key)['phase'], 'removed')

    def test_changed_copies_preserved(self):
        key = self.transfer()
        self.invoke('download', key, self.output)
        for mode in ('other', 'new-folder', 'new-file', 'extra'):
            self.mode.write_text(mode)
            self.invoke('cleanup', key, '--local', ok=False)
        self.mode.write_text('')
        self.file.write_text('已修改')
        self.invoke('cleanup', key, '--local', ok=False)
        self.assertEqual(self.file.read_text(), '已修改')
        self.assertNotIn('rm ', self.calls.read_text())
        self.invoke('cleanup', '../其他', ok=False)

    def test_wrong_digest(self):
        key = self.transfer('bad-md5')
        self.invoke('download', key, self.output, ok=False)
        self.assertFalse(self.file.exists())
