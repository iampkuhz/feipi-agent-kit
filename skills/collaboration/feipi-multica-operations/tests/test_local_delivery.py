"""真实的独立 Git 仓库与合成数据。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import local_delivery as local


def git(repo, *args):
    return subprocess.check_output(['git', '-C', repo, *args], stderr=subprocess.PIPE).decode().strip()


class LocalDelivery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        root = self.root / 'project'
        self.repo = repo = root / 'repo'
        repo.mkdir(parents=True)
        (root / 'tmp').mkdir()
        self.target = target = self.root / 'daily'
        git(repo, 'init', '-b', 'main')
        git(repo, 'config', 'user.name', 'Test')
        git(repo, 'config', 'user.email', 'test@example.invalid')
        origin = str(self.root / 'source.git')
        git(self.root, 'init', '-q', '--bare', origin)
        git(repo, 'remote', 'add', 'origin', origin)
        (repo / 'src').mkdir()
        (repo / 'src/old').write_text('old')
        (repo / 'src/run.py').write_text('pass')
        (repo / '.gitignore').write_text('archive/\n*.tmp\n')
        self.base = self.commit(repo)
        git(self.root, 'clone', '--no-local', str(repo), str(target))
        git(target, 'remote', 'set-url', 'origin', origin)
        (target / 'archive').mkdir()
        (target / 'archive/code.py').write_text('private')
        (target / 'notes').write_text('local')
        self.files = ['src/run.py', 'src/old', 'src/模块.py']
        (repo / 'src/run.py').write_text('import 模块')
        (repo / 'src/old').unlink()
        (repo / 'src/模块.py').write_text('assert not __import__("os").path.exists("archive")')
        self.head = self.commit(repo)
        self.card = dict(id='card', status='in_review', revision=1, workspace_id='w', project_id='p',
                         assignee_id='lead', delivery_resource='isolated')
        identity = dict(workspace='w', project='p', daemon='local', origin=local.sha(origin.encode()))
        self.install(identity)
        self.config = dict(workspace='w', project='p', source=str(repo), target=str(target),
                           branch='main', paths=['src'], check=[sys.executable, 'src/run.py'])
        self.bind()

    def install(self, identity, version='v1'):
        entry = self.repo.with_name('project-run')
        source = (f'# FeiPi project-run {version} ' + json.dumps(identity) + '\npass\n').encode()
        entry.write_bytes(source + b'\n# FeiPi sha256 ' + local.sha(source).encode() + b'\n')
        entry.chmod(0o700)

    def bind(self):
        path = self.repo.parent / 'local-delivery.json'
        path.write_text(json.dumps(self.config))
        path.chmod(0o600)

    def commit(self, repo):
        git(repo, 'add', '-A', '--', '.')
        git(repo, 'commit', '-m', 'test')
        return git(repo, 'rev-parse', 'HEAD')

    def authorize(self, card):
        # 合成受管入口的待执行记录。实际写入和跨卡反例见组件的 test_project_history。
        ids = [(p.stat().st_dev, p.stat().st_ino) for p in (self.repo, self.repo / '.git')]
        scope = [local.project_identity(self.repo), card['assignee_id'], card['revision'], card.get('description'), ids]
        owner = dict(issue=card['id'], scope=local.sha(json.dumps(scope, sort_keys=True).encode()),
                     resource=self.card['delivery_resource'])
        policy = local.sha(self.repo.with_name('local-delivery.json').read_bytes())
        url, endpoint = local.push_destination(self.repo)
        targets = dict(local=policy, target=local.local_identity(self.target),
                       push=url, endpoint=endpoint)
        history = dict(owner=owner, base=self.base, head=self.head, local_floor=self.base, targets=targets)
        record = dict(version=2, pending=True, sending=False, history=history, owner=owner, destinations=targets,
                      state=dict(head=self.head))
        record['checksum'] = local.sha(json.dumps(record, sort_keys=True).encode())
        self.repo.with_name('.project-run.pgid').write_text(str(os.getpgrp()))
        path = self.repo.with_name('.project-run.json')
        path.write_text(json.dumps(record))
        path.chmod(0o600)

    def send(self, read=None):
        self.authorize(self.card)
        return local.deliver(self.repo, self.card, self.base, self.head, self.files, read or (lambda: self.card))

    def blocked(self, match):
        with self.assertRaisesRegex(ValueError, match):
            self.send()
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.base)
        self.assertFalse(local.receipt(self.repo, self.card).exists())

    def test_actual_checkout_and_result_required(self):
        with self.assertRaises(ValueError):
            local.verify(self.repo, self.card)
        proof = self.send()
        self.assertEqual(proof, self.send())
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.head)
        self.assertEqual((self.target / 'archive/code.py').read_text(), 'private')
        self.assertEqual((self.target / 'notes').read_text(), 'local')
        self.assertFalse((self.target / 'src/old').exists())
        self.assertEqual((self.target / 'src/模块.py').read_bytes(), (self.repo / 'src/模块.py').read_bytes())
        published = dict(self.card, revision=2)
        post = dict(issue_id='card', author_type='agent', author_id='lead', source_task_id='run',
                    revision=1, content=self.head + ' ' + proof['receipt'])
        self.assertEqual(local.gate(self.repo, published, 'run', lambda *args: [post]), proof)
        for card, comment in [(dict(published, revision=3), post), (dict(published, title='changed'), post),
                              (published, dict(post, content=self.head)), (published, dict(post, source_task_id='old'))]:
            with self.assertRaises(ValueError):
                local.gate(self.repo, card, 'run', lambda *args: [comment])
        with self.assertRaises(ValueError):
            local.verify(self.repo, dict(self.card, revision=2))
        (self.target / 'src/run.py').write_text('new local edit')
        with self.assertRaises(ValueError):
            local.verify(self.repo, self.card)

    def test_ignored_collision_and_unrelated_dirty_file(self):
        (self.target / '.git/info/exclude').write_text('模块.py\n')
        (self.target / 'src/模块.py').write_text('local')
        self.blocked('占用')
        self.assertEqual((self.target / 'src/模块.py').read_text(), 'local')
        (self.target / 'src/模块.py').unlink()
        (self.target / '.gitignore').write_text('unrelated')
        self.send()
        self.assertEqual((self.target / '.gitignore').read_text(), 'unrelated')

    def test_hidden_local_edits_and_link(self):
        path = self.target / 'src/run.py'
        path.write_text('local')
        git(self.target, 'update-index', '--assume-unchanged', 'src/run.py')
        self.blocked('源码内容')
        path.unlink()
        path.symlink_to(self.target / 'notes')
        self.blocked('符号链接')

    def test_scope_history_and_inventory(self):
        self.files.pop()
        self.blocked('清单不一致')
        self.files.append('src/模块.py')
        self.config['paths'] = ['src/run.py']
        self.bind()
        self.blocked('范围')
        self.config['paths'] = ['src']
        self.bind()
        (self.repo / 'secret').write_text('temporary')
        self.commit(self.repo)
        (self.repo / 'secret').unlink()
        self.head = self.commit(self.repo)
        self.blocked('中间提交')

    def test_missing_module_and_untracked_code(self):
        (self.repo / 'src/new.py').write_text('pass')
        self.blocked('未提交')
        (self.repo / 'src/new.py').unlink()
        (self.repo / 'src/模块.py').unlink()
        self.files.remove('src/模块.py')
        self.head = self.commit(self.repo)
        # 用独立基线生成漏交依赖的单提交候选。
        self.head = git(self.repo, 'commit-tree', 'HEAD^{tree}', '-p', self.base, '-m', 'missing')
        git(self.repo, 'update-ref', 'HEAD', self.head)
        (self.repo / 'src/模块.py').write_text('pass')
        (self.repo / '.git/info/exclude').write_text('模块.py\n')
        self.blocked('测试失败')

    def test_wrong_binding_or_branch(self):
        self.config['project'] = 'other'
        self.bind()
        self.blocked('项目')
        self.config['project'] = 'p'
        self.bind()
        git(self.target, 'switch', '-c', 'other')
        self.blocked('分支')

    def test_linked_checkout_and_drift(self):
        git(self.repo, 'switch', '--detach', self.base)
        git(self.repo, 'worktree', 'add', str(self.root / 'candidate'), 'main')
        with self.assertRaisesRegex(ValueError, '测试期间'):
            self.send(lambda: dict(self.card, revision=2))
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.base)
        def change():
            (self.target / 'src/run.py').write_text('new local edit')
            return self.card
        with self.assertRaisesRegex(ValueError, '源码内容'):
            self.send(change)
        self.assertEqual((self.target / 'src/run.py').read_text(), 'new local edit')

    def test_multi_commit_fast_forward_and_stale_main(self):
        (self.repo / 'src/run.py').write_text('import 模块\n')
        self.head = self.commit(self.repo)
        self.send()
        git(self.target, 'switch', '--detach', self.base)
        with self.assertRaises(ValueError):
            local.verify(self.repo, self.card)

    def test_task_cli_only_closes_after_delivery_and_comment(self):
        self.task_delivery(isolated=False)

    def test_finish_rechecks_isolated_run_after_reading_comment(self):
        self.task_delivery(isolated=True)

    def task_delivery(self, *, isolated):
        cli = self.root / 'multica'
        state = self.root / 'card'
        row = dict(self.card, status='in_review', assignee_type='agent', description='demo', blocked_count=0)
        del row['delivery_resource']
        state.write_text(json.dumps(row))
        cli.write_text('''#!/usr/bin/env python3
from pathlib import Path
import json, sys
state = Path(__file__).parent / 'card'
card = json.loads(state.read_text())
action = sys.argv[2]
work = state.parent / 'project/run'
if not work.exists():
    work = state.parent / 'project/repo'
if sys.argv[1:4] == ['project', 'resource', 'list']:
    resource = 'other' if (state.parent / 'replaced').exists() else 'isolated'
    location = str(work) + ('/' if work.name == 'repo' else '')
    result = [dict(id=resource, workspace_id='w', project_id='p', resource_type='local_directory',
                   resource_ref=dict(daemon_id='local', execution_mode='in_place', local_path=location))]
elif action == 'get':
    result = card
elif action == 'runs':
    result = [dict(id='run', agent_id='lead', issue_id='card', status='running', workspace_id='w', work_dir=str(work))]
    current = state.parent / 'work'
    if current.exists():
        result[0]['work_dir'] = current.read_text()
elif action == 'comment':
    post = state.parent / 'post'
    drift = state.parent / 'drift'
    if drift.exists():
        (state.parent / 'work').write_text(drift.read_text())
    result = [dict(issue_id='card', source_task_id='run', author_id='lead',
                   author_type='agent', revision=1, content=post.read_text())] if post.exists() else []
elif action == 'status':
    assert sys.argv[3:6] == ['card', 'done', '--no-start']
    result = dict(card, status='done', revision=card['revision'] + 1)
    state.write_text(json.dumps(result))
print(json.dumps(result))
''')
        cli.chmod(0o700)
        if isolated:
            work = self.repo.with_name('run')
            work.mkdir(mode=0o700)
            (self.root / 'work').write_text(str(work))
            identity = local.project_identity(self.repo)
            ids = [(p.stat().st_dev, p.stat().st_ino) for p in (work, self.repo, self.repo / '.git')]
            identity['launch'] = local.sha(json.dumps(['isolated', *ids[0], ids[1:]]).encode())
            self.install(identity)
            with self.assertRaisesRegex(ValueError, '入口版本'):
                local.project_identity(self.repo)
            self.install(identity, 'v2')
        turn = self.root / 'turn'
        turn.write_text(json.dumps(dict(active=True, env=dict(MULTICA_TASK_ID='run'))))
        turn.chmod(0o600)
        def run(*args):
            return subprocess.run([sys.executable, '-I', local.__file__, *args], cwd=self.repo,
                                  env=dict(PATH=os.environ['PATH'], MULTICA_CLI_PATH=str(cli),
                                           MULTICA_TASK_ENV_FILE=str(turn),
                                           MULTICA_AGENT_ID='lead', MULTICA_WORKSPACE_ID='w',
                                           FEIPI_PROJECT_REPO=str(self.repo)), capture_output=True, text=True)
        self.assertNotEqual(run('finish', 'card').returncode, 0)
        self.assertNotEqual(run('recover', 'card', self.base, self.head, *self.files).returncode, 0)
        self.assertNotEqual(run('apply', 'card', self.base, self.head).returncode, 0)
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.base)
        self.authorize(json.loads(state.read_text()))
        changed = self.root / 'replaced'
        changed.touch()
        self.assertNotEqual(run('apply', 'card', self.base, self.head).returncode, 0)
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.base)
        changed.unlink()
        result = run('apply', 'card', self.base, self.head)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(run('finish', 'card').returncode, 0)
        self.assertEqual(json.loads(state.read_text())['status'], 'in_review')
        received = json.loads(result.stdout)
        self.assertEqual(run('verify', 'card').returncode, 0)
        changed.touch()
        self.assertNotEqual(run('verify', 'card').returncode, 0)
        changed.unlink()
        delivered = self.root / 'confirmed'
        self.target.rename(delivered)
        shutil.copytree(delivered, self.target)
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.head)
        self.assertNotEqual(run('verify', 'card').returncode, 0)
        state.write_text(json.dumps(dict(json.loads(state.read_text()), revision=2)))
        (self.root / 'post').write_text(self.head + ' ' + received['receipt'])
        self.assertNotEqual(run('finish', 'card').returncode, 0)
        self.assertEqual(json.loads(state.read_text())['status'], 'in_review')
        self.target.rename(self.root / 'replacement')
        delivered.rename(self.target)
        changed.touch()
        self.assertNotEqual(run('finish', 'card').returncode, 0)
        self.assertEqual(json.loads(state.read_text())['status'], 'in_review')
        changed.unlink()
        if isolated:
            drift = self.root / 'drift'
            for old in ('', str(self.repo)):
                (self.root / 'work').write_text(str(work))
                drift.write_text(old)
                failed = run('finish', 'card')
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn('实际目录', failed.stderr)
                self.assertEqual(json.loads(state.read_text())['status'], 'in_review')
            drift.unlink()
            (self.root / 'work').write_text(str(work))
        result = run('finish', 'card')
        self.assertEqual(result.returncode, 0, result.stderr)
        after = json.loads(state.read_text())
        self.assertEqual(after['status'], 'done')
        self.assertEqual(local.verify(self.repo, dict(after, delivery_resource='isolated'))['head'], self.head)

    def test_reuse_binding_with_new_paths_and_renames(self):
        self.config.update(patterns=['modules/**/src/**'], exclude=['**/archive/**', '**/records/**'])
        self.config['check'] = [sys.executable, '-c', '''
import json, os
from pathlib import Path
names = json.loads(Path(os.environ["DELIVERY_FILES"]).read_text())
assert "src/run.py" in names
assert not Path("src/records").exists()
assert all(Path(n).exists() for n in names if n not in ("src/old", "src/run.py"))
''']
        self.bind()
        self.files = None
        first = self.send()
        self.assertEqual(first['files'], sorted(['src/old', 'src/run.py', 'src/模块.py']))
        self.base = self.head
        self.card.update(id='another')
        folder = self.repo / 'modules/another/src'
        folder.mkdir(parents=True)
        (self.repo / 'src/run.py').rename(folder / 'new name.py')
        (folder / 'more.py').write_text('pass')
        self.head = self.commit(self.repo)
        again = self.send()
        self.assertEqual(again['binding'], first['binding'])
        self.assertEqual(again['files'], ['modules/another/src/more.py', 'modules/another/src/new name.py',
                                          'src/run.py'])
        self.assertFalse((self.target / 'src/run.py').exists())
        self.assertTrue((self.target / 'modules/another/src/new name.py').exists())

    def test_protection_precedes_broad_rules_and_test_inputs(self):
        self.config.update(patterns=['**/*.py'], inputs=['src'], exclude=['**/records/**', '**/archive/**'])
        self.bind()
        self.assertFalse(local.allowed(self.config, 'src/records/copy.py', inputs=True))
        self.assertFalse(local.allowed(self.config, 'Archive/copy.py'))
        self.assertTrue(local.allowed(self.config, 'code.py'))
        self.assertFalse(local.allowed(self.config, 'other/code.txt'))
        self.assertFalse(local.allowed(dict(patterns=['*.py']), 'other/code.py'))
        self.files = None
        path = self.repo / 'src/Records'
        path.mkdir()
        (path / 'copy.py').write_text('never transfer')
        self.head = self.commit(self.repo)
        self.blocked('保护规则')
        self.assertFalse((self.target / 'src/Records').exists())

    def test_uncommitted_new_module_under_pattern(self):
        self.config.update(patterns=['**/lib/**'])
        self.bind()
        path = self.repo / 'next/lib'
        path.mkdir(parents=True)
        (path / 'missed').write_text('pass')
        self.files = None
        self.blocked('未提交')

    def sync_fixture(self, isolated=False):
        (self.repo / 'src/run.py').write_text('import 模块\n')
        self.head = self.commit(self.repo)
        if isolated:
            work = self.repo.with_name('run')
            work.mkdir(mode=0o700)
            ids = [(p.stat().st_dev, p.stat().st_ino) for p in (work, self.repo, self.repo / '.git')]
            identity = local.project_identity(self.repo)
            identity['launch'] = local.sha(json.dumps(['resource', *ids[0], ids[1:]]).encode())
            self.install(identity, 'v2')
        cli = self.root / 'multica'
        cli.write_text('''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
assert sys.argv[1] == 'project'
item = dict(id='p', workspace_id='w')
if sys.argv[2] == 'resource':
    resource = os.getenv('RESOURCE', 'resource')
    if Path('../changed').exists():
        resource = 'changed'
    item = [dict(item, id=resource, project_id='p', resource_type='local_directory',
                 resource_ref=dict(local_path=os.environ['WRONG'],
                                   daemon_id=os.environ.get('DEVICE', 'local'),
                                   execution_mode=os.environ.get('MODE', 'in_place')))] * int(os.getenv('COUNT', '1'))
print(json.dumps(item))
''')
        cli.chmod(0o700)
        def invoke(action, *args, **env):
            env.setdefault('WRONG', str(self.repo.with_name('run') if isolated else self.repo))
            env.setdefault('PATH', os.environ['PATH'])
            return subprocess.run([sys.executable, '-I', local.__file__, action, self.base, self.head, *args],
                                  cwd=self.repo, env=dict(MULTICA_CLI_PATH=str(cli), **env),
                                  capture_output=True, text=True)
        return invoke

    def test_project_sync_pins_range_and_has_no_issue_operations(self):
        invoke = self.sync_fixture()
        plan = json.loads(invoke('plan').stdout)
        self.assertEqual(plan['paths'], sorted(self.files))
        self.assertNotEqual(invoke('sync', MULTICA_TASK_ID='run').returncode, 0)
        self.assertNotEqual(invoke('sync', WRONG=str(self.root)).returncode, 0)
        self.assertNotEqual(invoke('sync', DEVICE='other').returncode, 0)
        self.assertNotEqual(invoke('sync', MODE='worktree').returncode, 0)
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.base)
        result = invoke('sync')
        self.assertEqual(result.returncode, 0, result.stderr)
        proof = json.loads(result.stdout)
        self.assertEqual(proof['stage'], 'sync')
        self.assertEqual(json.loads(invoke('sync').stdout), proof)
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.head)
        self.assertFalse(local.receipt(self.repo, self.card).exists())
        self.assertNotEqual(invoke('sync', RESOURCE='new').returncode, 0)

    def test_isolated_history_roundtrip(self):
        invoke = self.sync_fixture(True)
        plan = invoke('plan', '--sync')
        self.assertEqual(plan.returncode, 0, plan.stderr)
        request = json.loads(plan.stdout)
        self.assertEqual(request['paths'], sorted(self.files))
        self.assertNotEqual(invoke('sync').returncode, 0)
        args = ('sync', '--plan', request['plan'])
        for change in (dict(WRONG=str(self.repo)), dict(DEVICE='other'), dict(RESOURCE='other'),
                       dict(COUNT='2'), dict(MODE='worktree'), dict(MULTICA_TASK_ID='run')):
            with self.subTest(change=change):
                self.assertNotEqual(invoke(*args, **change).returncode, 0)
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.base)
        result = invoke(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        proof = json.loads(result.stdout)
        self.assertEqual((proof['base'], proof['head'], proof['files']), (self.base, self.head, sorted(self.files)))
        self.assertEqual(git(self.target, 'rev-list', '--count', self.base + '..HEAD'), '2')
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.head)
        self.assertFalse((self.target / 'src/old').exists())
        self.assertEqual((self.target / 'src/模块.py').read_bytes(), (self.repo / 'src/模块.py').read_bytes())
        self.assertEqual(json.loads(invoke(*args).stdout), proof)
        self.assertFalse(local.receipt(self.repo, self.card).exists())
        self.assertFalse(self.repo.with_name('.project-run.json').exists())

    def test_sync_refuses_replaced_objects_policy_branch_and_range(self):
        invoke = self.sync_fixture(True)
        plan = json.loads(invoke('plan', '--sync').stdout)['plan']

        def refused():
            self.assertNotEqual(invoke('sync', '--plan', plan).returncode, 0)
            self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.base)
            self.assertFalse(list(self.repo.parent.glob('delivery-*')))

        for folder in (self.repo.with_name('run'), self.repo, self.repo / '.git', self.target, self.target / '.git'):
            with self.subTest(folder=folder.name):
                backup = self.root / 'original'
                folder.rename(backup)
                shutil.copytree(backup, folder)
                refused()
                shutil.rmtree(folder)
                backup.rename(folder)
        work = self.repo.with_name('run')
        work.chmod(0o755)
        refused()
        work.chmod(0o700)
        self.config['paths'].append('other')
        self.bind()
        refused()
        self.config['paths'].pop()
        self.bind()
        for checkout in (self.repo, self.target):
            git(checkout, 'switch', '-c', 'other')
            refused()
            git(checkout, 'switch', 'main')
        git(self.repo, 'remote', 'set-url', '--push', 'origin', str(self.target))
        refused()
        git(self.repo, 'config', '--unset', 'remote.origin.pushurl')
        git(self.target, 'config', 'url.file:///other/.insteadOf', str(self.repo))
        refused()
        git(self.target, 'config', '--unset', 'url.file:///other/.insteadOf')
        (self.repo / 'src/new.py').write_text('pass')
        self.head = self.commit(self.repo)
        refused()
        self.assertNotEqual(json.loads(invoke('plan', '--sync').stdout)['plan'], plan)

    def rolled_back(self, isolated):
        invoke = self.sync_fixture(isolated)
        first = json.loads(invoke('plan', '--sync').stdout)['plan']
        proof = json.loads(invoke('sync', '--plan', first).stdout)
        saved = self.repo.with_name('delivery-' + proof['issue'] + '.json')
        original = saved.read_bytes()
        delivered = self.head
        (self.repo / 'src/run.py').write_text('import 模块\n# 追加\n')
        self.head = self.commit(self.repo)
        git(self.target, 'switch', '--detach', self.base)
        git(self.target, 'branch', '-f', 'main', self.base)
        git(self.target, 'switch', 'main')
        return invoke, first, saved, original, delivered

    def test_rollback_cannot_be_replayed_by_extending_range(self):
        invoke, first, saved, original, delivered = self.rolled_back(True)
        for result in (invoke('plan', '--sync'), invoke('sync', '--plan', first)):
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('回退', result.stderr)
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.base)
        self.assertNotIn(self.head, git(self.target, 'cat-file', '--batch-all-objects', '--batch-check=%(objectname)'))
        self.assertEqual(list(self.repo.parent.glob('delivery-*')), [saved])
        # 在合成目标恢复原已交付版本，另取紧接它的新区间。
        git(self.target, 'merge', '--ff-only', delivered)
        self.base = delivered
        next_plan = json.loads(invoke('plan', '--sync').stdout)['plan']
        result = invoke('sync', '--plan', next_plan)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.head)
        self.assertEqual(saved.read_bytes(), original)

    def moved_target(self, isolated):
        invoke, first, saved, original, delivered = self.rolled_back(isolated)
        old = self.target
        moved = self.root / 'moved'
        old.rename(moved)
        # 保留原路径但替换两级目录，对照只改名和真正独立的目标。
        shutil.copytree(moved, old)
        independent = self.root / 'independent'
        shutil.copytree(moved, independent)
        recorded = json.loads(original)['target_object']
        self.assertEqual(local.local_identity(moved), recorded)
        for path in (old, independent):
            identity = local.local_identity(path)
            self.assertTrue(all(recorded[key] != identity[key] for key in ('root', 'git')))
        for target in (old, moved):
            self.config['target'] = str(target)
            self.bind()
            for result in (invoke('plan', '--sync'), invoke('sync', '--plan', first)):
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('回退', result.stderr)
            self.assertEqual(git(target, 'rev-parse', 'HEAD'), self.base)
            self.assertNotIn(self.head, git(target, 'cat-file', '--batch-all-objects', '--batch-check=%(objectname)'))
            self.assertEqual(list(self.repo.parent.glob('delivery-*')), [saved])
        # 独立目标重新核准完整区间。原目标恢复到已交付点后只能追加一笔。
        for target, count in ((independent, '3'), (moved, '1')):
            self.config['target'] = str(target)
            self.bind()
            if target == moved:
                git(moved, 'merge', '--ff-only', delivered)
                self.base = delivered
            self.assertNotEqual(invoke('sync', '--plan', first).returncode, 0)
            plan = json.loads(invoke('plan', '--sync').stdout)['plan']
            result = invoke('sync', '--plan', plan)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['target_object'], local.local_identity(target))
            self.assertEqual(git(target, 'rev-list', '--count', self.base + '..HEAD'), count)
            self.assertEqual(git(target, 'rev-parse', 'HEAD'), self.head)
            self.assertEqual((target / 'src/run.py').read_bytes(), (self.repo / 'src/run.py').read_bytes())
            self.assertEqual(saved.read_bytes(), original)

    def test_direct_target_move(self):
        self.moved_target(False)

    def test_isolated_target_move(self):
        self.moved_target(True)

    def test_partial_or_legacy_target_evidence_cannot_exclude_history(self):
        location = local.sha(b'new')
        identity = local.local_identity(self.target)
        previous = dict(root=local.sha(b'old-root'), git=local.sha(b'old-git'))
        prior = dict(target=local.sha(b'old'), target_object=previous)
        self.assertTrue(local.distinct_target(prior, location, identity))
        for key in ('root', 'git'):
            for value in (identity[key], None, 'invalid'):
                row = dict(prior, target_object={**previous, key: value})
                self.assertFalse(local.distinct_target(row, location, identity))
        self.assertFalse(local.distinct_target(dict(target_object=previous), location, identity))
        invoke, _, saved, original, _ = self.rolled_back(True)
        legacy = json.loads(original)
        del legacy['target_object']
        saved.write_text(json.dumps(legacy))
        moved = self.root / 'moved'
        self.target.rename(moved)
        self.config['target'] = str(moved)
        self.bind()
        result = invoke('plan', '--sync')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('回退', result.stderr)
        self.assertEqual(json.loads(saved.read_text()), legacy)

    def test_sync_refuses_old_proof_and_target_advance(self):
        invoke = self.sync_fixture(True)
        plan = json.loads(invoke('plan', '--sync').stdout)['plan']
        key = local.sha((self.base + '..' + self.head).encode())
        saved = self.repo.with_name('delivery-range-' + key + '.json')
        old = dict(issue='range-' + key, binding=local.sha(json.dumps(self.config, sort_keys=True).encode()),
                   stage='sync', head=self.head, revision=None)
        saved.write_text(json.dumps(old))
        saved.chmod(0o600)
        self.assertNotEqual(invoke('sync', '--plan', plan).returncode, 0)
        self.assertEqual(json.loads(saved.read_text()), old)
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.base)
        saved.rename(self.root / 'archived')
        git(self.target, '-c', 'user.name=test', '-c', 'user.email=test@example.invalid',
            'commit', '-m', 'other', '--allow-empty')
        tip = git(self.target, 'rev-parse', 'HEAD')
        self.assertNotEqual(invoke('sync', '--plan', plan).returncode, 0)
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), tip)
        self.assertEqual((self.target / 'notes').read_text(), 'local')

    def interrupted_sync(self, when):
        invoke = self.sync_fixture(True)
        plan = json.loads(invoke('plan', '--sync').stdout)['plan']
        trace = self.root / 'transfers'
        wrapper = self.root / 'git'
        wrapper.write_text(f"""#!/bin/sh
