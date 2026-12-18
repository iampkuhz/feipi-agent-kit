"""在独立目录接通真实核验器、发布端和通知客户端。仅启动隔离 Python 子进程，禁止网络和真实消息。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from copy import deepcopy
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock, patch

import test_verify_deployment as fixtures


def load():
    spec = importlib.util.spec_from_file_location('publisher', fixtures.SCRIPT.with_name('publish-deployment.py'))
    publisher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(publisher)
    # 仅模拟受管系统下任务目录的属主。文件安全和锁均用本机实物核验。
    publisher.client.task_owner = Mock(return_value=os.getuid() + 1)
    return publisher


class Publication(unittest.TestCase):
    def setUp(self):
        self.pub = load()
        self.fx = fixtures.Deployment()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.fx.without_pr()
        self.fx.card.update(blocked_by=[])
        self.cards = {k: dict(self.fx.card, id=k, identifier='TEST-' + k) for k in ('a', 'b')}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bind(Path(tmp.name).resolve())
        self.pub.initialize(self.config)
        self.assertEqual(self.tick(), 0)

    def bind(self, root):
        self.root = root
        self.path = root / 'deployments.json'
        self.state = root / 'receipts.json'
        self.config = dict(self.fx.binding, workspace_slug='test', web_url='https://multica.ai',
                           enabled=True, decision_source=str(self.path),
                           decision_scope=dict(view_id='view', projects=['project'], task_root=str(root)))
        self.send = Mock(return_value=71)

    def read(self, *args):
        if args[:2] == ('issue', 'get'):
            return deepcopy(self.cards[args[2]])
        if args[:2] == ('issue', 'pull-requests'):
            return dict(pull_requests=[])
        return self.fx.read(*args)

    def publish(self, key='a', **kwargs):
        def get(endpoint):
            # 独立的第二个 GitHub 运行和实际入口。
            if key == 'a':
                return self.fx.get(endpoint)
            result = self.fx.get(endpoint.replace('/runs/48', '/runs/47'))
            if isinstance(result, dict) and result.get('id') == 47:
                result['id'] = 48
            if 'workflow_runs' in result:
                for run in result['workflow_runs']:
                    run['id'] = 48
            return result

        return self.pub.refresh(self.config, key, kwargs.get('read', self.read), kwargs.get('get', get),
                                publish=kwargs.get('publish', True))

    def tick(self, deliver=None):
        client = self.pub.client
        with patch.object(client, 'cli', lambda config, *args: (self.read(*args), '')), patch('time.sleep'):
            return client.tick(self.config, self.state, lambda *_: {'issues': self.cards},
                               deliver or self.send)['delivered']

    def records(self):
        return self.pub.client.decision_records(self.config)

    def attempt(self, n):
        self.fx.run.update(run_attempt=n)
        self.fx.rows.update(workflow_runs=[deepcopy(self.fx.run)])

    def test_two_live_requests_update_one_and_withdraw_only_that_card(self):
        before = self.path.read_bytes(), self.state.read_bytes()
        self.assertEqual(self.publish(publish=False), dict(state='pending', published=False))
        self.assertEqual(before, (self.path.read_bytes(), self.state.read_bytes()))
        self.assertEqual(self.publish()['state'], 'pending')
        self.assertEqual(self.publish('b')['state'], 'pending')
        b = self.records()['b']
        self.attempt(3)
        self.assertEqual(self.publish()['state'], 'pending')
        self.assertEqual(self.records()['b'], b)
        self.assertEqual([self.tick(), self.tick()], [2, 0])
        messages = [call.args[1]['rich_message']['markdown'] for call in self.send.call_args_list]
        self.assertEqual(sum('/runs/47/attempts/3' in text for text in messages), 1)
        self.assertEqual(sum('/runs/48/attempts/2' in text for text in messages), 1)
        self.fx.responses[fixtures.PENDING] = []
        self.assertEqual(self.publish()['state'], 'inactive')
        self.assertEqual(self.records(), {'b': b})
        self.assertEqual(self.tick(), 0)
        self.assertEqual(set(json.loads(self.state.read_text())['active_requests']), {'b'})

    def test_unverified_does_not_erase_or_replay_receipts(self):
        self.publish()
        self.publish('b')
        failure = Mock(side_effect=OSError('敏感上游信息'))
        report = self.publish(get=failure)
        self.assertEqual(report['state'], 'unverified')
        self.assertNotIn('敏感', str(report))
        self.assertEqual(set(self.records()['a']), {'workspace_id', 'issue_id', 'checked_at', 'state'})
        self.assertEqual(self.pub.check(self.config)['failures'], 1)
        self.assertEqual(self.tick(), 1)
        self.pub = load()
        self.assertEqual(self.publish()['state'], 'pending')
        self.assertEqual(self.tick(), 1)
        for _ in range(2):
            self.publish(get=failure)
            self.assertEqual(self.tick(), 0)
            self.publish()
            self.assertEqual(self.tick(), 0)
        self.assertEqual(self.send.call_count, 2)

    def test_withdrawal_even_when_client_missed_all_intermediate_updates(self):
        self.publish()
        self.fx.responses[fixtures.PENDING] = []
        self.assertEqual(self.publish()['state'], 'inactive')
        self.assertEqual(self.records(), {})
        self.assertEqual(self.pub.check(self.config), dict(state='inactive', records=0, failures=0, expired=0, inactive=1))
        self.fx.responses[fixtures.PENDING] = [self.fx.pending]
        self.pub = load()
        self.assertEqual(self.publish()['state'], 'unverified')
        self.assertEqual(self.tick(), 0)
        self.attempt(3)
        self.assertEqual(self.publish()['state'], 'pending')
        self.assertEqual(self.tick(), 1)

    def test_inactive_applies_to_all_retired_fingerprints_but_not_a_new_request(self):
        self.assertEqual(self.publish()['state'], 'pending')
        with patch.dict(self.fx.responses, {fixtures.PENDING: []}):
            self.assertEqual(self.publish()['state'], 'inactive')
        # 同一尝试的另一个环境也是独立请求。不能只记住最后移除的指纹。
        with patch.dict(self.fx.pending['environment'], id=18):
            self.assertEqual(self.publish()['state'], 'pending')
        self.cards['a']['revision'] = 6
        with patch.dict(self.fx.responses, {fixtures.PENDING: []}):
            self.assertEqual(self.publish()['state'], 'inactive')
        for environment in (17, 18):
            with patch.dict(self.fx.pending['environment'], id=environment):
                self.assertEqual(self.publish()['state'], 'unverified')
                self.assertEqual(self.tick(), 0)
        with patch.dict(self.fx.pending['environment'], id=19):
            self.assertEqual(self.publish()['state'], 'pending')
            self.assertEqual([self.tick(), self.tick()], [1, 0])

    def test_only_verified_empty_updates_the_matching_card(self):
        self.publish()
        with patch.dict(self.fx.responses, {fixtures.PENDING: []}):
            self.assertEqual(self.publish()['state'], 'inactive')
            self.cards['a']['revision'] = 6
            self.cards['b']['revision'] = 7
            self.assertEqual(self.publish('b')['state'], 'inactive')
            before = self.path.read_bytes()
            self.assertEqual(self.publish(publish=False)['state'], 'inactive')
            self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.publish(get=Mock(side_effect=OSError()))['state'], 'unverified')
        history = json.loads(self.path.read_text())['history']
        self.assertEqual(history['inactive_revisions'], {'a': 5, 'b': 7})
        self.assertEqual(history['revisions']['a'], 6)
        self.assertEqual(self.publish()['state'], 'pending')
        self.assertEqual([self.tick(), self.tick()], [1, 0])

    def test_unchecked_inactive_and_stale_are_distinct_for_operations(self):
        self.assertEqual(self.pub.check(self.config)['state'], 'unverified')
        self.fx.responses[fixtures.PENDING] = []
        self.assertEqual(self.publish()['state'], 'inactive')
        self.tick()
        self.assertEqual(json.loads(self.state.read_text())['coverage']['state'], 'unverified')
        self.assertEqual(self.publish('b')['state'], 'inactive')
        self.tick()
        self.assertIsNone(json.loads(self.state.read_text())['coverage'])
        self.cards['a']['revision'] += 1
        self.tick()
        self.assertEqual(json.loads(self.state.read_text())['coverage']['state'], 'unverified')
        with patch('time.time', return_value=self.pub.time.time() + 121):
            self.assertEqual(self.pub.check(self.config)['expired'], 2)
            self.assertEqual(self.pub.check(self.config)['state'], 'unverified')
        self.send.assert_not_called()

    def test_higher_attempt_seen_before_failed_query_blocks_late_old_answer(self):
        self.attempt(4)
        with patch.dict(self.fx.responses, {fixtures.PENDING: None}):
            self.assertEqual(self.publish()['state'], 'unverified')
        self.attempt(3)
        self.assertEqual(self.publish()['state'], 'unverified')
        self.assertEqual(self.tick(), 0)
        self.attempt(4)
        self.assertEqual(self.publish()['state'], 'pending')
        self.assertEqual(self.tick(), 1)

    def test_stale_attempt_and_card_revision_after_restart(self):
        self.attempt(4)
        self.cards['a']['revision'] = 9
        self.publish()
        self.pub = load()
        self.attempt(2)
        self.assertEqual(self.publish()['state'], 'unverified')
        self.assertEqual(self.tick(), 0)
        self.attempt(5)
        self.cards['a']['revision'] = 8
        self.assertEqual(self.publish()['state'], 'unverified')
        self.assertEqual(self.tick(), 0)
        self.cards['a']['revision'] = 10
        self.assertEqual(self.publish()['state'], 'pending')
        self.assertEqual(self.tick(), 1)

    def test_changed_candidate_and_scope_never_leave_old_action(self):
        for change in (dict(description='v1.2.3 ' + 'a' * 40), dict(workspace_id='other'),
                       dict(project_id='other'), dict(id='b')):
            with self.subTest(change=change):
                self.assertEqual(self.publish()['state'], 'pending')
                with patch.dict(self.cards['a'], change):
                    self.assertEqual(self.publish()['state'], 'unverified')
                self.assertNotIn('entry', self.records()['a'])
                self.assertEqual(self.tick(), 0)
        with patch.dict(self.fx.view['query'], projectFilters=['project', 'other']):
            self.assertEqual(self.publish()['state'], 'unverified')
        with patch.dict(self.fx.profile, id='someone'):
            self.assertEqual(self.publish()['state'], 'unverified')
        with patch.dict(self.fx.responses['/user'], id=88):
            self.assertEqual(self.publish()['state'], 'unverified')
        self.assertEqual(self.tick(), 0)

    def test_disabled_unbound_or_wrong_destination_stops_before_probe(self):
        original = self.path.read_bytes()
        for change in (dict(enabled=False), dict(telegram_chat_id=''), dict(github_user_id=True),
                       dict(decision_owner_id=''), dict(telegram_chat_id='456'), dict(workspace_id='ws2'),
                       dict(notification_policy={'projects': {'project': {'events': []}}})):
            read = Mock()
            with self.subTest(keys=list(change)), patch.dict(self.config, change):
                with self.assertRaises(self.pub.client.Unavailable):
                    self.publish(read=read)
                read.assert_not_called()
                with self.assertRaises(self.pub.client.Unavailable):
                    self.tick()
        self.assertEqual(self.path.read_bytes(), original)

    def test_real_same_user_task_cannot_use_a_claimed_identity(self):
        # 不带模拟属主的实际程序。即使传入一个不同的 UID，也不得依赖该值。
        client = self.pub.sibling('task-notifications')
        self.config['decision_scope']['task_uid'] = os.getuid() + 1
        with self.assertRaises(client.Unavailable):
            client.DecisionStore(self.config)
        self.pub.client.task_owner.return_value = os.getuid()
        with self.assertRaises(self.pub.client.Unavailable):
            self.publish()

    def test_fresh_version_requires_new_evidence_and_retires_previous_request(self):
        self.publish()
        old = self.records()['a']
        sha = 'bc' * 20
        self.cards['a'].update(description='v1.2.3 ' + sha, revision=6, description_revision=1)
        self.fx.run.update(id=57, head_sha=sha)
        self.fx.responses[fixtures.REF.replace('v1.0', 'v1.2.3')]['object']['sha'] = sha
        self.fx.responses[fixtures.LIST.replace(fixtures.SHA, sha)] = dict(total_count=0, workflow_runs=[])
        listing = fixtures.LIST.replace('event=push', 'event=workflow_dispatch').replace(fixtures.SHA, sha)
        self.fx.responses[listing] = dict(total_count=1, workflow_runs=[self.fx.run])
        self.fx.responses[fixtures.RUN.replace('47', '57')] = self.fx.run
        self.fx.responses[fixtures.PENDING.replace('47', '57')] = [self.fx.pending]
        self.assertEqual(self.publish()['state'], 'pending')
        self.assertEqual(self.tick(), 1)
        self.assertIn('/runs/57/', self.send.call_args.args[1]['rich_message']['markdown'])
        self.assertNotIn(old['entry'], self.send.call_args.args[1]['rich_message']['markdown'])
        self.assertEqual(self.tick(), 0)

    def test_no_in_place_legacy_migration_or_reset(self):
        previous = self.path.read_bytes(), self.state.read_bytes()
        old = dict(self.config)
        del old['decision_scope']
        with self.assertRaises(self.pub.client.Unavailable):
            self.pub.client.decision_records(old)
        with self.assertRaises(self.pub.client.Unavailable):
            self.pub.client.tick(old, self.state)
        self.assertEqual(previous, (self.path.read_bytes(), self.state.read_bytes()))
        self.path.write_text('{}')
        with self.assertRaises(self.pub.client.Unavailable):
            self.publish()
        self.assertEqual(self.path.read_text(), '{}')

    def test_view_membership_is_separate_from_publication_and_delivery(self):
        first = dict(issues=[self.cards['b']], has_more=True, next_cursor='next')
        last = dict(issues=[], has_more=False)

        def read(*args):
            if args[:3] == ('view', 'issues', 'view'):
                return last if args[-2:] == ('--cursor', 'next') else first
            return self.read(*args)

        def view():
            return self.pub.view_status(self.config, 'a', read)

        self.publish()
        self.assertEqual(view(), 'absent')
        self.assertEqual(self.tick(), 1)
        self.assertEqual(view(), 'absent')
        last.update(issues=[self.cards['a']])
        self.assertEqual(view(), 'listed')
        self.assertEqual(self.tick(), 0)
        last.update(issues=[dict(self.cards['a'], revision=1)])
        self.assertEqual(view(), 'unverified')
        last.update(first)
        self.assertEqual(view(), 'unverified')
        self.assertEqual(self.pub.view_status(self.config, 'a', Mock(side_effect=OSError())), 'unverified')

    def test_external_change_during_probe_stops_the_final_write(self):
        def drift(*args):
            if args == ('user', 'profile', 'get'):
                receipts = json.loads(self.state.read_text())
                receipts.update(external=True)
                self.pub.client.private_write(self.state, receipts)
            return self.read(*args)

        with self.assertRaises(self.pub.client.Unavailable):
            self.publish(read=drift)
        self.assertTrue(json.loads(self.state.read_text())['external'])
        self.assertEqual(self.records()['a']['state'], 'unverified')
        self.assertEqual(self.tick(), 0)

    def test_private_directory_source_and_receipt_boundary(self):
        error = self.pub.client.Unavailable
        with self.assertRaises(error):
            self.pub.initialize(self.config)
        for obj, mode in ((self.root, 0o755), (self.path, 0o640), (self.state, 0o644)):
            previous = obj.stat().st_mode
            obj.chmod(mode)
            with self.assertRaises(error):
                self.publish()
            obj.chmod(previous)
        for obj in (self.path, self.state):
            moved = obj.rename(obj.with_suffix('.saved'))
            for link in (os.link, os.symlink):
                link(moved, obj)
                with self.assertRaises(error):
                    self.publish()
                with self.assertRaises(error):
                    self.tick()
                obj.unlink()
            moved.rename(obj)
        with patch.dict(self.config, decision_source=str(self.root / 'alias' / 'deployments.json')):
            (self.root / 'alias').symlink_to(self.root)
            with self.assertRaises(error):
                self.publish()
        self.state.unlink()
        with self.assertRaises(error):
            self.tick()
        self.assertFalse(self.state.exists())

    def test_interrupted_replace_leaves_complete_marker_and_other_card(self):
        self.publish()
        self.publish('b')
        b = self.records()['b']
        replace = os.replace

        def interrupt(src, dest):
            if Path(dest) == self.path and json.loads(Path(src).read_text())['records']['a']['state'] == 'pending':
                raise OSError('模拟中断')
            replace(src, dest)

        with patch('os.replace', interrupt), self.assertRaises(OSError):
            self.publish()
        self.assertEqual(self.records()['a']['state'], 'unverified')
        self.assertEqual(self.records()['b'], b)
        self.assertEqual(set(self.root.iterdir()), {self.path, self.state})
        self.pub = load()
        self.assertEqual(self.tick(), 1)
        self.publish()
        self.assertEqual([self.tick(), self.tick()], [1, 0])

    def test_unknown_delivery_is_not_replayed_after_restart(self):
        self.publish()
        with self.assertRaises(OSError):
            self.tick(Mock(side_effect=OSError('结果不明')))
        self.pub = load()
        self.publish()
        self.assertEqual(self.tick(), 0)
        self.assertEqual([v['state'] for v in json.loads(self.state.read_text())['receipts'].values()], ['unknown'])

    def test_concurrent_attempts_recheck_inside_same_lock(self):
        entered, release, started = Event(), Event(), Event()

        def slow(*args):
            if not entered.is_set():
                entered.set()
                release.wait(5)
            return self.read(*args)

        def late():
            started.set()
            return self.publish(get=Mock(side_effect=OSError()))

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.publish, read=slow)
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaises(BlockingIOError):
                    fd = os.open(self.root, os.O_RDONLY)
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    finally:
                        os.close(fd)
                last = pool.submit(late)
                self.assertTrue(started.wait(5))
                self.assertFalse(last.done())
            finally:
                release.set()
            self.assertEqual(first.result()['state'], 'pending')
            self.assertEqual(last.result()['state'], 'unverified')
        self.assertEqual(self.records()['a']['state'], 'unverified')
        self.assertEqual(self.tick(), 0)


class Restart(unittest.TestCase):
    """写入进程丢失全部内存后，只靠磁盘证据阻止过时请求。"""

    @staticmethod
    def write(root, failure, withdrawals):
        case = Publication()
        case.setUp()
        try:
            case.bind(root)
            case.pub.initialize(case.config)
            case.assertEqual(case.tick(), 0)
            for key in ('a', 'b'):
                case.assertEqual(case.publish(key)['state'], 'pending')

            if failure.startswith('withdraw'):
                print(case.pub.client.fingerprint(case.records()['a']), flush=True)
                case.fx.responses[fixtures.PENDING] = []
                for revision in withdrawals[:-1]:
                    case.cards['a']['revision'] = revision
                    case.assertEqual(case.publish()['state'], 'inactive')
                    case.assertEqual(set(case.records()), {'b'})
                    if failure == 'withdraw_recover':
                        case.assertEqual(case.publish(get=Mock(side_effect=OSError()))['state'], 'unverified')
                        case.assertNotIn('entry', case.records()['a'])
                case.cards['a']['revision'] = withdrawals[-1]
            else:
                case.attempt(4)

            def get(endpoint):
                if endpoint == fixtures.RUN:
                    if failure == 'detail_error':
                        raise OSError('详情读取失败')
                    if failure == 'before_detail':
                        os._exit(86)
                return case.fx.get(endpoint)

            replace = os.replace

            def interrupt(src, dst):
                if Path(dst) == case.path:
                    data = json.loads(Path(src).read_text())
                    row = data['records'].get('a', {})
                    if ((failure == 'before_pending' and row.get('state') == 'pending')
                            or (failure == 'withdraw_interrupt' and 'a' in data['inactive'])):
                        os._exit(86)
                replace(src, dst)

            with patch('os.replace', interrupt):
                result = case.publish(get=get)
            case.assertEqual(result['state'], 'inactive' if failure.startswith('withdraw') else 'unverified')
        finally:
            case.doCleanups()

    def replay(self, failure, withdrawals=(6,)):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
            root = Path(tmp).resolve() / 'channel'
            root.mkdir(mode=0o700)
            code = ('import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); '
                    'from test_publish_deployment import Restart; '
                    'Restart.write(Path(sys.argv[2]), sys.argv[3], list(map(int, sys.argv[4:])))')
            child = subprocess.run([sys.executable, '-IB', '-c', code, str(Path(__file__).resolve().parent),
                                    str(root), failure, *map(str, withdrawals)],
                                   env=dict(HOME=tmp, TMPDIR=tmp, PATH=os.defpath),
                                   capture_output=True, text=True, timeout=30)
            interrupted = failure in ('before_detail', 'before_pending', 'withdraw_interrupt')
            self.assertEqual(child.returncode, 86 if interrupted else 0, child.stderr)
            case = Publication()
            case.setUp()
            cleanup.callback(case.doCleanups)
            case.bind(root)
            b = case.records()['b']
            if failure in ('withdraw', 'withdraw_recover'):
                self.assertNotIn('a', case.records())
            else:
                self.assertEqual(case.records()['a']['state'], 'unverified')
            if failure.startswith('withdraw'):
                case.cards['a']['revision'] = withdrawals[-1]
                history = json.loads(case.path.read_text())['history']
                self.assertEqual(history['withdrawn'], {child.stdout.strip(): withdrawals[0]})
                self.assertNotIn('a', history['active_requests'])
                self.assertNotIn('a', history['suspended_requests'])
            else:
                self.assertEqual(json.loads(case.path.read_text())['history']['run_attempts']['89:47'], 4)
                case.attempt(3)
            self.assertEqual(case.publish()['state'], 'unverified')
            if failure.startswith('withdraw'):
                self.assertEqual(history['inactive_revisions'], {'a': withdrawals[-1]})
                self.assertEqual(case.publish(get=Mock(side_effect=OSError()))['state'], 'unverified')
                self.assertEqual(case.publish()['state'], 'unverified')
                recovered = json.loads(case.path.read_text())['history']
                for key in ('withdrawn', 'inactive_revisions'):
                    self.assertEqual(recovered[key], history[key])
                self.assertNotIn('entry', case.records()['a'])
            self.assertEqual(case.records()['b'], b)
            self.assertEqual(case.tick(), 1)
            case.attempt(4)
            self.assertEqual(case.publish()['state'], 'pending')
            self.assertEqual([case.tick(), case.tick()], [1, 0])
            first, second = [c.args[1]['rich_message']['markdown'] for c in case.send.call_args_list]
            self.assertIn('/runs/48/attempts/2', first)
            self.assertIn('/runs/47/attempts/4', second)

    def test_detail_query_failed_after_list(self):
        self.replay('detail_error')

    def test_exit_before_detail_query(self):
        self.replay('before_detail')

    def test_exit_before_pending_replace(self):
        self.replay('before_pending')

    def test_withdrawal_in_new_revision(self):
        self.replay('withdraw')

    def test_exit_before_withdrawal_replace(self):
        self.replay('withdraw_interrupt')

    def test_same_final_withdrawal_across_histories(self):
        for revisions in ((6, 6), (5, 6), (6, 7), (5, 6, 7), (5, 5, 6, 6, 7, 7)):
            with self.subTest(revisions=revisions):
                self.replay('withdraw', revisions)

    def test_repeat_withdrawal_after_query_failure(self):
        self.replay('withdraw_recover', (5, 6, 7))

    def test_exit_before_repeated_withdrawal_replace(self):
        self.replay('withdraw_interrupt', (5, 6))


if __name__ == '__main__':
    unittest.main()
