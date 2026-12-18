"""实际受管入口、临时裸仓与本地交付。只允许本机文件传输。"""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

from test_project_handoff import WRITE
from test_project_run import ProjectFixture
from lib.maintenance_checks import SKILL, local_gate
from lib.project_run import directory_id, push_identity


PUSH = ['git', 'push', 'origin', 'HEAD:refs/heads/main']


def change(name, body):
    return WRITE + f"""
Path({name!r}).write_text({body!r})
git('add', '--', {name!r})
git('commit', '--only', '-qm', 'B', '--', {name!r})
"""


class History(ProjectFixture):
    def setUp(self):
        super().setUp()
        self.baseline()
        self.repo = self.root / 'alpha/repo'
        self.remote = self.home / 'origin.git'
        self.target = self.home / 'daily'
        self.record = self.repo.with_name('.project-run.json')
        self.git('init', '--bare', '-q', '-b', 'main', str(self.remote))
        self.git('remote', 'set-url', '--push', 'origin', str(self.remote))
        self.git('clone', '--no-local', '-q', str(self.repo), str(self.target))
        self.git('-C', str(self.target), 'remote', 'set-url', 'origin', 'example:owner/alpha')
        self.base = self.head()
        self.seed(self.base)
        self.config = self.repo.with_name('local-delivery.json')
        self.config.write_text(json.dumps(dict(project='alpha', workspace='ws', source=str(self.repo),
            target=str(self.target), branch='main', paths=['a', 'b'], check=[sys.executable, '-c', 'pass'])))
        self.config.chmod(0o600)
        self.cli.write_text(self.cli.read_text().replace('print(json.dumps(row))', """
if cmd == ['issue', 'get']:
    row.update(status='in_review', revision=2, blocked_count=0)
print(json.dumps(row))
"""))
        self.count = self.home / 'transfers'
        hook = self.remote / 'hooks/post-receive'
        hook.write_text('#!/bin/sh\ncat >> "' + str(self.count) + '"\n')
        hook.chmod(0o700)

    def head(self, folder=None):
        return self.git('-C', str(folder or self.repo), 'rev-parse', 'main').decode().strip()

    def seed(self, head):
        subprocess.run(['git', 'push', '-q', 'origin', head + ':refs/heads/main'], cwd=self.repo,
                       env=dict(HOME=str(self.home), PATH=os.environ['PATH'], GIT_ALLOW_PROTOCOL='file'), check=True)

    def step(self, card, command, ok=True, **env):
        return self.finish(self.launch(card, command, GIT_ALLOW_PROTOCOL='file', **env), ok)

    def deliver(self, card, base, ok=True, **env):
        tool = SKILL / 'scripts/local_delivery.py'
        return self.step(card, [sys.executable, '-I', str(tool), 'apply', card, base, self.head()], ok, **env)

    def unchanged(self, head):
        for target in (self.remote, self.target):
            self.assertEqual(self.head(target), self.base)
            self.assertFalse(self.git('-C', str(target), 'rev-list', self.base + '..main'))
            objects = self.git('-C', str(target), 'cat-file', '--batch-all-objects',
                               '--batch-check=%(objectname)').splitlines()
            self.assertNotIn(head.encode(), objects)
        self.assertFalse(self.count.exists())

    def test_direct_resource_id_and_trailing_separator(self):
        self.cli.write_text(self.cli.read_text().replace('print(json.dumps(row))', """
if cmd == ['project', 'resource']:
    row[0]['resource_ref']['local_path'] += '/'
    row[0]['id'] = os.getenv('RID', 'resource')
if cmd == ['issue', 'runs']:
    row[0]['work_dir'] += '/'
print(json.dumps(row))
"""))
        self.step('A', change('a', '甲'))
        self.deliver('A', self.base, False, RID='replaced')
        self.unchanged(self.head())
        self.deliver('A', self.base)
        self.assertEqual(self.head(self.target), self.head())
        verify = [sys.executable, '-I', str(SKILL / 'scripts/local_delivery.py'), 'verify', 'A']
        self.step('A', verify, False, RID='replaced')
        self.step('A', verify)
        proof = json.loads(self.repo.with_name('delivery-A.json').read_text())
        card = dict(id='A', project_id='alpha', workspace_id='ws', assignee_id='a', assignee_type='agent',
                    status='in_review', revision=3, description_revision=0, blocked_count=0)
        record = dict(scope='implement', delivery='local', artifact=proof['head'])
        resource = self.client.resources['alpha'][0]
        resource['id'] = 'resource'
        resource['resource_ref']['local_path'] += '/'

        def client(*args):
            if args == ('issue', 'runs', 'A', '--active'):
                return [dict(id='A', status='running', agent_id='a', issue_id='A', workspace_id='ws',
                             work_dir=str(self.repo) + '/')]
            if args == ('issue', 'comment', 'list', 'A'):
                return [dict(issue_id='A', source_task_id='A', author_id='a', author_type='agent',
                             revision=1, content=proof['head'] + ' ' + proof['receipt'])]
            return self.client(*args)

        local_gate(client, card, 'A', record)
        resource['id'] = 'replaced'
        with self.assertRaisesRegex(ValueError, '回执'):
            local_gate(client, card, 'A', record)

    def test_cross_card_and_nested_transport(self):
        self.step('A', change('a', '甲'))
        a = self.head()
        self.assertEqual(self.git('status', '--porcelain'), b'')
        self.step('B', change('b', '乙'))
        b = self.head()
        self.git('update-ref', 'refs/remotes/origin/main', a)
        for command in (PUSH, ['git', 'push', '--no-verify', 'origin', 'HEAD:refs/heads/main'],
                        WRITE + "git('push', 'origin', 'HEAD:refs/heads/main')"):
            self.step('B', command, False)
        self.deliver('B', self.base, False)
        self.deliver('B', a, False)
        self.unchanged(a)
        self.assertEqual(self.head(), b)
        self.assertEqual(self.git('status', '--porcelain'), b'')
        self.step('B', ['git', 'status', '--short'])
        # 由独立授权的原卡把 A 实际交给同一远端，B 才能交自己的后缀。
        self.seed(a)
        self.step('B', PUSH)
        self.assertEqual(self.head(self.remote), b)
        self.assertEqual(len(self.count.read_text().splitlines()), 2)
        self.deliver('B', self.base, False)
        self.assertEqual(self.head(self.target), self.base)

    def test_same_path_and_reverted_history(self):
        self.step('A', change('a', '仅本地'))
        a = self.head()
        self.step('B', change('a', '新内容'))
        self.step('B', PUSH, False)
        self.deliver('B', self.base, False)
        self.step('B', WRITE + """
git('rm', '-q', 'a')
git('commit', '-qm', '撤销')
""" + change('b', '乙'))
        self.assertEqual(self.git('diff', '--name-only', self.base, 'HEAD'), b'b\n')
        self.step('B', PUSH, False)
        self.unchanged(a)

    def test_same_issue_reentry_and_successor(self):
        self.step('A', change('a', '甲'))
        self.step('A', change('a', '甲二'))
        a = self.head()
        self.step('B', 'pass')
        self.step('B', PUSH, False)
        self.step('A', PUSH, False, REVISION='1')
        self.deliver('A', self.base, False, REVISION='1')
        self.unchanged(a)
        for run in ('next', 'retry'):
            self.step('A', PUSH, RUN=run, MULTICA_TASK_ID=run)
            self.deliver('A', self.base, RUN=run, MULTICA_TASK_ID=run)
            self.assertEqual(self.head(self.remote), a)
            self.assertEqual(self.head(self.target), a)
        self.assertEqual(len(self.count.read_text().splitlines()), 1)
        self.step('B', change('b', '乙'))
        self.step('B', PUSH)
        self.deliver('B', a)
        for target in (self.remote, self.target):
            self.assertEqual(self.head(target), self.head())
            self.assertEqual(self.git('-C', str(target), 'rev-list', '--count', a + '..main'), b'1\n')

    def test_unknown_history_after_upgrade(self):
        self.step('A', change('a', '旧版'))
        a = self.head()
        old = json.loads(self.record.read_text())
        for field in ('history', 'sending', 'checksum'):
            old.pop(field)
        old['version'] = 1
        from lib.project_run import digest
        self.record.write_text(json.dumps(dict(old, checksum=digest(old))))
        self.step('A', PUSH, False)
        self.record.unlink()
        self.step('A', 'pass')
        self.step('A', PUSH, False)
        self.deliver('A', self.base, False)
        self.step('B', change('b', '新卡'))
        self.step('B', PUSH, False)
        self.unchanged(a)

    def test_unobserved_commit_cannot_be_claimed(self):
        self.git('switch', '-qc', 'other')
        (self.repo / 'a').write_text('外部')
        self.git('add', '--', 'a')
        self.git('commit', '-qm', 'B')
        a = self.git('rev-parse', 'other').decode().strip()
        self.git('switch', '-q', 'main')
        self.step('B', WRITE + "git('merge', '-q', '--ff-only', 'other')\n" + change('b', '乙'))
        self.step('B', PUSH, False)
        self.deliver('B', self.base, False)
        self.unchanged(a)

    def test_drift_and_offline(self):
        self.step('A', change('a', '甲'))
        a = self.head()
        self.step('A', ['git', 'push', 'origin', 'HEAD:refs/heads/other'], False)
        self.assertEqual(self.git('-C', str(self.remote), 'branch', '--format=%(refname)'), b'refs/heads/main\n')
        other = self.home / 'other.git'
        shutil.copytree(self.remote, other)
        self.git('remote', 'set-url', '--push', 'origin', str(other))
        self.step('A', PUSH, False)
        self.assertEqual(self.head(other), self.base)
        self.git('remote', 'set-url', '--push', 'origin', str(self.remote))
        self.git('remote', 'set-url', '--add', '--push', 'origin', str(other))
        self.step('A', PUSH, False)
        self.git('remote', 'set-url', '--delete', '--push', 'origin', 'other[.]git$')
        self.remote.rename(self.home / 'away')
        self.step('A', PUSH, False)
        (self.home / 'away').rename(self.remote)
        config = self.config.read_text()
        self.config.write_text(config + '\n')
        self.deliver('A', self.base, False)
        self.config.write_text(config)
        self.unchanged(a)
        self.step('A', PUSH)
        self.assertEqual(self.head(self.remote), a)

    def test_receipt_lost_after_push(self):
        self.step('A', change('a', '甲'))
        wrapper = self.home / 'git'
        wrapper.write_text(f"""#!/bin/sh
if [ "$1" = ls-remote ] && [ -e "{self.count}" ]; then exit 1; fi
exec "{shutil.which('git')}" "$@"
""")
        wrapper.chmod(0o700)
        self.step('A', PUSH, False, PATH=str(self.home) + os.pathsep + os.environ['PATH'])
        self.assertTrue(json.loads(self.record.read_text())['sending'])
        self.assertEqual(self.head(self.remote), self.head())
        self.step('B', PUSH, False)
        self.step('A', PUSH, RUN='new', MULTICA_TASK_ID='new')
        self.step('A', PUSH)
        self.assertEqual(len(self.count.read_text().splitlines()), 1)
        self.assertFalse(json.loads(self.record.read_text())['sending'])

    def test_destination_changes_after_preflight(self):
        other = self.home / 'other.git'
        shutil.copytree(self.remote, other)
        self.step('A', change('a', '甲'))
        wrapper = self.home / 'git'
        wrapper.write_text(f"""#!/bin/sh
if [ "$1" = push ]; then
    "{shutil.which('git')}" remote set-url --push origin "{other}"
fi
exec "{shutil.which('git')}" "$@"
""")
        wrapper.chmod(0o700)
        message = self.step('A', PUSH, False, PATH=str(self.home) + os.pathsep + os.environ['PATH'])
        self.assertIn('推送目的地', message)
        self.assertEqual(self.head(other), self.base)
        self.unchanged(self.head())
        self.step('A', ['git', 'rev-parse', 'HEAD'])
        self.step('A', ['git', 'status', '--short'])

    def swap_contents(self, target, snapshot):
        # 只在合成仓交换快照内容，保留仓库及 .git 目录本身，单独验证防重。
        temp = self.home / 'swap'
        temp.mkdir()
        for src, dst in ((target, temp), (snapshot, target), (temp, snapshot)):
            for item in list(src.iterdir()):
                if item.name == '.git':
                    (dst / '.git').mkdir(exist_ok=True)
                    for child in list(item.iterdir()):
                        child.rename(dst / '.git' / child.name)
                else:
                    item.rename(dst / item.name)
        if (temp / '.git').exists():
            (temp / '.git').rmdir()
        temp.rmdir()

    def test_original_hooks_and_no_resend_after_target_rollback(self):
        snapshot = self.home / 'snapshot'
        shutil.copytree(self.remote, snapshot)
        hooks = self.home / 'custom hooks'
        hooks.mkdir()
        self.git('config', 'core.hooksPath', str(hooks))
        for name, command in [('post-commit', 'git rev-parse HEAD'), ('pre-push', 'cat')]:
            hook = hooks / name
            hook.write_text(f'#!/bin/sh\n{command} >> "{self.home / name}"\n')
            hook.chmod(0o700)
        self.step('A', change('a', '甲'))
        self.step('A', PUSH)
        self.assertEqual((self.home / 'post-commit').read_text().strip(), self.head())
        self.assertEqual((self.home / 'pre-push').read_text().split()[1:],
                         [self.head(), 'refs/heads/main', self.base])
        # 模拟服务器切回旧快照。禁止重试补推。
        self.swap_contents(self.remote, snapshot)
        self.step('A', PUSH, False)
        self.assertEqual(self.head(self.remote), self.base)

    def test_local_receipt_prevents_replay_after_target_rollback(self):
        snapshot = self.home / 'snapshot'
        shutil.copytree(self.target, snapshot)
        self.step('A', change('a', '甲'))
        self.deliver('A', self.base)
        receipt = self.repo.with_name('delivery-A.json')
        original = receipt.read_bytes()
        self.swap_contents(self.target, snapshot)
        self.deliver('A', self.base, False, RUN='next', MULTICA_TASK_ID='next')
        self.assertEqual(receipt.read_bytes(), original)
        self.unchanged(self.head())
        self.step('A', change('b', '乙'))
        self.deliver('A', self.base, False)
        self.assertEqual(receipt.read_bytes(), original)
        self.unchanged(self.head())

    def test_local_interruption_before_receipt(self):
        # 在真实快进后让 Git 报错，模拟目标已推进但交付脚本未能落最终回执。
        snapshot = self.home / 'snapshot'
        shutil.copytree(self.target, snapshot)
        self.step('A', change('a', '甲'))
        wrapper = self.home / 'git'
        trace = self.home / 'sends'
        wrapper.write_text(f"""#!/bin/sh
if [ "$3" = fetch ] || [ "$3" = merge ]; then
    echo "$3" >> "{trace}"
    "{shutil.which('git')}" "$@" || exit 1
    if [ "$3" = merge ]; then exit 1; fi
    exit 0
fi
exec "{shutil.which('git')}" "$@"
""")
        wrapper.chmod(0o700)
        env = dict(PATH=str(self.home) + os.pathsep + os.environ['PATH'])
        self.deliver('A', self.base, False, **env)
        self.assertEqual(self.head(self.target), self.head())
        saved = self.repo.with_name('delivery-A.json')
        self.assertFalse(saved.exists())
        self.swap_contents(self.target, snapshot)
        self.deliver('A', self.base, False, RUN='retry', MULTICA_TASK_ID='retry', **env)
        self.assertEqual(trace.read_text().splitlines(), ['fetch', 'merge'])
        self.unchanged(self.head())
        # 再丢失待核文件仍须由入口拦住，不能只依赖一张回执。
        pending = self.repo.with_name('delivery-A.pending')
        lost = self.home / 'lost-pending'
        pending.rename(lost)
        self.deliver('A', self.base, False, RUN='lost', MULTICA_TASK_ID='lost', **env)
        self.assertEqual(trace.read_text().splitlines(), ['fetch', 'merge'])
        self.unchanged(self.head())
        lost.rename(pending)
        self.swap_contents(self.target, snapshot)
        self.deliver('A', self.base, RUN='recover', MULTICA_TASK_ID='recover', **env)
        self.assertEqual(json.loads(saved.read_text())['head'], self.head())
        self.assertEqual(trace.read_text().splitlines(), ['fetch', 'merge'])

    def test_lost_local_receipt_keeps_independent_floor(self):
        snapshot = self.home / 'snapshot'
        shutil.copytree(self.target, snapshot)
        self.step('A', change('a', '甲'))
        self.deliver('A', self.base)
        self.repo.with_name('delivery-A.json').rename(self.home / 'lost')
        self.swap_contents(self.target, snapshot)
        self.deliver('A', self.base, False, RUN='retry', MULTICA_TASK_ID='retry')
        self.unchanged(self.head())
        # 本地进度不能冒充远端进度，反之同理。
        self.step('A', PUSH)
        self.assertEqual(self.head(self.remote), self.head())
        self.step('A', change('b', '乙'))
        self.deliver('A', self.base, False)
        self.assertEqual(self.head(self.target), self.base)

    def test_push_cannot_double_as_local_delivery(self):
        self.git('-C', str(self.target), 'config', 'receive.denyCurrentBranch', 'updateInstead')
        alias = self.home / 'another name'
        alias.symlink_to(self.target, target_is_directory=True)
        for index, url in enumerate((str(self.target), str(self.target / '.git'), alias.as_uri())):
            self.git('remote', 'set-url', '--push', 'origin', url)
            self.step('A', change('a', str(index)))
            self.assertIn('同一仓库', self.step('A', PUSH, False))
            self.deliver('A', self.base, False)
            self.assertEqual(self.head(self.target), self.base)

    def test_push_alias_and_local_target_replaced_before_delivery(self):
        alias = self.home / 'selected'
        alias.symlink_to(self.remote, target_is_directory=True)
        other = self.home / 'other.git'
        shutil.copytree(self.remote, other)
        self.git('remote', 'set-url', '--push', 'origin', str(alias))
        self.step('A', change('a', '甲'))
        alias.unlink()
        alias.symlink_to(other, target_is_directory=True)
        self.step('A', PUSH, False)
        self.assertEqual(self.head(other), self.base)
        alias.unlink()
        alias.symlink_to(self.remote, target_is_directory=True)
        saved = self.home / 'saved'
        self.target.rename(saved)
        shutil.copytree(saved, self.target)
        self.deliver('A', self.base, False)
        self.unchanged(self.head())

    def test_multiple_push_destinations_before_commit(self):
        self.git('remote', 'set-url', '--add', '--push', 'origin', str(self.target))
        self.step('A', change('a', '甲'))
        self.step('A', PUSH, False)
        self.deliver('A', self.base, False)
        self.unchanged(self.head())

    def test_entry_and_delivery_bind_the_same_endpoint(self):
        local_identity = runpy.run_path(str(SKILL / 'scripts/local_delivery.py'))['push_identity']
        bare = dict(git=directory_id(self.remote), root=directory_id(self.remote))
        checkout = dict(git=directory_id(self.target / '.git'), root=directory_id(self.target))
        for url, expected in (
                (str(self.remote), bare), (self.remote.as_uri(), bare),
                (self.target.as_uri(), checkout),
                (str(self.target / '.git'), checkout),
                ('example:owner/alpha', dict(network=True)),
                ('ssh://example/owner/alpha', dict(network=True)),
                ('backup', None), (str(self.target / 'missing'), None),
                ('file://example/owner/alpha', None)):
            with self.subTest(url=url):
                self.assertEqual(push_identity(os.fsencode(url)), expected)
                self.assertEqual(local_identity(os.fsencode(url)), expected)

    def test_no_git_suffix_guess_or_parent_lookup(self):
        parent = self.home / 'parent'
        self.git('init', '-q', '-b', 'main', str(parent))
        ordinary = parent / 'short'
        ordinary.mkdir()
        sibling = parent / 'short.git'
        shutil.copytree(self.remote, sibling)
        self.git('remote', 'set-url', '--push', 'origin', str(ordinary))
        self.step('A', change('a', '甲'))
        self.step('A', PUSH, False)
        self.assertEqual(self.head(sibling), self.base)

    def test_relative_path_shadowed_by_remote_name(self):
        (self.repo / '.git/info/exclude').write_text('/backup\n')
        (self.repo / 'backup').symlink_to(self.remote, target_is_directory=True)
        self.git('remote', 'set-url', '--push', 'origin', 'backup')
        self.git('remote', 'add', 'backup', str(self.repo))
        self.step('A', change('a', '甲'))
        self.step('A', PUSH, False)
        self.unchanged(self.head())

    def test_alias_changes_after_local_delivery(self):
        alias = self.home / 'selected'
        alias.symlink_to(self.remote, target_is_directory=True)
        self.git('remote', 'set-url', '--push', 'origin', str(alias))
        self.step('A', change('a', '甲'))
        self.deliver('A', self.base)
        verify = [sys.executable, '-I', str(SKILL / 'scripts/local_delivery.py'), 'verify', 'A']
        self.step('A', verify)
        alias.unlink()
        alias.symlink_to(self.target, target_is_directory=True)
        self.step('A', verify, False)

    def test_literal_uri_delimiters_do_not_alias_local_target(self):
        self.git('-C', str(self.target), 'config', 'receive.denyCurrentBranch', 'updateInstead')
        for suffix in ('#', '?'):
            Path(str(self.remote) + suffix).symlink_to(self.target, target_is_directory=True)
            self.git('remote', 'set-url', '--push', 'origin', self.remote.as_uri() + suffix)
            self.step('A', change('a', suffix))
            self.step('A', PUSH, False)
            self.deliver('A', self.base, False)
            self.unchanged(self.head())

    def test_preserved_git_directory_cannot_authorize_replaced_worktree(self):
        self.step('A', change('a', '甲'))
        saved = self.home / 'original'
        self.target.rename(saved)
        shutil.copytree(saved, self.target, ignore=shutil.ignore_patterns('.git'))
        (saved / '.git').rename(self.target / '.git')
        self.assertEqual(self.head(self.target), self.base)
        self.deliver('A', self.base, False)
        self.unchanged(self.head())

    def test_sibling_bare_and_working_repositories(self):
        self.remote = self.remote.rename(self.target.with_name(self.target.name + '.git'))
        self.git('remote', 'set-url', '--push', 'origin', str(self.remote))
        self.step('A', change('a', '甲'))
        self.step('A', PUSH)
        self.deliver('A', self.base)
        a = self.head()
        self.step('B', change('b', '乙'))
        self.step('B', PUSH)
        self.deliver('B', a)
        for target in (self.remote, self.target):
            self.assertEqual(self.head(target), self.head())
            self.assertEqual(self.git('-C', str(target), 'rev-list', '--count', a + '..main'), b'1\n')

    def test_git_directory_case_alias_keeps_worktree_identity(self):
        address = self.target / '.GIT'
        if not address.exists():
            address.symlink_to(self.target / '.git', target_is_directory=True)
        before = push_identity(str(address))
        self.assertEqual(before, push_identity(str(self.target)))
        saved = self.home / 'original'
        self.target.rename(saved)
        self.target.mkdir()
        (saved / '.git').rename(self.target / '.git')
        if not address.exists():
            address.symlink_to(self.target / '.git', target_is_directory=True)
        self.assertNotEqual(before, push_identity(str(address)))
