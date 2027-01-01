import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class Folders(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='pan folder ')
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.mode = self.home/'mode'
        self.mode.write_text('')
        self.calls = self.home/'calls'
        for cli in ('bdp', 'BaiduPCS-Go'):
            tool = self.home/cli
            shutil.copyfile(ROOT/'tests/folder_fixture.py', tool)
            tool.chmod(0o700)
        (self.home/'tree.json').write_text(json.dumps({'/': 1, '/设备 甲': 2, '/相册': 3}))

    def invoke(self, *args, ok=True):
        env = dict(os.environ, HOME=str(self.home), PATH=str(self.home)+os.pathsep+os.environ['PATH'],
                   XDG_STATE_HOME=str(self.home/'state'))
        p = subprocess.run([sys.executable, '-IB', ROOT/'scripts/pan.py', 'folder', *args],
                           cwd=self.home, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0 if ok else 1, p.stdout+p.stderr)
        self.assertNotIn('private-output', p.stdout+p.stderr)
        return json.loads(p.stdout)

    def test_separate_login(self):
        self.mode.write_text('logged-out')
        self.assertEqual(self.invoke('login')['status'], 'confirmation_required')
        self.assertNotIn('bdp login', self.calls.read_text())
        self.mode.write_text('engine-failed')
        self.invoke('login', '--confirmed', ok=False)
        self.mode.write_text('')
        self.assertEqual(self.invoke('login', '--confirmed')['status'], 'session_present')

    def test_inventory(self):
        self.assertEqual(self.invoke('list', '/')['folders'], ['相册', '设备 甲'])
        report = self.invoke('scan', '/设备 甲', '--items')
        self.assertEqual(report['filename_dates'], dict(media=3, dated=2, first='2020-02-29', last='2021-04-03',
                                                        by_year={'2020': 1, '2021': 1}))
        self.assertEqual(len(report['items']), 4)
        self.assertEqual(report['extensions']['.zip'], 1)
        self.assertNotIn('bdp ls', self.calls.read_text())
        for mode in ('partial', 'truncated', 'escape', 'offline'):
            self.mode.write_text(mode)
            self.invoke('scan', '/设备 甲', ok=False)

    def test_camera_timestamps_and_tiff(self):
        sys.path.insert(0, str(ROOT/'scripts'))
        try:
            from folders import media_dates
        finally:
            sys.path.pop(0)
        names = ['2000-01-01_101010.TIFF', 'IMG20200229235959.jpg', '20200101246060.jpg',
                 '1700000000000.jpg', '2030-09-01.zip']
        dates = media_dates([(n, 1) for n in names])
        self.assertEqual((dates['media'], dates['dated']), (4, 2))
        self.assertEqual(dates['by_year'], {'2000': 1, '2020': 1})

    def test_large_inventory_survives_early_exit(self):
        self.mode.write_text('large')
        self.assertEqual(self.invoke('scan', '/设备 甲')['files'], 4)

    def test_preview_and_verify(self):
        for args in [('mkdir', '/相册/临时'), ('move', '/设备 甲', '/相册'),
                     ('rename', '/相册/设备 甲', '回忆')]:
            preview = self.invoke(*args)
            self.assertEqual(preview['status'], 'preview')
            result = self.invoke(*args, '--apply', preview['preview'])
            self.assertEqual(result['status'], 'verified')
            self.assertEqual(result['target'], preview['target'])
        self.assertEqual(self.invoke('list', '/相册')['folders'], ['临时', '回忆'])
        self.assertNotIn('bdp rm', self.calls.read_text())

    def test_reject_unsafe_paths_conflicts_and_stale_preview(self):
        for args in [('mkdir', '/相册'), ('mkdir', '/同名文件'), ('mkdir', '/a/../b'),
                     ('move', '/', '/相册'), ('move', '/设备 甲', '/设备 甲'),
                     ('rename', '/设备 甲', '子/文件'), ('rename', '/设备 甲', '相册'),
                     ('mkdir', '/A*'), ('mkdir', '//相册'), ('mkdir', '/换\n行')]:
            self.invoke(*args, ok=False)
        args = ('move', '/设备 甲', '/相册')
        ticket = self.invoke(*args)['preview']
        for mode in ('other', 'different', 'partial'):
            self.mode.write_text(mode)
            self.invoke(*args, '--apply', ticket, ok=False)
        self.assertNotIn('bdp mv', self.calls.read_text())
        self.assertNotIn('bdp mkdir', self.calls.read_text())

    def test_write_failure_no_replay(self):
        args = ('rename', '/设备 甲', '更名')
        preview = self.invoke(*args)['preview']
        for mode in ('timeout', 'replaced'):
            self.mode.write_text(mode)
            result = self.invoke(*args, '--apply', preview, ok=False)
            self.assertIn('待核对', result['error'])
        self.assertEqual(self.calls.read_text().count('bdp mv'), 2)
