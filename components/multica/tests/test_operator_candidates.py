"""仅在一次性裸库中构造两张运维卡，使用 Git 自身的引用事务模拟两台设备竞争。"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import patch

COMPONENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(COMPONENT / 'maintenance'))
import candidates
from lib.bindings import OPERATOR, SKILL, declarations, identity, operator_limits
from lib.projects import general_problems


class Operator(unittest.TestCase):
    def test_no_dispatch_or_write_even_in_idle_window(self):
        agent = dict(description='[workbench agent key: multica-operator-p version: 2]',
                     workspace_id='w', id='a', max_concurrent_tasks=3, runtime_bound=True)
        row = dict(id='r', workspace_id='w', agent_id='a')
        for status, expected in [('queued', 'busy'), ('running', 'busy'), ('dispatched', 'busy'),
                                 ('waiting_local_directory', 'busy'), ('retrying', 'busy'),
                                 ('completed', 'idle'), ('future', 'unknown')]:
            result = candidates.window(agent, [dict(row, status=status)])
            self.assertEqual(result['window'], expected)
            self.assertFalse(result['dispatch'] or result['write'])
        page = [dict(row, id=str(i), status='running' if i < 3 else 'queued') for i in range(4)]
        result = candidates.window(agent, page)
        self.assertEqual((result['running'], result['queued'], result['candidate_checks']), (3, 1, 2))
        self.assertTrue(result['complete'])
        for value in (1, 2, 4, True, '3', 3.0, None):
            with self.assertRaises(ValueError):
                candidates.window(dict(agent, max_concurrent_tasks=value), page)
        page = [dict(row, id=str(i), status='completed') for i in range(200)]
        self.assertEqual(candidates.window(agent, page)['window'], 'unknown')
        with self.assertRaises(ValueError):
            candidates.window(agent, [dict(row, agent_id='other', status='completed')])

    def test_limits(self):
        with self.assertRaises(ValueError):
            operator_limits({})
        role = declarations()[0][OPERATOR]
        self.assertEqual(operator_limits(role), (3, 2))
        self.assertEqual(operator_limits(dict(max_concurrent_tasks=3)), (3, 1))
        for key, values in [('max_concurrent_tasks', [0, 1, 2, 4, None, True, '3', 3.0]),
                            ('candidate_checks', [0, 3, None, True, '2'])]:
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    operator_limits({**role, key: value})

    def test_both_checks_still_reject_two_tasks_and_foreign_device(self):
        role = declarations()[0][OPERATOR]
        project = dict(id='p', title='运维', workspace_id='w', visibility='private',
                       lead_type='agent', lead_id='a')
        resources = [dict(project_id='p', workspace_id='w', resource_type='github_repo',
                          resource_ref=dict(ref='main', url='https://github.com/iampkuhz/feipi-agent-kit'))]
        agent = dict(id='a', visibility='private', permission_mode='private', runtime_bound=True,
                     runtime_id='r', runtime_mode='local', custom_env_key_count=1, instructions='独立复核',
                     skills=[dict(id='s', name=SKILL, enabled=True)])
        runtime = dict(daemon_id='d', status='online', provider='codex', runtime_mode='local')
        client = SimpleNamespace(connections=[SimpleNamespace(daemon_id='d', runtime_ids=['r'])])
        checks = SimpleNamespace(inventory=({'d': {'r'}}, {'r': runtime}, {}), client=client)

        def problems():
            return general_problems(checks, agent, resources, OPERATOR + '-p', ('s', None), role)

        agent['max_concurrent_tasks'] = 3
        self.assertEqual(identity(project, agent, resources, role)['agent'], 'a')
        self.assertFalse(problems())
        with patch.dict(runtime, daemon_id='other'):
            self.assertIn('设备与本机 daemon 回执不符', problems()[0])
        agent['max_concurrent_tasks'] = 2
        with self.assertRaises(ValueError):
            identity(project, agent, resources, role)
        self.assertIn('并发上限', problems()[0])


class Candidates(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name)
        self.root = self.temp / 'source'
        self.root.mkdir()
        self.env = dict(PATH=os.environ['PATH'], HOME=tmp.name, GIT_CONFIG_NOSYSTEM='1',
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME='synthetic',
                        GIT_AUTHOR_EMAIL='fixture@example.invalid', GIT_COMMITTER_NAME='synthetic',
                        GIT_COMMITTER_EMAIL='fixture@example.invalid')
        self.git('init', '--bare', '--quiet', '--template=', '--initial-branch=main')
        self.base = self.commit('base')
        self.git('update-ref', 'refs/heads/main', self.base)
        self.items = []
        for name in ['a', 'b']:
            head = self.commit(name, self.base)
            self.git('update-ref', 'refs/heads/' + name, head)
            self.items.append(dict(issue='synthetic-' + name, run='run-' + name, head=head, branch=name))
        self.request = dict(base=self.base, candidates=self.items)

    def git(self, *args, data=None):
        return subprocess.check_output(['git', '-C', str(self.root), *args], input=data,
                                       stderr=subprocess.PIPE, text=True, env=self.env).strip()

    def commit(self, name, parent=None):
        blob = self.git('hash-object', '-w', '--stdin', data=name + '\n')
        previous = self.git('ls-tree', parent) + '\n' if parent else ''
        tree = self.git('mktree', data=previous + f'100644 blob {blob}\t{name}\n')
        return self.git('commit-tree', tree, '-m', name, *(['-p', parent] if parent else []))

    def observe(self, root, refs):
        for ref, sha in refs.items():
            if self.git('rev-parse', ref) != sha:
                raise ValueError('远端变化')

    def batch(self, observe=None):
        with patch.object(candidates, 'remote', observe or self.observe):
            return candidates.check_batch(self.root, self.request, self.temp)

    def test_overlap(self):
        before = self.git('show-ref')
        both = Barrier(2, timeout=10)
        original = candidates.git

        def synced(folder, *args, **kwargs):
            if args[0] == 'merge-tree':
                both.wait()
            return original(folder, *args, **kwargs)

        with patch.object(candidates, 'git', synced):
            plan = self.batch()
        a, b = plan['checked']
        self.assertLess(max(a['started'], b['started']), min(a['finished'], b['finished']))
        self.assertNotEqual(a['isolation'], b['isolation'])
        self.assertEqual(plan['overlap_paths'], 0)
        self.assertFalse(plan['dispatch'] or plan['write'] or a['delivered'] or b['delivered'])
        self.assertEqual(before, self.git('show-ref'))
        self.assertEqual(list(self.temp.iterdir()), [self.root])

    def test_duplicate_or_write_never_starts(self):
        for key in self.items[0]:
            with patch.dict(self.items[1], {key: self.items[0][key]}), self.assertRaises(ValueError):
                self.batch()
        for branch in ('main', '../bad', 'refs/*'):
            with patch.dict(self.items[0], branch=branch), self.assertRaises(ValueError):
                self.batch()
        for action in ('merge', 'push', 'publish', 'dispatch'):
            with patch.dict(self.request, action=action), self.assertRaises(ValueError):
                self.batch()

    def test_stale_head_and_base(self):
        for ref in ['refs/heads/main', 'refs/heads/a']:
            old = self.git('rev-parse', ref)
            tip = self.commit('new', old)

            def drift(root, refs):
                self.observe(root, refs)
                self.git('update-ref', ref, tip, old)

            with self.assertRaisesRegex(ValueError, '远端变化'):
                self.batch(drift)
            with self.assertRaisesRegex(ValueError, '远端变化'):
                self.batch()
            self.git('update-ref', ref, old, tip)

    def test_overlap_paths_and_conflict_cleanup(self):
        def modify(content, parent):
            blob = self.git('hash-object', '-w', '--stdin', data=content)
            tree = self.git('mktree', data=f'100644 blob {blob}\tbase\n')
            return self.git('commit-tree', tree, '-m', 'change', '-p', parent)

        for row in self.items:
            row['head'] = modify(row['branch'] + '\n', self.base)
            self.git('update-ref', 'refs/heads/' + row['branch'], row['head'])
        self.assertEqual(self.batch()['overlap_paths'], 1)
        updated = modify('conflict\n', self.base)
        self.git('update-ref', 'refs/heads/main', updated)
        self.request['base'] = updated
        with self.assertRaisesRegex(ValueError, 'merge-tree'):
            self.batch()
        self.assertEqual(list(self.temp.iterdir()), [self.root])

    def single_file(self, name, content, parent):
        blob = self.git('hash-object', '-w', '--stdin', data=content + '\n')
        tree = self.git('mktree', data=f'100644 blob {blob}\t{name}\n')
        return self.git('commit-tree', tree, '-m', name, '-p', parent)

    def test_main_rename_maps_old_branch_to_same_effective_path(self):
        renamed = self.single_file('new.txt', 'base', self.base)
        self.git('update-ref', 'refs/heads/main', renamed)
        self.request['base'] = renamed
        a, b = self.items
        a['head'] = self.single_file('base', 'a', self.base)
        b['head'] = self.single_file('new.txt', 'b', renamed)
        for row in self.items:
            self.git('update-ref', 'refs/heads/' + row['branch'], row['head'])
        result = self.batch()
        self.assertEqual(result['overlap_paths'], 1)
        for row in result['checked']:
            tree = self.git('merge-tree', '--write-tree', renamed, row['head'])
            self.assertEqual(tree, row['tree'])
            self.assertEqual(self.git('diff', '--no-renames', '--name-only', renamed, tree), 'new.txt')
        landed = self.git('commit-tree', result['checked'][0]['tree'], '-p', renamed, '-p', a['head'], '-m', 'A')
        with self.assertRaises(subprocess.CalledProcessError) as conflict:
            self.git('merge-tree', '--write-tree', landed, b['head'])
        self.assertEqual(conflict.exception.returncode, 1)
        self.assertIn('new.txt', conflict.exception.output)

    def test_candidate_rename_includes_both_ends(self):
        a, b = self.items
        a['head'] = self.single_file('new.txt', 'base', self.base)
        b['head'] = self.single_file('new.txt', 'different', self.base)
        for row in self.items:
            self.git('update-ref', 'refs/heads/' + row['branch'], row['head'])
        result = self.batch()
        self.assertEqual(result['overlap_paths'], 2)
        self.assertEqual([row['changed'] for row in result['checked']], [2, 2])

    def test_remote_rechecks_full_set(self):
        url = b'https://github.com/iampkuhz/feipi-agent-kit\n'
        refs = {'refs/heads/main': self.base, 'refs/heads/a': self.items[0]['head']}
        data = ''.join(f'{sha}\t{name}\n' for name, sha in refs.items()).encode()
        with patch.object(candidates, 'git', side_effect=[url, data]):
            candidates.remote(self.root, refs)
        for changed in (data.splitlines()[0], data.replace(self.base.encode(), b'0' * 40)):
            with patch.object(candidates, 'git', side_effect=[url, changed]), self.assertRaises(ValueError):
                candidates.remote(self.root, refs)

    def test_merge_check_requires_strict_remote_gate_and_reviewed_tree(self):
        head = self.items[0]['head']
        tree = self.git('rev-parse', head + '^{tree}')
        inputs = dict(pr=1, base=self.base, head=head, tree=tree)
        repo = dict(full_name='iampkuhz/feipi-agent-kit')
        pr = dict(state='open', draft=False, auto_merge=None, mergeable_state='clean',
                  base=dict(sha=self.base, ref='main', repo=repo), head=dict(sha=head, ref='a', repo=repo),
                  merge_commit_sha='trial')
        trial = dict(parents=[dict(sha=self.base), dict(sha=head)], tree=dict(sha=tree))
        params = dict(strict_required_status_checks_policy=True,
                      required_status_checks=[dict(context='Kit verification', integration_id=15368)])
        rules = [dict(type='required_status_checks', parameters=params, ruleset_id=1)]
        rule = dict(enforcement='active', bypass_actors=[])
        check = dict(name='Kit verification', state='SUCCESS')

        def verify():
            with patch.object(candidates, 'run_json', side_effect=[pr, trial, rules, rule, [check]]), \
                    patch.object(candidates, 'remote', self.observe):
                return candidates.merge_check(self.root, inputs)

        self.assertFalse(verify()['write'])
        for target, diff in [(pr, dict(state='closed')), (pr, dict(auto_merge={})),
                             (pr['base'], dict(sha=head)), (pr['head'], dict(sha=self.base)),
                             (inputs, dict(tree=self.base)), (trial, dict(parents=[])),
                             (params, dict(strict_required_status_checks_policy=False)),
                             (rule, dict(bypass_actors=[{}])), (check, dict(state='PENDING'))]:
            with self.subTest(change=diff), patch.dict(target, diff), self.assertRaises(ValueError):
                verify()
        self.git('update-ref', 'refs/heads/main', self.items[1]['head'], self.base)
        with self.assertRaisesRegex(ValueError, '远端变化'):
            verify()

    def test_same_ref_only_one_writer_from_same_base(self):
        # 仅验 Git 的单引用旧值比较。GitHub 合入接口不接受 expected base。
        for branch in ['main', 'a']:
            ref = 'refs/heads/' + branch
            old = self.git('rev-parse', ref)
            heads = [self.commit(name, old) for name in ('one', 'two')]
            gate = Barrier(2, timeout=10)

            def compete(head):
                gate.wait()
                try:
                    self.git('update-ref', ref, head, old)
                    return head
                except subprocess.CalledProcessError:
                    return None

            with ThreadPoolExecutor(max_workers=2) as pool:
                winners = list(filter(None, pool.map(compete, heads)))
            self.assertEqual(winners, [self.git('rev-parse', ref)])

    def test_two_checkouts_racing_one_branch_and_recovering_by_readback(self):
        ref = 'refs/heads/candidate'
        self.git('update-ref', ref, self.base)
        both = Barrier(2, timeout=10)

        def push(item):
            path = self.temp / item['branch']
            self.git('clone', '--quiet', '--no-local', '--bare', str(self.root), str(path))
            both.wait()
            try:
                self.git('-C', str(path), 'push', 'origin', item['head'] + ':' + ref)
                return item['head']
            except subprocess.CalledProcessError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            winners = list(filter(None, pool.map(push, self.items)))
        # 模拟丢失 push 输出，两个独立副本均只回读同一结果。
        for item in self.items:
            actual = self.git('-C', str(self.temp / item['branch']), 'ls-remote', 'origin', ref)
            self.assertEqual(winners, [actual.split()[0]])

    def test_real_remote_rejects_untrusted_source(self):
        self.git('remote', 'add', 'origin', str(self.temp))
        with self.assertRaisesRegex(ValueError, '原仓库'):
            candidates.remote(self.root, {})


if __name__ == '__main__':
    unittest.main()
