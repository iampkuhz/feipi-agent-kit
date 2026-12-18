"""经安装后的入口和合成平台切换工单，不接触本机项目。"""
import json
import os
import shutil
import stat

import test_project_run as fixture


WRITE = """from pathlib import Path
import subprocess
def git(*args):
    subprocess.run(['git', '-c', 'user.name=test', '-c', 'user.email=test@example.invalid', *args], check=True)
"""
STAGE = WRITE + """
Path('from_A.txt').write_text('第一张卡')
git('add', '--', 'from_A.txt')
"""
COMMIT = WRITE + "git('commit', '-qm', '交付', '--allow-empty')"
PROBE = WRITE + "Path('should-not-run').touch()"


class Handoff(fixture.ProjectFixture):
    def setUp(self):
        super().setUp()
        self.baseline()
        self.repo = self.root / 'alpha/repo'
        self.receipt = self.repo.parent / '.project-run.json'

    def denied(self, issue='B', script=PROBE, **env):
        error = self.finish(self.launch(issue, script, **env), False)
        self.assertFalse((self.repo / 'should-not-run').exists())
        return error

    def test_two_commit_paths_and_same_card_resume(self):
        self.finish(self.launch('A', STAGE, CARD='card-id'))
        before = self.git('rev-parse', 'HEAD')
        for name, args in [('second.txt', []), ('from_A.txt', ['--only', '--', 'from_A.txt'])]:
            script = WRITE + f"""
Path({name!r}).write_text('另一张卡')
git('add', '--', {name!r})
git('commit', '-qm', '跨卡', *{args!r})
"""
            self.assertIn('card-id', self.denied(script=script))
            self.assertEqual(self.git('rev-parse', 'HEAD'), before)
            self.assertFalse((self.repo / 'second.txt').exists())
            self.assertEqual((self.repo / 'from_A.txt').read_text(), '第一张卡')
            self.assertEqual(self.git('show', ':from_A.txt'), '第一张卡'.encode())

        self.denied('A', CARD='other-id')
        self.denied('A', CARD='card-id', REVISION='1')
        self.denied('A', CARD='card-id', MULTICA_AGENT_ID='other')
        self.denied('A', CARD='card-id', RUN='different')
        self.finish(self.launch('card-id', COMMIT, MULTICA_TASK_ID='next', RUN='next'))
        self.assertEqual(self.git('show', 'HEAD:from_A.txt'), '第一张卡'.encode())
        self.assertIn('重复提交', self.denied('card-id', COMMIT, MULTICA_TASK_ID='retry', RUN='retry'))
        self.assertEqual(self.git('rev-list', '--count', 'HEAD'), b'2\n')
        self.finish(self.launch('B', WRITE + "Path('second.txt').touch()"))

    def test_unowned_and_diagnostics(self):
        path = self.repo / 'AGENTS.md'
        path.write_text('人工修改')
        for staged in (False, True):
            if staged:
                self.git('add', '--', 'AGENTS.md')
            index = (self.repo / '.git/index').read_bytes()
            self.assertIn('来源不明', self.denied())
            self.finish(self.launch('B', []))
            self.finish(self.launch('B', ['git', 'status', '--short']))
            self.denied(script=['git', 'status', '--short', '--', 'AGENTS.md'])
            self.assertEqual(index, (self.repo / '.git/index').read_bytes())
            self.assertFalse(self.receipt.exists())
            self.assertEqual(path.read_text(), '人工修改')

    def test_untracked_and_hidden_changes(self):
        extra = self.repo / 'untracked'
        extra.write_text('未归属')
        self.denied()
        self.assertEqual(extra.read_text(), '未归属')
        extra.unlink()
        self.git('update-index', '--assume-unchanged', 'AGENTS.md')
        (self.repo / 'AGENTS.md').write_text('隐藏')
        self.assertIn('隐藏', self.denied())

    def test_clean_receipt_does_not_claim_later_external_edits(self):
        self.finish(self.launch('A', 'pass'))
        outside = self.repo / 'foreign'
        for staged in (False, True):
            outside.write_text('外部写入')
            if staged:
                self.git('add', '--', 'foreign')
            self.denied('A')
            self.assertEqual(outside.read_text(), '外部写入')

    def test_copy_of_checkout_cannot_reuse_receipt(self):
        self.finish(self.launch('A', STAGE))
        original = self.repo.parent / 'old'
        self.repo.rename(original)
        shutil.copytree(original, self.repo)
        self.denied('A')
        self.assertEqual(self.git('show', ':from_A.txt'), '第一张卡'.encode())

    def test_unchanged_head_and_porcelain_do_not_prove_ownership(self):
        self.finish(self.launch('A', STAGE + """
Path('AGENTS.md').write_text('甲')
Path('空 格\\n记录').write_text('乙')
Path('from_A.txt').write_text('丙')
"""))
        self.finish(self.launch('A', 'pass', RUN='new', MULTICA_TASK_ID='new'))
        status = self.git('status', '--porcelain')
        for name in ('AGENTS.md', '空 格\n记录', 'from_A.txt'):
            path = self.repo / name
            old = path.read_bytes()
            path.write_text('丁')
            self.assertEqual(self.git('status', '--porcelain'), status)
            self.denied('A')
            path.write_bytes(old)
        self.finish(self.launch('A', 'pass'))
        staged = self.repo / 'from_A.txt'
        staged.write_text('新索引')
        self.git('add', '--', 'from_A.txt')
        staged.write_text('丙')
        self.assertEqual(self.git('status', '--porcelain'), status)
        self.denied('A')

    def test_changed_head_and_stale_receipt(self):
        self.finish(self.launch('A', STAGE))
        stale = self.receipt.read_bytes()
        self.assertEqual(stat.S_IMODE(self.receipt.stat().st_mode), 0o600)
        self.assertNotIn(b'from_A.txt', stale)
        self.assertNotIn('第一张卡'.encode(), stale)
        self.finish(self.launch('A', COMMIT))
        self.receipt.write_bytes(stale)
        self.denied('A')
        self.denied('B')
        self.assertEqual(self.git('rev-list', '--count', 'HEAD'), b'2\n')

    def test_different_head_with_identical_index_and_worktree(self):
        self.finish(self.launch('A', STAGE))
        self.git('commit', '--only', '--allow-empty', '-qm', '外部提交')
        self.denied('A')
        self.assertEqual(self.git('show', ':from_A.txt'), '第一张卡'.encode())

    def test_partial_commit_retains_owner_and_new_stage_allows_same_command(self):
        self.finish(self.launch('A', STAGE + """
Path('extra').write_text('另交')
git('add', '--', 'extra')
git('commit', '-qm', '先交', '--only', '--', 'extra')
"""))
        self.denied()
        self.finish(self.launch('A', COMMIT))
        self.finish(self.launch('B', 'pass'))
        self.assertIn('重复提交', self.denied('A', COMMIT))
        self.finish(self.launch('A', WRITE + """
Path('from_A.txt').write_text('更新')
git('add', '--', 'from_A.txt')
"""))
        self.finish(self.launch('A', COMMIT))
        self.assertEqual(self.git('show', 'HEAD:from_A.txt'), '更新'.encode())

    def test_interrupted_after_staging_keeps_unknown_result(self):
        self.finish(self.launch('A', STAGE + "Path('../.project-run.json').unlink()"), False)
        self.denied('A')
        self.denied()
        self.assertEqual(self.git('show', ':from_A.txt'), '第一张卡'.encode())

    def test_bad_receipt_never_claims_changes(self):
        self.finish(self.launch('A', STAGE))
        old = self.receipt.read_bytes()
        self.receipt.chmod(0o644)
        self.denied('A')
        self.receipt.chmod(0o600)
        self.receipt.write_text('{')
        self.denied('A')
        self.receipt.unlink()
        self.denied('A')
        outside = self.home / 'outside'
        outside.write_bytes(old)
        outside.chmod(0o600)
        self.receipt.symlink_to(outside)
        self.denied('A')
        self.assertEqual(outside.read_bytes(), old)
        self.baseline('other')
        self.finish(self.launch('B', STAGE, project='other'))

    def test_failure_after_write_preserves_verified_changes(self):
        self.finish(self.launch('A', STAGE + 'raise SystemExit(3)'), False)
        self.denied()
        self.finish(self.launch('A', COMMIT, RUN='new', MULTICA_TASK_ID='new'))
        self.assertEqual(self.git('rev-list', '--count', 'HEAD'), b'2\n')

    def slow_snapshot(self):
        self.finish(self.launch('A', STAGE))
        entry = self.repo.parent / 'project-run'
        entry.write_text(entry.read_text().replace('RECHECK_INTERVAL = 15', 'RECHECK_INTERVAL = 1'))
        wrapper = self.home / 'git'
        wrapper.write_text(f"""#!/usr/bin/env python3
import os, sys, time
from pathlib import Path
if 'status' in sys.argv:
    Path('../snapshot').touch()
    time.sleep(1.1)
os.execv({shutil.which('git')!r}, sys.argv)
""")
        wrapper.chmod(0o700)
        return dict(PATH=str(self.home) + os.pathsep + os.environ['PATH'])

    def test_revoke_during_slow_snapshot_before_release(self):
        env = self.slow_snapshot()
        # 快照期间仅改变合成平台的指派，本地租约保持不变。
        self.cli.write_text(fixture.CLI.replace('print(json.dumps(row))', """
if cmd == ['issue', 'get'] and (root / 'snapshot').exists():
    row['assignee_id'] = 'other'
print(json.dumps(row))
"""))
        self.assertIn('指派', self.denied('A', COMMIT, **env))
        self.assertEqual(self.git('rev-list', '--count', 'HEAD'), b'1\n')
        self.assertEqual(self.git('show', ':from_A.txt'), '第一张卡'.encode())
        self.cli.write_text(fixture.CLI)
        self.finish(self.launch('A', COMMIT, RUN='new', MULTICA_TASK_ID='new'))

    def test_recheck_itself_expires_before_release(self):
        env = self.slow_snapshot()
        self.cli.write_text(fixture.CLI.replace('print(json.dumps(row))', """
if cmd == ['issue', 'get'] and (root / 'revoked').exists():
    row['assignee_id'] = 'other'
if cmd == ['project', 'resource'] and (root / 'snapshot').exists():
    import time
    (root / 'revoked').touch()
    time.sleep(1.2)
print(json.dumps(row))
"""))
        self.assertIn('复核超时', self.denied('A', COMMIT, **env))
        self.assertTrue((self.repo.parent / 'revoked').exists())
        self.assertEqual(self.git('rev-list', '--count', 'HEAD'), b'1\n')
        self.assertEqual(self.git('show', ':from_A.txt'), '第一张卡'.encode())
        self.cli.write_text(fixture.CLI)
        self.finish(self.launch('A', COMMIT, RUN='new', MULTICA_TASK_ID='new'))

    def test_supervisor_lost_after_commit(self):
        self.finish(self.launch('A', STAGE))
        process = self.launch('A', COMMIT + """
import time
Path('../committed').touch()
while not Path('../stop').exists():
    time.sleep(0.02)
""")
        self.until((self.repo.parent / 'committed').exists)
        group = int((self.repo.parent / '.project-run.pgid').read_text())
        try:
            process.kill()
            process.wait(timeout=5)
            self.assertIn('残留', self.denied())
        finally:
            (self.repo.parent / 'stop').touch()
        self.until(lambda: not fixture.group_alive(group))
        self.assertTrue(json.loads(self.receipt.read_bytes())['pending'])
        self.denied('A', COMMIT)
        self.denied()
        self.assertEqual(self.git('rev-list', '--count', 'HEAD'), b'2\n')
