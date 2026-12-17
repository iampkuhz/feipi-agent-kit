"""从原系统的合成 GET 应答到真实通知客户端。所有外部调用都封锁。"""
from copy import deepcopy
import importlib.util
import io
from itertools import permutations
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / 'notifications/verify-deployment.py'
SPEC = importlib.util.spec_from_file_location('verify_deployment', SCRIPT)
verify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify)
SHA = 'a1' * 20
REPO = 'sample/demo'
REF = '/repos/sample/demo/git/ref/tags/v1.0'
TAG = '/repos/sample/demo/git/tags/' + '11' * 20
LIST = '/repos/sample/demo/actions/runs?event=push&status=waiting&head_sha=' + SHA + '&per_page=100'
RUN = '/repos/sample/demo/actions/runs/47'
PENDING = RUN + '/pending_deployments'
ENTRY = 'https://github.com/sample/demo/actions/runs/47/attempts/2'


def release_body():
    """完整脱敏的原始换行、等宽关联项及相对位置。不得只摘取版本与提交。"""
    return Path(__file__).with_name('fixtures').joinpath('release-card-r4.txt').read_text(encoding='utf-8')


class Deployment(unittest.TestCase):
    def setUp(self):
        self.release = dict(issue_id='card', schema='release-tag-authorization.v1', repository=REPO,
                            tag='v1.0', target_sha=SHA, release_environment='release')
        self.summary = dict(id='summary', revision=2, created_at='2026-10-01T02:00:00Z',
                            author_id='coordinator', author_type='agent',
                            content='### 待你决策\n功能｜发布\n情况｜等待本人\n请你｜核对候选')
        self.card = dict(id='card', workspace_id='ws', project_id='project', revision=5,
                         description_revision=3, status='blocked', blocked_count=0, blocked_by=[],
                         last_activity_at='2026-10-01T02:00:00Z', assignee_type='agent',
                         assignee_id='coordinator', pinned_comments=[], labels=[],
                         description='候选 ' + SHA, title='合成部署', identifier='TEST-7')
        self.view = dict(workspace_id='ws', owner_id='owner', id='view', visibility='private',
                         query=dict(projectFilters=['project']))
        self.profile = dict(id='owner', github_login='Demo', github_noreply_email='73+Demo@users.noreply.github.com')
        self.resource = dict(workspace_id='ws', project_id='project', resource_type='github_repo',
                             resource_ref=dict(url='https://github.com/' + REPO))
        self.run = dict(id=47, run_attempt=2, status='waiting', conclusion=None, head_sha=SHA,
                        event='push', head_branch='v1.0', repository=dict(id=89, full_name=REPO),
                        head_repository=dict(id=89, full_name=REPO))
        self.pending = dict(environment=dict(id=17, name='release'), current_user_can_approve=True,
                            reviewers=[dict(type='User', reviewer=dict(id=73, login='demo'))])
        self.responses = {'/user': dict(id=73, type='User', login='demo'), RUN: self.run, PENDING: [self.pending]}
        self.responses[REF] = dict(ref='refs/tags/v1.0', object=dict(type='tag', sha='11' * 20))
        self.responses[TAG] = dict(tag='v1.0', sha='11' * 20, object=dict(type='commit', sha=SHA))
        self.responses[LIST] = dict(total_count=1, workflow_runs=[deepcopy(self.run)])
        self.history = dict(id='dep', identifier='TEST-1', via='manual', status='done', closed=True)
        self.done = dict(id='dep', workspace_id='ws', project_id='project', identifier='TEST-1',
                         revision=4, status='done', status_category='done', duplicate_of=None,
                         blocking=[dict(id='card', identifier='TEST-7', via='manual', closed=False, status='blocked')])
        self.queries = []
        for name in ('subprocess.run', 'socket.socket.connect', 'urllib.request.build_opener'):
            guard = patch(name, side_effect=AssertionError('禁止真实外部调用'))
            guard.start()
            self.addCleanup(guard.stop)

    def read(self, *args):
        self.card['metadata'] = {'git.release.authorization': json.dumps(self.release)}
        results = {
            ('user', 'profile', 'get'): self.profile,
            ('view', 'get', 'view'): self.view,
            ('issue', 'get', 'card'): self.card,
            ('project', 'resource', 'list', 'project'): [self.resource],
            ('project', 'list'): [dict(id='project', title='合成项目')],
            ('issue', 'get', 'dep'): self.done,
            ('issue', 'comment', 'list', 'card', '--roots-only', '--summary', '--compact'): [self.summary],
            ('issue', 'comment', 'list', 'card', '--thread', 'summary', '--tail', '1', '--compact'): [self.summary],
        }
        return deepcopy(results[args])

    def get(self, endpoint):
        self.queries.append(endpoint)
        return deepcopy(self.responses[endpoint])

    def preview(self):
        with tempfile.TemporaryDirectory() as directory:
            return verify.preview(self.read, self.get, 'ws', 'view', 'card', Path(directory))

    def test_named_pending_deployment_reaches_only_the_bound_action_once(self):
        self.assertEqual(self.preview(), dict(preview=True, entry=ENTRY, candidate=SHA, count=1))
        self.assertEqual(self.queries, ['/user', REF, TAG, LIST, RUN, PENDING] * 2)

    def dispatch(self):
        tag = 'v1.2.3'
        self.release.update(tag=tag, release_environment='release-public')
        self.card['description'] = tag + ' ' + SHA
        self.run.update(event='workflow_dispatch', head_branch=tag, workflow_id=32,
                        path='.github/workflows/release.yml', display_title='正式发行晋升 · ' + tag)
        self.pending['environment'].update(name='release-public')
        self.responses[REF.replace('v1.0', tag)] = dict(ref='refs/tags/' + tag, object=dict(type='commit', sha=SHA))
        endpoint = LIST.replace('event=push', 'event=workflow_dispatch')
        self.responses[endpoint] = dict(total_count=1, workflow_runs=[deepcopy(self.run)])
        return self.responses[endpoint]

    def test_public_promotion_ignores_same_commit_prepare_and_unrelated_workflows(self):
        rows = self.dispatch()
        prepare = dict(self.run, id=46, head_branch='main', display_title='私有候选构建 · v1.2.3')
        unrelated = dict(self.run, id=45, path='.github/workflows/private.yml')
        rows['workflow_runs'].extend([prepare, unrelated])
        rows.update(total_count=3)
        self.assertEqual(self.preview(), dict(preview=True, entry=ENTRY, candidate=SHA, count=1))
        self.assertEqual(self.queries.count(LIST), 2)
        for item in (prepare, unrelated, dict(self.run, event='push'), dict(self.run, head_branch='main'),
                     dict(self.run, display_title=prepare['display_title']), dict(self.run, head_branch='v1.2.4')):
            rows.update(total_count=1, workflow_runs=[item])
            with self.subTest(run=item['id']), self.assertRaises(verify.Unverified):
                self.preview()

    def without_pr(self):
        self.rows = self.dispatch()
        self.card.update(blocked_by=[self.history], description_revision=0,
                         title='合成卡 https://example.invalid/fake')
        self.binding = dict(workspace_id='ws', decision_owner_id='owner', github_user_id=73,
                            telegram_chat_id='123')
        self.resources, self.links, self.metadata = [self.resource], [], {}
        self.repo = dict(id=89, full_name=REPO, archived=False, disabled=False)
        self.workflow = dict(id=32, path=self.run['path'], state='active')
        self.responses['/repos/' + REPO] = self.repo
        self.responses['/repos/' + REPO + '/actions/workflows/release.yml'] = self.workflow
        original = self.read

        def read(*args):
            if args == ('issue', 'pull-requests', 'card'):
                return dict(pull_requests=self.links)
            if args[:3] == ('project', 'resource', 'list'):
                return self.resources
            if args[:3] == ('issue', 'comment', 'list'):
                raise AssertionError('无 PR 的正式运行不应需要评论')
            data = original(*args)
            if args == ('issue', 'get', 'card'):
                data['metadata'] = self.metadata
            return data

        self.read = read

    def probe(self):
        with tempfile.TemporaryDirectory() as root:
            result = verify.probe(self.read, self.get, 'ws', 'view', 'card', root, binding=self.binding)
            self.assertEqual(list(Path(root).iterdir()), [])
            return result

    def assert_gap(self, observation):
        result, records = observation
        self.assertEqual((result.get('state'), result['count']), ('unverified', 0))
        self.assertNotIn('entry', result)
        self.assertEqual(set(records), {'card'})
        marker = records['card']
        self.assertEqual(set(marker), {'workspace_id', 'issue_id', 'checked_at', 'state'})
        self.assertEqual((marker['state'], marker['workspace_id'], marker['issue_id']), ('unverified', 'ws', 'card'))
        self.assertTrue(marker['checked_at'])
        return result

    def channel(self):
        spec = importlib.util.spec_from_file_location('consumer', SCRIPT.with_name('task-notifications.py'))
        consumer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(consumer)
        consumer.cli = lambda config, *args: (self.read(*args), '')
        send = Mock(return_value=33)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = tmp.name
        state = Path(directory) / 'state'
        config = dict(self.binding, decision_source=str(Path(directory) / 'source'),
                      workspace_slug='test', web_url='https://multica.ai')

        def tick(records):
            consumer.private_write(config['decision_source'], records)
            snapshot = {'issues': {'card': self.card}}
            return consumer.tick(config, state, lambda *_: snapshot, send)['delivered']

        return tick, send, state

    def test_no_pr_replay_through_persistent_consumer(self):
        self.without_pr()
        tick, send, state = self.channel()
        self.assertEqual(tick({}), 0)
        result, records = self.probe()
        self.assertEqual(result, dict(preview=True, entry=ENTRY, candidate=SHA, count=1))
        self.assertNotIn('comment_id', records['card'])
        self.assertEqual(tick(records), 1)
        self.assertEqual(tick(self.probe()[1]), 0)
        text = send.call_args.args[1]['rich_message']['markdown']
        self.assertEqual(text.count(ENTRY), 1)
        self.assertNotIn('example.invalid', text)
        self.assertEqual(self.queries.count(PENDING), 4)
        self.responses[PENDING] = []
        result, empty = self.probe()
        self.assertEqual((result['state'], empty, tick(empty)), ('inactive', {}, 0))
        self.assertEqual(json.loads(state.read_text())['active_requests'], {})
        self.assertEqual(tick(records), 0)
        self.responses[PENDING] = [self.pending]
        self.run.update(run_attempt=3)
        self.rows.update(workflow_runs=[self.run])
        result, retry = self.probe()
        self.assertTrue(result['entry'].endswith('/attempts/3'))
        self.assertEqual(tick(retry), 1)
        self.assertEqual(tick(retry), 0)
        self.card.update(description='v1.2.4 ' + 'bc' * 20)
        self.assertEqual(tick(self.probe()[1]), 0)
        self.assertEqual(json.loads(state.read_text())['active_requests'], {})
        self.assertEqual(send.call_count, 2)

    def test_no_pr_does_not_infer_a_binding_from_free_text_or_conflicting_sources(self):
        self.without_pr()
        self.card.update(pinned_comments=[self.summary], labels=['release-public'])
        self.card['title'] = '正式发行晋升 · v1.2.3 ' + SHA
        for text in ('', SHA, 'v1.2.3', ENTRY, 'https://example.invalid/v1.2.3/' + SHA,
                     'v1.2.3 [详情](https://example.invalid/' + SHA + ')',
                     '<!-- v1.2.3 ' + SHA + ' -->', '> v1.2.3 ' + SHA,
                     'v1.2.3 ' + SHA + ' **v2.0.0**'):
            with self.subTest(text=text), patch.dict(self.card, description=text):
                result = self.assert_gap(self.probe())
                self.assertEqual(result['checks']['stage'], 'locator')
                self.assertIn('recovery', result)
        with patch.dict(self.metadata, {'git.release.authorization': 'invalid'}):
            self.assert_gap(self.probe())
        self.links.append(dict(provider='github', workspace_id='ws', state='merged', snapshot_available=False))
        self.assert_gap(self.probe())
        self.links.clear()
        self.resources.append(deepcopy(self.resource))
        self.assert_gap(self.probe())
        self.assertEqual(self.queries, [])

    def test_history_only_card_resolves_the_tag_not_a_body_commit(self):
        self.without_pr()
        tick, send, _ = self.channel()
        tick({})
        history = ['b' * 40, 'c' * 40]
        body = release_body()
        lines = body.splitlines()
        self.assertEqual(len(body), 3364)
        self.assertEqual(list(map(len, lines)), [8, 0, 36, 0, 8, 0, 102, 0, 17, 0, 186, 448, 180, 191, 193, 0,
                                               16, 0, 390, 271, 0, 14, 0, 174, 150, 235, 0, 15, 0, 316, 163, 220])
        self.assertEqual(lines[2].index('v1.2.3'), 12)
        self.assertGreater(body.index('v1.2.4'), 2000)
        row = lines[11]
        self.assertEqual(len(row), 448)
        self.assertEqual([row.index(token) for token in ('[条目1', history[0], '[条目2', history[1])],
                         [19, 118, 166, 265])
        self.assertEqual(row[305:307], '`。')
        self.card.update(description_revision=4, description=body)
        result, records = self.probe()
        self.assertEqual(result, dict(preview=True, entry=ENTRY, candidate=SHA, count=1))
        self.assertEqual(records['card']['run']['tag_commit'], SHA)
        self.assertEqual(self.queries.count(REF.replace('v1.0', 'v1.2.3')), 2)
        self.assertEqual(self.queries.count(LIST.replace('event=push', 'event=workflow_dispatch')), 2)
        self.assertFalse(any(sha in url for url in self.queries for sha in history))
        missing = deepcopy(records)
        del missing['card']['run']['tag_commit']
        self.assertEqual(tick(missing), 0)
        self.assertEqual([tick(records), tick(records)], [1, 0])
        text = send.call_args.args[1]['rich_message']['markdown']
        self.assertIn(SHA, text)
        self.assertNotIn(history[0], text)
        self.responses[PENDING] = []
        inactive, empty = self.probe()
        self.assertEqual((inactive['state'], tick(empty), tick(records)), ('inactive', 0, 0))
        send.assert_called_once()
        self.responses[PENDING] = [self.pending]
        # 多个提交中有一个恰好是标签目标，不能从混合候选里择一。
        self.card.update(description=body.replace(history[1], SHA))
        self.assert_gap(self.probe())

    def test_history_occurrences_never_collapse_to_a_single_candidate(self):
        self.without_pr()
        self.card.update(description_revision=4)
        # 同一修订的旧回执也要由消费端按现有正文否决，不能只测预览。
        old_single = self.probe()[1]
        self.card.update(description=release_body())
        old_history = self.probe()[1]
        b, c = 'b' * 40, 'c' * 40
        for first in (SHA, b, c):
            for second in (SHA, b, c):
                with self.subTest(first=first[:4], second=second[:4]):
                    # 按位置替换，防止交换两个历史项时发生级联替换。
                    lines = release_body().splitlines()
                    row = lines[11]
                    lines[11] = row[:118] + first + row[158:265] + second + row[305:]
                    self.card.update(description='\n'.join(lines))
                    self.queries.clear()
                    tick, send, _ = self.channel()
                    tick({})
                    result, records = self.probe()
                    if first != second and SHA not in (first, second):
                        self.assertEqual(result.get('candidate'), SHA)
                        self.assertEqual([tick(records), tick(records)], [1, 0])
                        send.assert_called_once()
                    else:
                        self.assert_gap((result, records))
                        if first == second:
                            self.assertEqual(result['checks']['stage'], 'locator')
                            self.assertEqual(self.queries, [])
                        self.assertEqual(tick(records), 0)
                        send.assert_not_called()
                        # 分开建立消费基线，避免故障标记或另一份回执掩盖错误放行。
                        for old in (old_single, old_history):
                            replay, delivered, _ = self.channel()
                            self.assertEqual([replay({}), replay(old)], [0, 0])
                            delivered.assert_not_called()

    def assert_unresolved_record(self, body, *snapshots):
        self.card.update(description=body)
        self.queries.clear()
        result, records = self.probe()
        gap = self.assert_gap((result, records))
        self.assertEqual(gap['checks']['stage'], 'locator')
        self.assertIn('git.release.authorization', gap['recovery'])
        self.assertEqual(self.queries, [])
        # 不在同一通道依次投递，避免故障时间或已消费的回执掩盖误发。
        for snapshot in (records, *snapshots):
            tick, send, _ = self.channel()
            self.assertEqual([tick({}), tick(snapshot)], [0, 0])
            send.assert_not_called()

    def test_reordering_a_single_historical_or_linked_record_never_promotes_it(self):
        self.without_pr()
        self.card.update(description_revision=4)
        single = self.probe()[1]
        self.card.update(description=release_body())
        history = self.probe()[1]
        for role in ('历史', '历史提交', '历史记录', '历史版本', '[甲](/a)对应'):
            for fields in permutations((role, 'v1.2.3', SHA)):
                for sep in (' ', '\n', '\r\n'):
                    with self.subTest(fields=fields, sep=sep):
                        self.assert_unresolved_record(sep.join(fields), single, history)

    def test_single_record_rejects_ambiguous_context_even_with_a_candidate_field(self):
        self.without_pr()
        single = self.probe()[1]
        for body in (
                f'历**史**版\n本：__v1.2.3__\r\n候选提交：`{SHA}`', f'v1.2.3 候选提交 {SHA}（历史记录）',
                f'历史版本 v1.2.3。\n\n候选 {SHA}', f'v1.2.3\n[历史记录](/a) 候选 {SHA}',
                f'[甲](/a)对应 v1.2.3 候选 {SHA}', f'[甲](/a) v1.2.3 {SHA}',
                f'previous candidate: v1.2.3 {SHA}', f'上一版 v1.2.3 当前候选 {SHA}',
                f'未定用途 v1.2.3 {SHA}', f'v1.2.3 {SHA}\n用途不明',
                f'v1.2.3 {SHA} v1.2.3', f'v1.2.3 候选 {SHA}\n候选已撤回'):
            with self.subTest(body=body):
                self.assert_unresolved_record(body, single)

    def test_structured_release_cannot_promote_a_historical_record(self):
        self.dispatch()
        self.card.update(description=f'v1.2.3 候选 [核对](/entry) {SHA}')
        self.assertEqual(self.preview()['count'], 1)
        for fields in permutations(('历史版本', 'v1.2.3', SHA)):
            with self.subTest(fields=fields), self.assertRaises(verify.Unverified):
                self.card.update(description='\r\n'.join(fields))
                self.preview()

    def test_more_history_does_not_turn_a_historical_version_into_the_release_tag(self):
        self.without_pr()
        single = self.probe()[1]
        self.card.update(description=release_body())
        history = self.probe()[1]
        b, c = 'b' * 40, 'c' * 40
        for version in ('历史版本 v1.2.3', '历史记录：\r\n`v1.2.3`', '[甲](/a)对应 v1.2.3',
                        'v1.2.3（历史版本）', 'v1.2.3\n历史记录'):
            for items in (f'历史提交 {b}、{c}', f'[乙](/b)对应 {b}，[丙](/c)对应 {c}'):
                for fields in permutations((version, items)):
                    with self.subTest(fields=fields):
                        self.assert_unresolved_record('。\n'.join(fields), single, history)

    def test_declared_history_or_duplicate_is_never_a_single_candidate(self):
        self.without_pr()
        valid = self.probe()[1]
        for body in (f'历史提交 {SHA}、{SHA}', f'历史提交 {SHA}', f'[甲](/a)对应 `{SHA}`',
                     f'上一版本 {SHA}', f'历史提交为 {SHA}', f'甲对应 {SHA}',
                     f'历史候选提交 {SHA}', f'上一版候选 {SHA}', f'previous candidate {SHA}',
                     f'候选 {SHA}\n历史提交 {SHA}', f'历史提交 {SHA}\n候选 {SHA}',
                     f'{SHA} {SHA}', f'**{SHA}**\n\n_{SHA}_', f'{SHA}\n{SHA}\n{SHA}',
                     f'{SHA}\n<!-- {SHA} -->', f'{SHA} [来源](/a "{SHA}")',
                     f'{SHA} {SHA[:20]}**{SHA[20:]}**'):
            with self.subTest(body=body):
                self.card['description'] = 'v1.2.3\n' + body
                tick, send, _ = self.channel()
                tick({})
                self.queries.clear()
                gap = self.assert_gap(self.probe())
                self.assertEqual(gap['checks']['stage'], 'locator')
                self.assertEqual(self.queries, [])
                self.assertEqual(tick(valid), 0)
                send.assert_not_called()

    def test_repeated_candidate_in_structured_release_is_not_unique(self):
        for event in ('push', 'workflow_dispatch'):
            if event == 'workflow_dispatch':
                self.dispatch()
            tag = self.release['tag']
            with self.subTest(event=event):
                self.card.update(description=f'{tag} {SHA}\n历史提交 {SHA}')
                with self.assertRaises(verify.Unverified):
                    self.preview()
                self.card.update(description=(tag + ' ' + SHA).ljust(2000) + SHA)
                self.assertEqual(self.preview()['count'], 1)

    def test_only_a_complete_current_candidate_uses_the_single_commit_path(self):
        self.without_pr()
        for text in (f'v1.2.3 {SHA}', f'{SHA}\nv1.2.3', f'v1.2.3\n候选提交：`{SHA}`',
                     f'v1.2.3 候选提交 {SHA}', f'候选提交 {SHA}\r\nv1.2.3', f'v1.2.3 `{SHA}`。',
                     f'候选提交 v1.2.3\n{SHA}', f'__v1.2.3__，候选 _{SHA}_。',
                     f'v1.2.3 本次候选 {SHA}', f'v1.2.3\nCurrent candidate: {SHA}',
                     f'v1.2.3\nCandidate SHA = {SHA}', f'v1.2.3\n候选 [核对](/entry) `{SHA}`'):
            with self.subTest(text=text), patch.dict(self.card, description=text):
                tick, send, _ = self.channel()
                result, records = self.probe()
                self.assertEqual(result.get('candidate'), SHA)
                self.assertEqual([tick({}), tick(records), tick(records)], [0, 1, 0])
                send.assert_called_once()

    def test_inline_links_preserve_adjacent_text_and_following_lines(self):
        self.without_pr()
        b, c = 'b' * 40, 'c' * 40
        for body in (
                f'组织发布 v1.2.3。\n\n[甲](https://example.invalid/a)对应 `{b}`，'
                f'下一条是[乙](https://example.invalid/b)对应的 `{c}`。',
                f'组织发布 v1.2.3。\n[甲](mention://issue/a) 已合入 `{b}`，[乙](mention://issue/b) 已合入 `{c}`。',
                f'组织发布 v1.2.3。\n[甲](/a)`{b}`，[乙](/b)`{c}`。',
                f'组织发布 v1.2.3。\n[甲](/a "说明")（`{b}`）和[乙](/b)（`{c}`）。',
                f'[详情](https://example.invalid/a_(b) "说明 (一)") v1.2.3\n候选 `{SHA}`',
                f'v1.2.3 [详情](/a)\n候选 [核对](/b) `{SHA}` [说明](/c)'):
            with self.subTest(body=body), patch.dict(self.card, description=body, description_revision=4):
                tick, send, _ = self.channel()
                tick({})
                result, records = self.probe()
                self.assertEqual(result, dict(preview=True, entry=ENTRY, candidate=SHA, count=1))
                self.assertEqual([tick(records), tick(records)], [1, 0])
                send.assert_called_once()

    def test_instructions_and_candidate_claims_are_independent_of_wrapping(self):
        self.without_pr()
        self.card.update(description_revision=4)
        b, c = 'b' * 40, 'c' * 40
        pair = f'[甲](/a)对应 `{b}`，下一条是[乙](/b)对应的 `{c}`'
        self.card.update(description='组织发布 v1.2.3。\n' + pair + '。')
        valid = self.probe()[1]
        for wrap in ('', ' ', '\n', '\r\n', '\n\n'):
            for tail, expected in (('。实现席先复核远端和新增差异。', 1),
                                   ('，其中后者为当前候选', 0), ('。前者是本次发行的唯一提交。', 0),
                                   ('。以第二个提交作为最终候选。', 0), ('。当前候选为后者。', 0)):
                with self.subTest(wrap=wrap, tail=tail):
                    self.card['description'] = '组织发布 v1.2.3。\n' + pair + tail[0] + wrap + tail[1:]
                    tick, send, _ = self.channel()
                    tick({})
                    preview, records = self.probe()
                    if expected:
                        self.assertEqual(preview['entry'], ENTRY)
                        self.assertEqual([tick(records), tick(records)], [1, 0])
                    else:
                        self.assert_gap((preview, records))
                        self.assertEqual(tick(valid), 0)
                    self.assertEqual(send.call_count, expected)

    def test_history_never_overrides_a_candidate_on_either_side(self):
        self.without_pr()
        self.card.update(description_revision=4)
        b, c = 'b' * 40, 'c' * 40
        history = f'历史提交 {b}、{c}'
        self.card.update(description='组织发布 v1.2.3。\n\n' + history)
        records = self.probe()[1]
        self.assertEqual(records['card']['run']['tag_commit'], SHA)
        for body in (
                f'v1.2.3 本次唯一候选 {b}', f'v1.2.3 本次唯一候选 {b}\n\n上一版本 {c}',
                f'v1.2.3\n发行版唯一提交对应 {b}', f'v1.2.3\n发行版唯一提交对应 {b}，上一版本对应 {c}',
                f'v1.2.3\n发行版唯一提交对应 [甲](/a) {b}，上一版本对应 [乙](/b) {c}',
                f'v1.2.3\n甲对应 `{b}`，下一条是乙对应的 `{c}`。',
                f'v1.2.3\n[甲](/a)对应 {b}，[甲](/a)对应 {c}',
                f'v1.2.3\n[甲](/a)对应 {b}，[乙](/b)对应 {c}。\n其中后\n者为当**前候选**。',
                f'v1.2.3\n[甲](/a)对应 {b}，[乙](/b)对应 {c}。当前候选是[甲](/a)。',
                f'v1.2.3\n[甲](/a)对应 {b}，[乙](/b)对应 {c}。\n当前候选是乙。',
                f'v1.2.3\n[甲](/a)对应 {b}，[乙](/b)对应 {c}。\n后一个为本次发布目标。',
                f'v1.2.3\n非历史提交 {b}、{c}', f'v1.2.3\n历史 {b} {c}\n{b}',
                f'v1.2.3\n历史提交 {b}、{c}。\n[丙](/c)对应 {"d"*40}，[丁](/d)对应 {"e"*40}',
                f'v1.2.3\n\n上一版本 {c}\n\n本次唯一候选 `{b}`',
                f'v1.2.3\n本次唯一候选 {b}\n{history}', f'v1.2.3\n{history}\n**当前** {c}',
                f'v1.2.3\n历史 {c}，本次候选 {b}', f'v1.2.3 {b} {c}', f'v1.2.3\n{b}\n{c}',
                f'v1.2.3\n[本次候选](/a)对应 {b}，[旧版](/b)对应 {c}',
                f'v1.2.3\n本次**唯一候选** [甲](/a) {b}，[乙](/b) {c}',
                f'v1.2.3\n[甲](/a "历史提交") {b} {c}',
                f'v1.2.3\n[甲](/a)对应 {b}，[乙](/b)对应 {c}，其中后者为当前候选',
                f'v1.2.3\n[甲](/a)对应 {b}，[乙](/b)对应 {c}，{b}'):
            with self.subTest(body=body), patch.dict(self.card, description=body):
                tick, send, _ = self.channel()
                tick({})
                result = self.assert_gap(self.probe())
                self.assertIn('git.release.authorization', result['recovery'])
                self.assertEqual(tick(records), 0)
                send.assert_not_called()

    def test_full_card_transformations_preserve_evidence_boundaries(self):
        self.without_pr()
        body = release_body()
        self.card.update(description=body, description_revision=4)
        valid = self.probe()[1]
        row = body.splitlines()[11]
        for pos in (19, 114, 117, 159, 166, 260, 264, 306, 307, 417):
            with self.subTest(wrap=pos):
                self.card['description'] = body.replace(row, row[:pos] + '\n' + row[pos:])
                tick, send, _ = self.channel()
                tick({})
                preview, records = self.probe()
                self.assertEqual(preview.get('entry'), ENTRY)
                self.assertEqual([tick(records), tick(records)], [1, 0])
                send.assert_called_once()
        claim = '其中后者为当前候选'
        for pos in range(len(claim) + 1):
            with self.subTest(conflict=pos):
                altered = row[:307] + claim[:pos] + '\n' + claim[pos:] + '。' + row[307:]
                self.card['description'] = body.replace(row, altered)
                tick, send, _ = self.channel()
                tick({})
                self.queries.clear()
                result = self.assert_gap(self.probe())
                self.assertEqual(result['checks']['candidate_context'], 'unresolved')
                self.assertEqual(self.queries, [])
                self.assertEqual(tick(valid), 0)
                send.assert_not_called()

    def test_full_card_cannot_supply_identity_or_override_an_attempt(self):
        self.without_pr()
        self.card.update(description=release_body(), description_revision=4)
        for obj, change, stage in (
                (self.resource, dict(resource_ref={}), 'locator'),
                (self.profile, dict(github_noreply_email=None), 'identity'),
                (self.responses['/user'], dict(id=74), 'identity'),
                (self.run, dict(run_attempt=3), 'github'),
                (self.workflow, dict(id=1234), 'github')):
            with self.subTest(stage=stage, change=change), patch.dict(obj, change):
                result = self.assert_gap(self.probe())
                self.assertEqual(result['checks']['stage'], stage)
        for change in (dict(current_user_can_approve=False), dict(reviewers=[])):
            with self.subTest(change=change), patch.dict(self.pending, change):
                result, records = self.probe()
                self.assertEqual((result['state'], records), ('inactive', {}))

    def test_history_rechecks_annotated_tag_and_detects_tag_move(self):
        self.without_pr()
        self.card.update(description='正式版本 v1.2.3\n历史 ' + 'bc' * 20 + ' ' + 'de' * 20)
        ref = REF.replace('v1.0', 'v1.2.3')
        self.responses[ref]['object'] = dict(type='tag', sha='11' * 20)
        self.responses[TAG]['tag'] = 'v1.2.3'
        self.assertEqual(self.probe()[0]['entry'], ENTRY)
        original = self.get

        def moved(endpoint):
            if endpoint == PENDING:
                self.responses[TAG]['object']['sha'] = 'bc' * 20
            return original(endpoint)

        self.get = moved
        self.assert_gap(self.probe())

    def test_hidden_markup_never_provides_release_evidence_on_either_side(self):
        self.without_pr()
        tick, send, _ = self.channel()
        tick({})
        valid = self.probe()[1]
        self.queries.clear()
        text = ' v1.2.3 ' + SHA + ' '
        for body in (f'<span title="{text}">占位</span>', f"<span\ntitle='>{text}'>占位</span>",
                     f'[ref]: /url "{text}"', f'[ref]: /url\n  "{text}"', f'[链接](/url "{text}")',
                     f'[链接](/a "(附注) {text}")', f'[链接](/a\n  "说明\n{text}")',
                     f'[甲](/a) [乙](/b \'{text}\')', f'[甲](/a)\n[乙]: /b\n  "{text}"',
                     f'[甲](/a) v1.2.3 [乙](/b "{SHA}")', f'[{text}](/a)',
                     f'[甲](https://example.invalid/v1.2.3/{SHA})后文',
                     f'[ref]: https://example.invalid\n  (说明\n{text})', f'<!--{text}-->',
                     f'<span hidden>{text}</span>', f'<script>{text}</script>'):
            with self.subTest(body=body), patch.dict(self.card, description=body):
                self.assert_gap(self.probe())
                self.assertEqual(tick(valid), 0)
        self.assertEqual(self.queries, [])
        send.assert_not_called()

    def test_unseen_lower_attempt_cannot_return_after_an_inactive_snapshot(self):
        self.without_pr()
        old = self.probe()[1]
        self.run.update(run_attempt=3)
        self.rows.update(workflow_runs=[self.run])
        new = self.probe()[1]
        self.responses[PENDING] = []
        inactive, empty = self.probe()
        self.assertEqual(inactive['state'], 'inactive')
        tick, send, _ = self.channel()
        tick({})
        self.assertEqual([tick(new), tick(empty), tick(old)], [1, 0, 0])
        send.assert_called_once()
        self.assertIn('/attempts/3', send.call_args.args[1]['rich_message']['markdown'])
        # 新尝试只在基线出现也要持久保留。回放旧尝试不能撤掉未发送的新请求。
        tick, send, _ = self.channel()
        self.assertEqual([tick(new), tick(old), tick(new), tick(old)], [0, 0, 1, 0])
        send.assert_called_once()

    def test_failure_fences_stale_data_but_allows_fresh_same_revision(self):
        self.without_pr()
        old = self.probe()[1]
        self.responses.pop(PENDING)
        failure = self.probe()
        self.assert_gap(failure)
        marker = failure[1]
        self.responses[PENDING] = [self.pending]
        fresh = self.probe()[1]
        self.assertEqual(old['card']['request_id'], fresh['card']['request_id'])
        self.assertEqual(old['card']['revision'], fresh['card']['revision'])
        tick, send, state = self.channel()
        self.assertEqual([tick(old), tick(marker), tick(marker), tick(old)], [0, 0, 0, 0])
        self.assertEqual(json.loads(state.read_text())['active_requests'], {})
        self.assertEqual([tick(fresh), tick(self.probe()[1])], [1, 0])
        send.assert_called_once()
        # 暂时故障后明确撤回，禁止同版重新发起。
        tick, send, _ = self.channel()
        self.assertEqual([tick(old), tick(marker), tick({}), tick(fresh)], [0, 0, 0, 0])
        send.assert_not_called()
        # 已成功的投递不能因接入恢复而重发。
        tick, send, _ = self.channel()
        self.assertEqual([tick({}), tick(old), tick(marker), tick(fresh)], [0, 1, 0, 0])
        send.assert_called_once()

    def test_no_pr_rechecks_identity_repository_and_current_workflow(self):
        self.without_pr()
        for obj, change in (
                (self.workflow, dict(id=99)), (self.workflow, dict(state='disabled_manually')),
                (self.workflow, dict(path='.github/workflows/private.yml')), (self.repo, dict(id=91)),
                (self.repo, dict(full_name='fake/demo')), (self.repo, dict(archived=True)),
                (self.rows, dict(total_count=2)), (self.run, dict(run_attempt=True)),
                (self.responses[LIST], dict(workflow_runs=[dict(self.run, event='push')])),
                (self.responses[REF.replace('v1.0', 'v1.2.3')], dict(object=dict(type='commit', sha='b' * 40))),
                (self.binding, dict(github_user_id=74)), (self.binding, dict(decision_owner_id='other')),
                (self.profile, dict(github_noreply_email=None)), (self.responses['/user'], dict(id=74)),
                (self.pending, dict(current_user_can_approve=1)),
                (self.card, dict(blocked_count=1)), (self.done, dict(status='cancelled'))):
            with self.subTest(change=change), patch.dict(obj, change):
                result = self.assert_gap(self.probe())
                self.assertEqual((result['owner'], result['scope']), ('运维', 'card'))
        with patch.object(verify.time, 'time', return_value=4102444800):
            self.assert_gap(self.probe())

    def test_known_non_actions_are_distinct_from_access_faults(self):
        self.without_pr()
        for obj, change in (
                (self.rows, dict(total_count=0, workflow_runs=[])),
                (self.pending, dict(current_user_can_approve=False)),
                (self.pending, dict(reviewers=[dict(type='User', reviewer=dict(id=74))])),
                (self.pending, dict(reviewers=[dict(type='Team', reviewer=dict(id=73))])),
                (self.card, dict(status='in_review')), (self.responses, {PENDING: []})):
            with self.subTest(change=change), patch.dict(obj, change):
                result, records = self.probe()
                self.assertEqual((result['state'], records), ('inactive', {}))
                self.assertNotIn('entry', result)
                self.assertNotIn('owner', result)
        with patch.dict(self.profile, github_login=None), patch.dict(self.responses, {PENDING: []}):
            result, _ = self.probe()
            self.assertEqual((result['state'], result['checks']['stage']), ('unverified', 'identity'))

    def test_no_pr_race_rejects_replacement_before_preview(self):
        self.without_pr()
        original = self.get

        def replace(endpoint):
            data = original(endpoint)
            if endpoint == PENDING:
                self.run.update(run_attempt=3)
                self.rows.update(workflow_runs=[self.run])
            return data

        self.get = replace
        result = self.assert_gap(self.probe())
        self.assertIn('变化', result['reason'])

    def test_access_check_never_reads_a_card_or_logs_private_fields(self):
        with patch.dict(self.profile, github_login=None):
            result = verify.access(self.read, self.get)
            self.assertEqual(result['state'], 'unverified')
            self.assertEqual(self.queries, [])
        self.assertEqual(verify.access(self.read, self.get)['state'], 'identity_verified')
        self.assertEqual(self.queries, ['/user'])
        result = verify.access(self.read, Mock(side_effect=RuntimeError('private error')))
        self.assertEqual(result['state'], 'unverified')
        self.assertNotIn('private', str(result))
        self.assertNotIn('Demo', str(result))

    def test_manual_requires_unique_public_environment_and_stable_workflow(self):
        rows = self.dispatch()
        for obj, change in (
                (rows, dict(total_count=2, workflow_runs=[self.run, dict(self.run, id=48)])),
                (self.run, dict(workflow_id=33)), (self.run, dict(run_attempt=4)),
                (self.run, dict(path='.github/workflows/prepare.yml')), (self.run, dict(event='push')),
                (self.pending, dict(environment=dict(id=17, name='release-internal'))),
                (self.release, dict(release_environment='release-internal')),
                (self.pending, dict(current_user_can_approve=False)), (self.responses, {PENDING: []})):
            with self.subTest(change=change), patch.dict(obj, change), self.assertRaises(verify.Unverified):
                self.preview()

    def check_angle_conflicts_and_offscreen_identifiers(self):
        tag = self.release['tag']
        other = 'fe22' * 10
        for extra in ('v**2.4.91**', other[:8] + '**' + other[8:] + '**'):
            for angled in ('<' + extra + '>', '&lt;' + extra + '&gt;'):
                with self.subTest(angled=angled), patch.dict(self.card, description=tag + ' ' + SHA + ' 当前 ' + angled):
                    with self.assertRaises(verify.Unverified):
                        self.preview()
        edge = tag.ljust(1959) + SHA + '.'
        for outside in (other, 'v2.4.91'):
            with self.subTest(outside=outside), patch.dict(self.card, description=edge + outside):
                self.assertEqual(self.preview()['count'], 1)

    def test_native_merged_pr_can_locate_but_cannot_authorize_promotion(self):
        self.dispatch()
        self.responses[REF.replace('v1.0', 'v1.2.30')] = dict(ref='refs/tags/v1.2.30', object=dict(type='commit', sha=SHA))
        link = dict(provider='github', workspace_id='ws', state='merged', repo_owner='sample',
                    repo_name='demo', number=31, snapshot_available=True, snapshot_stale=False)
        pr = dict(number=31, merged=True, merge_commit_sha=SHA, base=dict(ref='main', repo=dict(full_name=REPO, id=89)))
        self.responses['/repos/sample/demo/pulls/31'] = pr
        original = self.read

        def read(*args):
            if args[:2] == ('issue', 'pull-requests'):
                return {'pull_requests': [link]}
            data = original(*args)
            if args == ('issue', 'get', 'card'):
                data['metadata'] = {'kit_external_wait': '{}'}
            return data

        self.read = read
        self.assertEqual(self.preview()['count'], 1)
        self.check_angle_conflicts_and_offscreen_identifiers()
        competing = dict(self.run, id=48, event='push', path='.github/workflows/publish.yml')
        with patch.dict(self.responses[LIST], workflow_runs=[competing]), self.assertRaisesRegex(verify.Unverified, '唯一'):
            self.preview()
        for obj, change in (
                (link, dict(snapshot_stale=True)), (link, dict(workspace_id='foreign')),
                (self.card, dict(description='历史 v1.2.3 ' + SHA + ' 当前 v1.2.4 ' + 'ab' * 20)),
                (self.card, dict(description='v1.2.3 ' + SHA + ' 当前 ' + 'ab' * 20 + '.')),
                (self.card, dict(description='历史 v1.2.3 当前 v1.2.4 ' + SHA)),
                (self.card, dict(description='v1.2.3 ' + SHA + ' 当前 __v1.2.4__')),
                (self.card, dict(description='v1.2.3 ' + SHA + ' 当前 __' + 'ab' * 20 + '__。')),
                (self.card, dict(description='v1.2.3 ' + SHA + ' 当前 v**8.2.1**。')),
                (self.card, dict(description='v1.2.3 ' + SHA + ' 当前 abababab**' + 'ab' * 16 + '**')),
                (self.card, dict(description=SHA.ljust(1994) + 'v1.2.30')),
                (self.card, dict(description='v1.2.3'.ljust(1960) + SHA + 'f')),
                (pr, dict(merged=False)), (pr, dict(merge_commit_sha='ab' * 20)),
                (pr['base']['repo'], dict(id=90)), (self.card, dict(description='v1.2.30 ' + SHA)),
                (self.responses, {PENDING: []}), (self.profile, dict(github_login=None))):
            with self.subTest(change=change), patch.dict(obj, change), self.assertRaises(verify.Unverified):
                self.preview()

    def test_cross_project_requires_visible_same_workflow_and_confirmed_reverse_relation(self):
        self.card['blocked_by'] = [self.history]
        self.done.update(project_id='other')
        self.view['query']['projectFilters'].append('other')
        projects = [dict(id=p, workflow_id='engineering', workspace_id='ws', archived_at=None)
                    for p in ('project', 'other')]
        original = self.read
        self.read = lambda *a: deepcopy(projects) if a == ('project', 'list') else original(*a)
        self.dispatch()
        self.assertEqual(self.preview()['count'], 1)
        for obj, change in (
                (projects[1], dict(id='unknown')), (projects[1], dict(workspace_id='foreign')),
                (projects[0], dict(workflow_id='another')), (projects[1], dict(workflow_id='  ')), (projects[1], dict(archived_at='2026-10-01')),
                (self.view['query'], dict(projectFilters=['project'])), (self.done, dict(status='cancelled')),
                (self.done, dict(blocking=[])), (self.card, dict(blocked_count=1))):
            with self.subTest(change=change), patch.dict(obj, change), self.assertRaisesRegex(verify.Unverified, '前置'):
                self.preview()

    def test_higher_revision_during_initial_delivery_fences_all_older_rereads(self):
        original = self.read
        for event in ('push', 'workflow_dispatch'):
            if event == 'workflow_dispatch':
                self.dispatch()
            for status in ('in_progress', 'done', 'blocked'):
                versions = iter([7, 8, 7, 7])

                def read(*args):
                    data = original(*args)
                    if args == ('issue', 'get', 'card'):
                        data['revision'] = next(versions)
                        if data['revision'] == 8:
                            data.update(status=status, description='候选已撤回')
                    return data

                self.read = read
                with self.subTest(event=event, status=status), self.assertRaises(verify.Unverified):
                    self.preview()

    def test_candidate_conflict_and_punctuation_for_both_events(self):
        for event in ('push', 'workflow_dispatch'):
            if event == 'workflow_dispatch':
                self.dispatch()
            tag = self.release['tag']
            self.card.update(description=tag + '. 候选 ' + SHA + '.')
            self.assertEqual(self.preview()['count'], 1)
            for extra in ('历史 ' + 'b2' * 20, '当前 ' + 'b2' * 20 + '.', '版本 v2.1.0.',
                          '当前 __' + 'b2' * 20 + '__。', '版本 __v2.1.0__', '版本 v2.1.0-rc.1+demo',
                          'v**8.2.1**', 'v[8.2.1](https://example.invalid/)', 'v8.2.&#49;',
                          'b2' * 4 + '**' + 'b2' * 16 + '**', 'b2' * 4 + '`' + 'b2' * 16 + '`'):
                with self.subTest(event=event, extra=extra), patch.dict(self.card, description=tag + ' ' + SHA + ' ' + extra):
                    with self.assertRaises(verify.Unverified):
                        self.preview()

    def test_right_boundary_of_first_screen_cannot_create_release_evidence(self):
        for event in ('push', 'workflow_dispatch'):
            if event == 'workflow_dispatch':
                self.dispatch()
            self.check_angle_conflicts_and_offscreen_identifiers()
            tag = self.release['tag']
            edge = SHA.ljust(2000 - len(tag)) + tag
            for description in (edge + '1', edge + '-rc.1', edge + '.3', edge + '**1**',
                                SHA.rjust(2000) + 'f', SHA.rjust(2001), SHA.rjust(2041)):
                with self.subTest(event=event, suffix=description[1995:]), self.assertRaises(verify.Unverified):
                    self.card['description'] = description
                    self.preview()
            for description in (edge + '。', SHA.rjust(2000) + '. ', SHA.ljust(2000) + 'v9.8.7'):
                self.card['description'] = description
                self.assertEqual(self.preview()['count'], 1)

    def test_markdown_emphasis_preserves_only_complete_candidates(self):
        self.dispatch()
        self.card.update(description='__v1.2.3__，候选 _' + SHA + '_。')
        self.assertEqual(self.preview()['count'], 1)
        for candidate in ('prefix_' + SHA, SHA + '_suffix', SHA + 'a', SHA[:20] + '__' + SHA[20:],
                          SHA[:8] + '**' + SHA[8:] + '**'):
            with self.subTest(candidate=candidate), self.assertRaises(verify.Unverified):
                self.card.update(description='v1.2.3 ' + candidate)
                self.preview()

    def test_push_workflow_need_not_use_the_manual_release_path(self):
        self.run.update(path='.github/workflows/publish.yml', workflow_id=52)
        self.responses[LIST]['workflow_runs'] = [deepcopy(self.run)]
        self.assertEqual(self.preview()['count'], 1)
        for invalid in (' ', 0, True, None):
            with self.subTest(invalid=invalid), self.assertRaises(verify.Unverified):
                self.run.update(workflow_id=invalid)
                self.responses[LIST]['workflow_runs'] = [deepcopy(self.run)]
                self.preview()

    def test_public_environment_also_accepts_unique_push_but_not_two_matching_runs(self):
        rows = self.dispatch()
        pushed = dict(self.run, event='push', id=48, display_title='发布标签')
        self.responses[LIST] = dict(total_count=1, workflow_runs=[pushed])
        with self.assertRaisesRegex(verify.Unverified, '唯一'):
            self.preview()
        rows.update(total_count=0, workflow_runs=[])
        self.run.update(event='push', display_title='发布标签')
        pushed.update(id=47)
        self.assertEqual(self.preview()['count'], 1)

    def test_reopened_dependency_and_retracted_summary_remain_invalid_on_rollback(self):
        original = self.read
        self.card.update(blocked_by=[self.history])
        for event in ('push', 'workflow_dispatch'):
            if event == 'workflow_dispatch':
                self.dispatch()
            for kind in ('dependency', 'summary'):
                seen = []

                def read(*args):
                    row = original(*args)
                    seen.append(args)
                    if kind == 'dependency' and args == ('issue', 'get', 'dep') and seen.count(args) == 2:
                        row.update(status='in_progress', status_category='started', revision=5)
                    if kind == 'summary' and '--thread' in args and seen.count(args) == 1:
                        row[0].update(revision=3, content='已撤回')
                    return row

                self.read = read
                with self.subTest(event=event, kind=kind), self.assertRaises(verify.Unverified):
                    self.preview()

    def test_scope_and_release_must_match_before_any_external_lookup(self):
        for obj, change in (
                (self.view, dict(owner_id='other')), (self.view, dict(visibility='workspace')),
                (self.release, dict(issue_id='other')), (self.release, dict(tag='../main')),
                (self.release, dict(repository='other/demo')), (self.card, dict(status='in_review')),
                (self.card, dict(status='done')), (self.card, dict(blocked_count=1)),
                (self.resource, dict(resource_ref={'url': 'https://github.com/sample/other'}))):
            with self.subTest(change=change), patch.dict(obj, change), self.assertRaises(verify.Unverified):
                self.preview()
        self.assertEqual(self.queries, [])

    def test_pin_label_and_approved_claim_cannot_create_a_request(self):
        self.card.update(labels=['需本人审核'], pinned_comments=[dict(author_type='member', author_id='owner',
                                                              content='kit-deployment-v1\n{}')])
        self.release.update(decision='approved')
        self.responses[PENDING] = []
        with self.assertRaisesRegex(verify.Unverified, '撤回'):
            self.preview()

    def test_audit_without_cross_account_binding_never_returns_an_action(self):
        for change in (dict(github_login=None), dict(github_noreply_email=None, git_email=self.profile['github_noreply_email']),
                       dict(github_noreply_email='74+Demo@users.noreply.github.com'),
                       dict(github_noreply_email='73+someone@users.noreply.github.com')):
            checks = {}
            with self.subTest(change=change), patch.dict(self.profile, change), tempfile.TemporaryDirectory() as tmp:
                with self.assertRaisesRegex(verify.Unverified, '身份未核实'):
                    verify.preview(self.read, self.get, 'ws', 'view', 'card', Path(tmp), checks)
                self.assertTrue(checks['named_user'] and checks['can_approve'] and checks['waiting_run'])
                self.assertFalse(checks['same_user'])
                self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_only_confirmed_done_history_can_pass_both_checks(self):
        self.card.update(blocked_by=[self.history])
        self.assertEqual(self.preview()['count'], 1)
        for obj, change in (
                (self.history, dict(closed=False)), (self.history, dict(status='cancelled')),
                (self.history, dict(status='blocked')), (self.history, dict(closed=1)),
                (self.done, dict(status_category='cancelled')), (self.done, dict(project_id='other')),
                (self.done, dict(workspace_id=None)), (self.done, dict(blocking=[])),
                (self.done, dict(duplicate_of='another')), (self.done, dict(revision=None)),
                (self.card, dict(blocked_count=1)), (self.card, dict(blocked_by=None))):
            with self.subTest(change=change), patch.dict(obj, change), self.assertRaisesRegex(verify.Unverified, '前置'):
                self.preview()

    def test_tag_and_run_selection_are_fail_closed(self):
        for endpoint, change in (
                (REF, dict(ref='refs/tags/v2.0')), (TAG, dict(tag='v2.0')),
                (TAG, dict(object=dict(type='commit', sha='b2' * 20))),
                (LIST, dict(total_count=0, workflow_runs=[])), (LIST, dict(total_count=2)),
                (LIST, dict(total_count=2, workflow_runs=[self.run, self.run])),
                (LIST, dict(workflow_runs=[dict(self.run, head_branch='other')]))):
            with self.subTest(change=change), patch.dict(self.responses[endpoint], change), self.assertRaises(verify.Unverified):
                self.preview()

    def test_evidence_expires_even_if_the_run_was_waiting(self):
        with patch.object(verify.time, 'time', return_value=4102444800), self.assertRaisesRegex(verify.Unverified, '过期'):
            self.preview()

    def test_live_checks_are_required_even_with_a_matching_release(self):
        for obj, change in (
                (self.responses['/user'], dict(login='other')), (self.responses['/user'], dict(id=74)),
                (self.run, dict(run_attempt=3)), (self.run, dict(head_sha='b2' * 20)),
                (self.run, dict(status='in_progress')), (self.run, dict(status='completed', conclusion='success')),
                (self.run, dict(head_repository=dict(id=23, full_name='fork/demo'))),
                (self.responses, {PENDING: []}), (self.responses, {PENDING: [self.pending, self.pending]}),
                (self.pending, dict(current_user_can_approve=False)), (self.pending, dict(current_user_can_approve=1)),
                (self.pending, dict(environment=dict(id=0, name='release'))),
                (self.pending, dict(environment=dict(id=17, name='staging'))),
                (self.pending, dict(reviewers=[dict(type='Team', reviewer=dict(id=73))])),
                (self.pending, dict(reviewers=[dict(type='User', reviewer=dict(id=74))])),
                (self.summary, dict(reply_count=1)), (self.summary, dict(author_id='other')),
                (self.card, dict(description='候选已替换'))):
            with self.subTest(change=change), patch.dict(obj, change), self.assertRaises(verify.Unverified):
                self.preview()

    def test_rerun_or_environment_replacement_during_capture_is_not_the_same_request(self):
        original = self.get
        for obj, change in ((self.run, dict(run_attempt=3)), (self.pending, dict(environment=dict(id=18, name='release')))):
            def replace(endpoint):
                data = original(endpoint)
                if endpoint == PENDING:
                    obj.update(change)
                    self.responses[LIST]['workflow_runs'] = [deepcopy(self.run)]
                return data

            with self.subTest(change=change), patch.dict(obj, {}), patch.dict(self.responses[LIST], {}):
                self.get = replace
                with self.assertRaisesRegex(verify.Unverified, '请求已变化'):
                    self.preview()

    def test_withdrawal_during_preview_invalidates_the_earlier_response(self):
        original = self.get

        def withdraw(endpoint):
            data = original(endpoint)
            if endpoint == PENDING:
                self.responses[PENDING] = []
            return data

        self.get = withdraw
        with self.assertRaisesRegex(verify.Unverified, '撤回'):
            self.preview()

    def test_missing_isolated_identity_never_falls_back_to_personal_login(self):
        with patch.dict(verify.os.environ, {}, clear=True), self.assertRaises(verify.Unverified):
            verify.github('/user')

    def test_cli_uses_only_get_and_private_scratch_with_no_live_destination(self):
        import sys
        from uuid import UUID

        view, issue = str(UUID(int=1)), str(UUID(int=2))
        self.view['id'] = view
        self.card['id'] = self.release['issue_id'] = issue
        requested = []

        def platform(command, **kwargs):
            self.assertNotIn('FEIPI_GITHUB_PREVIEW_TOKEN', kwargs['env'])
            self.assertEqual(command[0], '/isolated/client')
            self.assertEqual(command[-2:], ['--output', 'json'])
            args = ['view' if word == view else 'card' if word == issue else word for word in command[1:-2]]
            return Mock(returncode=0, stdout=json.dumps(self.read(*args)))

        def connection(host, timeout):
            self.assertEqual(host, 'api.github.com')
            conn = Mock()

            def request(method, endpoint, headers):
                self.assertEqual(method, 'GET')
                self.assertIn('Authorization', headers)
                requested.append(endpoint)
                reply = io.BytesIO(json.dumps(self.responses[endpoint]).encode())
                reply.status = 200
                conn.getresponse.return_value = reply

            conn.request.side_effect = request
            return conn

        with tempfile.TemporaryDirectory() as root:
            env = dict(FEIPI_TMP_ROOT=root, MULTICA_WORKSPACE_ID='ws', MULTICA_AGENT_ID='agent',
                       MULTICA_CLI_PATH='/isolated/client',
                       FEIPI_GITHUB_PREVIEW_TOKEN='fixture')
            with (patch.dict(verify.os.environ, env, clear=True),
                  patch.object(sys, 'argv', ['preview', '--view', view, '--issue', issue]),
                  patch.object(verify.subprocess, 'run', side_effect=platform),
                  patch.object(verify.http.client, 'HTTPSConnection', side_effect=connection),
                  patch('builtins.print') as output):
                self.assertEqual(verify.main(), 0)
                self.assertEqual(json.loads(output.call_args.args[0]),
                                 dict(preview=True, entry=ENTRY, candidate=SHA, count=1))
                self.assertNotIn('fixture', str(output.call_args))
            self.assertEqual(requested, ['/user', REF, TAG, LIST, RUN, PENDING] * 2)
            self.assertEqual(list(Path(root).iterdir()), [])


if __name__ == '__main__':
    unittest.main()