if [ "$3" = fetch ] || [ "$3" = merge ]; then
    echo "$3" >> "{trace}"
    "{shutil.which('git')}" "$@" || exit 1
    if [ "$3" = {when} ]; then touch "{self.repo.parent / 'changed'}"; fi
    exit 0
fi
exec "{shutil.which('git')}" "$@"
""")
        wrapper.chmod(0o700)

        def attempt():
            return invoke('sync', '--plan', plan, PATH=str(self.root) + os.pathsep + os.environ['PATH'])

        self.assertNotEqual(attempt().returncode, 0)
        pending, = self.repo.parent.glob('delivery-range-*.pending')
        prior = pending.read_bytes()
        self.repo.with_name('changed').unlink()
        if when == 'fetch':
            self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.base)
            self.assertNotEqual(attempt().returncode, 0)
            self.assertEqual(pending.read_bytes(), prior)
            self.assertEqual(trace.read_text().splitlines(), ['fetch'])
        else:
            self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.head)
            for _ in range(2):
                self.assertEqual(json.loads(attempt().stdout), json.loads(prior))
            self.assertFalse(pending.exists())
            self.assertEqual(pending.with_suffix('.json').read_bytes(), prior)
            self.assertEqual(trace.read_text().splitlines(), ['fetch', 'merge'])

    def test_sync_drift_before_merge_stays_pending(self):
        self.interrupted_sync('fetch')

    def test_sync_drift_after_merge_only_reconciles(self):
        self.interrupted_sync('merge')

    def test_done_recovery_stays_direct_only(self):
        invoke = self.sync_fixture(True)
        cli = self.root / 'multica'
        cli.write_text(cli.read_text().replace("assert sys.argv[1] == 'project'", """
