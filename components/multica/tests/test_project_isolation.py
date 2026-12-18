"""模拟 Codex 注入和退出。使用实际安装的入口、Git 及本地交付工具。"""
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
from runpy import run_path
import subprocess
import sys
from unittest.mock import patch

import test_project_run as fixture
from test_project_handoff import PROBE, STAGE, WRITE
from lib.cli import CommandError
from lib.local_project import prepare
from lib.maintenance_checks import SKILL, local_gate
from lib.maintenance_release import lead_for


BEGIN = b'<!-- BEGIN MULTICA-RUNTIME (auto-managed; do not edit) -->\n'
END = b'<!-- END MULTICA-RUNTIME -->\n'
BRIEF = '本轮合成说明'.encode()
RESOURCE = '.multica/project/resources.json'


class Isolated(fixture.ProjectFixture):
    def setUp(self):
        super().setUp()
        self.repo = self.root / 'alpha/repo'
        self.baseline()
        self.work = self.repo.with_name('run')
        self.work.mkdir(mode=0o700)
        self.resource = self.client.resources['alpha'][0]
        self.resource['id'] = 'resource'
        self.resource['resource_ref']['local_path'] = str(self.work)
        self.receipt = self.repo.with_name('.project-run.json')
        self.cli.write_text(fixture.CLI.replace('print(json.dumps(row))', """
if cmd == ['issue', 'runs']:
    row[0]['work_dir'] = str(root / os.getenv('WORK', 'run'))
if cmd == ['project', 'resource']:
    row[0]['resource_ref']['local_path'] = str(root / os.getenv('DIR', 'run'))
    row[0]['id'] = os.getenv('RESOURCE', 'resource')
print(json.dumps(row))
"""))

    def install(self):
        with patch.dict(os.environ, HOME=str(self.home)), patch('builtins.input', return_value='y'), \
                redirect_stdout(StringIO()):
            prepare(self.client, self.client.projects['alpha'], [self.resource], 'd')

    def inject(self, brief=BRIEF):
        (self.work / 'AGENTS.md').write_bytes(BEGIN + brief + b'\n' + END)
        sidecar = self.work / RESOURCE
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        sidecar.write_text(json.dumps(dict(project_id='alpha', resources=[self.resource])))

    def teardown_run(self):
        (self.work / 'AGENTS.md').unlink()
        sidecar = self.work / RESOURCE
        sidecar.unlink()
        sidecar.parent.rmdir()
        sidecar.parent.parent.rmdir()

    def denied(self, card='A', **env):
        self.finish(self.launch(card, PROBE, **env), False)
        self.assertFalse((self.repo / 'should-not-run').exists())

    def test_reentry_resume_commit_and_delivery(self):
        self.install()
        base = self.git('rev-parse', 'HEAD').decode().strip()
        delivery = self.bind_delivery(base)
        self.inject()
        self.finish(self.launch('A', [], cwd=self.work))
        self.finish(self.launch('A', ['git', 'rev-parse', 'HEAD'], cwd=self.work))
        self.finish(self.launch('A', STAGE, cwd=self.work))
        original = self.receipt.read_bytes()
        self.assertNotIn(BRIEF, original)
        self.assertNotIn((self.repo / 'AGENTS.md').read_bytes(), original)
        self.assertNotIn(b'resources.json', original)
        self.assertEqual(self.git('diff', '--cached', '--name-only'), b'from_A.txt\n')
        self.teardown_run()
        self.inject(b'new')
        self.denied('B')
        self.denied(REVISION='1')
        self.finish(self.launch('A', 'pass', RUN='next', MULTICA_TASK_ID='next'))
        self.assertEqual(original, self.receipt.read_bytes())
        commit = WRITE + "git('commit', '--only', '-qm', '本次', '--', 'from_A.txt')"
        self.finish(self.launch('A', commit, RUN='next', MULTICA_TASK_ID='next'))
        head = self.git('rev-parse', 'HEAD').decode().strip()
        self.assertEqual(self.git('status', '--porcelain'), b'')
        self.assertEqual(json.loads(self.receipt.read_text())['state']['changes'], '')
        self.assertEqual(self.git('log', '--format=', '--name-only', base + '..' + head).strip(), b'from_A.txt')
        self.assert_delivery(base, head, *delivery)
        self.teardown_run()
        self.inject(b'another')
        self.finish(self.launch('B', ['git', 'rev-parse', 'HEAD']))
        self.teardown_run()
        self.assertEqual(self.git('status', '--porcelain'), b'')

    def bind_delivery(self, base):
        target = self.home / 'target'
        env = dict(PATH=os.environ['PATH'], HOME=str(self.home), GIT_ALLOW_PROTOCOL='file')

        def git(*args):
            return subprocess.check_output(['git', *args], cwd=target, env=env)

        target.mkdir()
        git('init', '-q', '-b', 'main')
        git('remote', 'add', 'origin', 'example:owner/alpha')
        git('fetch', '-q', str(self.repo), base)
        git('merge', '-q', '--ff-only', base)
        tool = SKILL / 'scripts/local_delivery.py'
        config = self.repo.with_name('local-delivery.json')
        config.write_text(json.dumps(dict(workspace='ws', project='alpha', source=str(self.repo),
            target=str(target), branch='main', paths=['from_A.txt'],
            check=[sys.executable, '-c', 'from pathlib import Path; assert list(Path().iterdir()) == [Path("from_A.txt")]'])))
        config.chmod(0o600)
        return tool, git, target

    def test_sync_shares_installed_entry_and_cannot_substitute_for_card(self):
        self.install()
        base = self.git('rev-parse', 'HEAD').decode().strip()
        tool, git, target = self.bind_delivery(base)
        self.cli.write_text(self.cli.read_text().replace('print(json.dumps(row))', """
if cmd == ['issue', 'get']:
    row.update(status='in_review', revision=1, blocked_count=0)
if not os.getenv('MULTICA_TASK_ID'):
    assert cmd[0] == 'project'
print(json.dumps(row))
"""))
        self.inject()
        for issue in ('A', 'B'):
            code = STAGE.replace('第一张卡', issue) + "git('commit', '-qm', '同一路径', '--', 'from_A.txt')"
            self.finish(self.launch(issue, code, cwd=self.work))
        head = self.git('rev-parse', 'HEAD').decode().strip()
        command = [sys.executable, '-I', str(tool)]
        self.assertIn('其他工单', self.finish(self.launch('B', command + ['apply', 'B', base, head],
                                                         cwd=self.work), False))
        self.assertEqual(git('rev-parse', 'HEAD').decode().strip(), base)
        self.assertNotIn(head.encode(), git('cat-file', '--batch-all-objects', '--batch-check=%(objectname)'))
        self.teardown_run()
        original = self.receipt.read_bytes()

        def terminal(action, *more, ok=True):
            env = dict(PATH=os.environ['PATH'], HOME=str(self.home), MULTICA_CLI_PATH=str(self.cli), ISSUE='')
            result = subprocess.run([*command, action, base, head, *more], cwd=self.repo, env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode == 0, ok, result.stderr)
            return json.loads(result.stdout) if ok else result.stderr

        plan = terminal('plan', '--sync')
        self.assertEqual(plan['paths'], ['from_A.txt'])
        entry = self.repo.with_name('project-run')
        raw = entry.read_bytes()
        for data, mode in [(raw.splitlines(keepends=True)[0], 0o700), (raw + b'#', 0o700), (raw, 0o600)]:
            entry.write_bytes(data)
            entry.chmod(mode)
            terminal('plan', '--sync', ok=False)
            terminal('sync', '--plan', plan['plan'], ok=False)
        # 即使替换为同头部、完整性标记正确的另一版本，也不能消费旧预检。
        body = raw.rpartition(b'\n# FeiPi sha256 ')[0] + b'\n# changed\n'
        entry.write_bytes(body + b'\n# FeiPi sha256 ' + hashlib.sha256(body).hexdigest().encode() + b'\n')
        entry.chmod(0o700)
        self.assertNotEqual(terminal('plan', '--sync')['plan'], plan['plan'])
        terminal('sync', '--plan', plan['plan'], ok=False)
        self.assertEqual(git('rev-parse', 'HEAD').decode().strip(), base)
        self.assertNotIn(head.encode(), git('cat-file', '--batch-all-objects', '--batch-check=%(objectname)'))
        self.assertEqual(self.receipt.read_bytes(), original)
        entry.write_bytes(raw)
        # 真实入口的进程占用目录，另一个终端不得在相同目录并发交付。
        child = self.launch('B', fixture.WRITE, cwd=self.work)
        self.until((self.repo.parent / 'tmp/B').exists)
        terminal('sync', '--plan', plan['plan'], ok=False)
        self.assertEqual(git('rev-parse', 'HEAD').decode().strip(), base)
        (self.repo.parent / 'go').touch()
        self.finish(child)
        self.assertEqual(self.receipt.read_bytes(), original)
        proof = terminal('sync', '--plan', plan['plan'])
        self.assertEqual(proof['stage'], 'sync')
        self.assertEqual(terminal('sync', '--plan', plan['plan']), proof)
        self.assertEqual(git('rev-parse', 'HEAD').decode().strip(), head)
        self.assertEqual(git('rev-list', '--count', base + '..HEAD').strip(), b'2')
        self.assertEqual((target / 'from_A.txt').read_text(), 'B')
        self.assertEqual(self.receipt.read_bytes(), original)
        self.assertFalse(self.repo.with_name('delivery-B.json').exists())

    def assert_delivery(self, base, head, tool, git, target):
        card = dict(project_id='alpha', workspace_id='ws', id='A', status='in_review', assignee_id='a',
                    revision=1, description_revision=0, delivery_resource='resource')
        # 在隔离合成平台中走实际交付端，核实可达提交和同轮结果门禁。
        script = f"""from runpy import run_path
from pathlib import Path
card = {card!r}
run_path({str(tool)!r})['deliver'](Path.cwd(), card, {base!r}, {head!r}, None, lambda: card)
"""
        self.finish(self.launch('A', script, cwd=self.work, RUN='next', MULTICA_TASK_ID='next'))
        proof = run_path(str(tool))['verify'](self.repo, card)
        self.assertEqual(proof['files'], ['from_A.txt'])
        self.assertEqual(git('rev-parse', 'HEAD').decode().strip(), head)
        self.assertEqual(git('log', '--format=', '--name-only', base + '..HEAD').strip(), b'from_A.txt')
        self.assertEqual(git('status', '--porcelain'), b'')
        self.assertFalse((target / RESOURCE).exists())
        self.assertEqual((target / 'AGENTS.md').read_bytes(), (self.repo / 'AGENTS.md').read_bytes())

        active = dict(id='next', status='running', agent_id='a', issue_id='A', workspace_id='ws',
                      work_dir=str(self.work))

        def client(*args):
            if args == ('issue', 'runs', 'A', '--active'):
                return [active]
            if args[:3] == ('issue', 'comment', 'list'):
                return [dict(issue_id='A', source_task_id='next', author_id='a', author_type='agent',
                             revision=1, content=head + ' ' + proof['receipt'])]
            return self.client(*args)

        record = dict(scope='implement', delivery='local', artifact=head)
        local_gate(client, dict(card, revision=2), 'next', record)
        with patch.dict(self.resource, id='replaced'), self.assertRaises(CommandError):
            local_gate(client, dict(card, revision=2), 'next', record)
        for work_dir in (str(self.repo), None):
            with patch.dict(active, work_dir=work_dir), self.assertRaisesRegex(ValueError, '实际目录'):
                local_gate(client, dict(card, revision=2), 'next', record)

    def test_each_original_ending_survives_two_injections(self):
        self.install()
        for ending in (b'', b'\n', b'\r\n', b'\n\n'):
            with self.subTest(ending=ending):
                original = b'alpha' + ending
                (self.repo / 'AGENTS.md').write_bytes(original)
                self.git('commit', '-qm', '合成原文', '--', 'AGENTS.md')
                self.inject()
                self.inject(b'updated')
                self.finish(self.launch('A', ['git', 'rev-parse', 'HEAD']))
                self.teardown_run()
                self.assertEqual((self.repo / 'AGENTS.md').read_bytes(), original)
                self.assertEqual(self.git('status', '--porcelain'), b'')

    def test_in_repo_injection_is_never_subtracted(self):
        self.install()
        self.inject()
        path = self.repo / 'AGENTS.md'
        original = path.read_bytes()
        block = b'\n\n' + BEGIN + b'<!-- MULTICA-RUNTIME original-boundary: "" -->\n' + BRIEF + b'\n' + END
        for edit in (block, block * 2, block + b'extra', block.replace(BRIEF, b'forged'), b'extra' + block):
            path.write_bytes(original + edit)
            self.denied()
            self.assertEqual(path.read_bytes(), original + edit)
        path.write_bytes(original)
        resource = self.repo / RESOURCE
        resource.parent.mkdir(parents=True)
        resource.write_bytes((self.work / RESOURCE).read_bytes())
        self.denied()
        (self.repo / '.git/info/exclude').write_text(RESOURCE + '\n')
        self.denied()
        self.assertEqual(resource.read_bytes(), (self.work / RESOURCE).read_bytes())
        resource.unlink()
        (self.repo / 'extra').touch()
        self.denied()
        self.git('add', '--', 'extra')
        self.denied()
        self.assertEqual(self.git('diff', '--cached', '--name-only'), b'extra\n')
        self.assertFalse(self.receipt.exists())

    def test_cannot_adopt_preexisting_data_or_change_directories(self):
        entry = self.repo.with_name('project-run')
        before = entry.read_bytes()
        self.inject()
        with self.assertRaises(CommandError):
            self.install()
        self.assertEqual(entry.read_bytes(), before)
        self.denied()
        self.teardown_run()
        self.install()
        for change in (dict(WORK='repo'), dict(DIR='repo'), dict(RESOURCE='unknown')):
            self.denied(**change)
        saved = self.work.rename(self.work.with_name('saved'))
        self.work.symlink_to(saved)
        self.denied()
        self.work.unlink()
        self.work.mkdir(mode=0o700)
        self.denied()
        self.work.rmdir()
        saved.rename(self.work)
        (self.repo / '.multica').symlink_to(self.work)
        self.denied()
        self.assertFalse(self.receipt.exists())

    def test_upgrade_retains_previous_dirty_state(self):
        with patch.dict(self.resource['resource_ref'], local_path=str(self.repo)):
            self.finish(self.launch('A', STAGE, DIR='repo'))
        previous = self.receipt.read_bytes()
        with self.assertRaises(CommandError):
            self.install()
        self.assertEqual(previous, self.receipt.read_bytes())
        self.assertEqual(self.git('show', ':from_A.txt'), '第一张卡'.encode())

    def test_original_resource_with_trailing_separator(self):
        with patch.dict(self.resource['resource_ref'], local_path=str(self.repo) + '/'):
            self.install()
        self.cli.write_text(fixture.CLI.replace('local_path=str(Path.cwd())', "local_path=str(Path.cwd()) + '/'"))
        self.finish(self.launch('A', ['git', 'rev-parse', 'HEAD']))
        self.inject()
        (self.repo / 'AGENTS.md').write_bytes((self.work / 'AGENTS.md').read_bytes())
        self.denied()

    def test_release_and_install_validate_distinct_boundaries(self):
        def lead():
            return lead_for(self.client, self.client.projects['alpha'], {'a': self.client.agent},
                            [self.resource], {'r': self.client('runtime', 'list')[0]})

        self.assertEqual(lead()['id'], 'a')
        with patch.dict(self.resource['resource_ref'], local_path=str(self.home / 'run')):
            with self.assertRaises(CommandError):
                lead()
        self.git('update-index', '--skip-worktree', 'AGENTS.md')
        with self.assertRaises(CommandError):
            self.install()
        self.assertIn(b'S ', self.git('ls-files', '-v'))

    def test_runtime_files_have_no_authority(self):
        self.install()
        self.inject()
        for name in ('AGENTS.md', RESOURCE):
            path = self.work / name
            path.write_bytes(path.read_bytes() + BEGIN + BRIEF + END)
        (self.repo / 'unclaimed').touch()
        self.denied(cwd=self.work)
        self.assertFalse(self.receipt.exists())

    def test_concurrent_and_interrupted_command(self):
        self.install()
        self.inject()
        child = self.launch('A', STAGE + fixture.WRITE)
        self.until((self.repo.parent / 'tmp/A').exists)
        self.denied('B')
        self.work.rename(self.work.with_name('old'))
        self.work.mkdir(mode=0o700)
        self.finish(child, False)
        self.assertTrue(json.loads(self.receipt.read_text())['pending'])
        self.work.rmdir()
        self.work.with_name('old').rename(self.work)
        self.denied()
        self.denied('B')
        self.assertEqual(self.git('show', ':from_A.txt'), '第一张卡'.encode())