if sys.argv[1] == 'issue':
    Path('../queried').touch()
    assert sys.argv[2] in ('get', 'runs')
    row = dict(id='card', workspace_id='w', project_id='p', revision=1, status='done')
    print(json.dumps(row if sys.argv[2] == 'get' else []))
    sys.exit()
"""))
        def recover():
            return subprocess.run([sys.executable, '-I', local.__file__, 'recover', 'card', self.base, self.head],
                                  cwd=self.repo, env=dict(PATH=os.environ['PATH'], MULTICA_CLI_PATH=str(cli),
                                                         WRONG=str(self.repo)), capture_output=True, text=True)
        self.assertNotEqual(recover().returncode, 0)
        self.assertFalse(self.repo.with_name('queried').exists())
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.base)
        self.assertNotEqual(invoke('plan', '--sync', MULTICA_AGENT_ID='a').returncode, 0)
        identity = local.project_identity(self.repo)
        del identity['launch']
        self.install(identity)
        self.assertNotEqual(invoke('plan', '--sync').returncode, 0)
        proof = json.loads(recover().stdout)
        self.assertEqual(proof['stage'], 'done')
        self.assertEqual(json.loads(recover().stdout), proof)
        self.assertEqual(git(self.target, 'rev-parse', 'HEAD'), self.head)
