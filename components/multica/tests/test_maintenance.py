"""合成工单、原生 CLI 替身及离线竞争测试。不依赖本机项目或登录态。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'components/multica/runtime'))
from lib.cli import CommandError
from lib.maintenance import maintenance, scan, scope
from lib.maintenance_recovery import DECISIONS, binding, changed, evaluate, outcome
from lib.maintenance_release import (CASES, STATES, definition, execute, gate, preview,
                                     validate_flow, verify_checkout)
from lib.workflow import workflow_marker


def uid():
    return str(uuid4())


class Recovery(unittest.TestCase):
    def setUp(self):
        self.lead = uid()
        self.card = dict(workspace_id=uid(), project_id=uid(), id=uid(), revision=3,
                         status='in_progress', assignee_type='agent', assignee_id=self.lead,
                         blocked_count=0)
        self.run = dict(id=uid(), issue_id=self.card['id'], workspace_id=self.card['workspace_id'],
                        status='running', agent_id=self.lead)
        self.request = uid()
        self.record = dict(binding=binding(self.card, self.lead), authorized=True, authority=self.request,
                           decider=uid(),
                           version='v3', scope='implement', automatic=True, risk='low', independent=False,
                           retry_pending=False, human_stop=False, gates_passed=True, verified=True,
                           artifact='sample', checks=['ok'])
        self.record['origins'] = [self.origin('authorize')]
        self.sources = [self.original('authorize', 'implement', 'proposal')]

    def original(self, action, *scopes, ref=None, content='合成请求'):
        return dict(ref=ref or self.request, author_type='member', author_id=self.record['decider'],
                    revision=1, mode='quote', sha256=DECISIONS['digest'](content),
                    decisions=[dict(action=action, scope=s, version='v3', artifact='sample') for s in scopes])

    def origin(self, action, **extra):
        return {**dict(action=action, kind='user', scope=self.record['scope'], version='v3',
                       ref=self.request, revision=1, quote='合成请求', current=True, direct=True, verified=True), **extra}

    def step(self, status):
        self.card['status'] = status
        self.record['binding'] = binding(self.card, self.lead)

    def evaluate(self, active=True, now=40, extra=(), wakes=()):
        return evaluate(self.card, self.lead, ([self.run] if active else []) + list(extra),
                        wakes, self.record, now, self.run['id'] if active else None, sources=self.sources)

    def test_single_owner_and_delivery(self):
        self.step('todo')
        self.assertEqual(self.evaluate(False)['reason'], 'missing_takeover')
        self.assertEqual(self.evaluate()['target'], 'in_progress')
        self.step('in_progress')
        self.assertEqual(self.evaluate()['target'], 'in_review')
        self.assertEqual(self.evaluate(False)['reason'], 'delivered_stalled')
        self.record['verified'] = False
        self.assertEqual(self.evaluate(False)['reason'], 'interrupted')
        self.assertIsNone(self.evaluate()['target'])

    def test_human_and_independent_gates(self):
        for field, value in [('independent', True), ('automatic', False), ('risk', 'high'),
                             ('gates_passed', False)]:
            with patch.dict(self.record, {field: value}):
                self.assertEqual(self.evaluate()['target'], 'in_review')
        self.record.update(scope='proposal', human_stop=True)
        self.record['origins'] = [self.origin('authorize'), self.origin('review', kind='suggestion')]
        self.assertEqual(self.evaluate()['target'], 'in_review')
        for change in [dict(kind='member'), dict(direct=False), dict(version='old'), dict(current=False)]:
            self.record['origins'][1] = self.origin('review', **change)
            self.assertEqual(self.evaluate()['target'], 'in_review')
        self.sources.append(self.original('review', 'proposal', ref='hold'))
        self.record['origins'][1] = self.origin('review', ref='hold')
        self.assertEqual(self.evaluate()['review_for'], 'acceptance')
        self.record['origins'][0]['verified'] = False
        self.assertIsNone(self.evaluate()['target'])

    def test_two_relays_cannot_add_or_remove_review(self):
        self.record.update(scope='proposal')
        for hold in (False, True):
            self.step('in_progress')
            self.record['origins'] = [self.origin('authorize')]
            self.sources = [self.original('authorize', 'proposal')]
            if hold:
                self.sources.append(self.original('review', 'proposal', ref='owner-reply'))
                self.assertEqual(self.evaluate(), outcome('check_sources'))
                self.record['origins'].append(self.origin('review', ref='owner-reply'))
            self.record['origins'].append(self.origin('review', ref='agent-reply'))
            self.sources.append(dict(self.original('review', 'proposal', ref='agent-reply'), author_type='agent'))
            first = self.evaluate()
            self.assertEqual(first['review_for'], 'acceptance' if hold else 'local')
            self.step(first['target'])
            self.record = json.loads(json.dumps(self.record))
            self.record.update(review_for='acceptance', human_stop=False)
            self.record['origins'].append(self.origin('accept', ref='agent-reply'))
            self.assertEqual(self.evaluate()['target'], None if hold else 'done')

    def test_missing_sources_are_not_a_request_for_approval(self):
        self.step('in_review')
        self.sources.clear()
        self.record.update(review_for='acceptance', human_stop=True)
        self.assertEqual(self.evaluate(), outcome('check_sources'))

    def test_hidden_implementation_stage_cannot_close_or_grant_permission(self):
        self.step('in_review')
        self.record.update(scope='proposal', review_for='local')
        self.record['origins'] = [self.origin('authorize')]
        self.assertEqual(self.evaluate(), outcome('check_next_stage'))
        self.sources.append(dict(self.original('prerequisite', 'implement', ref='check'), author_type='system'))
        self.assertEqual(self.evaluate(), outcome('check_prerequisite'))

    def test_wrong_relay_keeps_local_and_independent_gates(self):
        self.step('in_review')
        for route in ('acceptance', 'implementation', 'changes', 'checks', 'independent'):
            self.record.update(review_for=route)
            self.assertEqual(self.evaluate()['review_for'], 'local')
            for change in (dict(automatic=False), dict(independent=True), dict(risk='high'),
                           dict(gates_passed=False), dict(check_source='missing')):
                with self.subTest(route=route, change=change), patch.dict(self.record, change):
                    self.assertIsNone(self.evaluate()['target'])

    def test_no_next_stage_if_restricted(self):
        self.step('in_review')
        self.record.update(scope='proposal', review_for='local', remaining=['implement'])
        self.record['origins'] = [self.origin('authorize'), self.origin('authorize', scope='implement')]
        for action, actor in [('deny', 'member'), ('deny', 'policy'), ('prerequisite', 'system')]:
            self.sources = [self.original('authorize', 'proposal', 'implement'),
                            dict(self.original(action, 'implement', ref='boundary'), author_type=actor)]
            expected = 'check_prerequisite' if action == 'prerequisite' else 'uncovered_stage'
            self.assertEqual(self.evaluate()['reason'], expected)
            with patch.dict(self.record, remaining=[]):
                self.assertEqual(self.evaluate()['reason'], expected)

    def test_stages_are_separate(self):
        self.record.update(scope='proposal', remaining=['implement'])
        self.record['origins'] = [self.origin('authorize')]
        self.assertEqual(self.evaluate()['target'], 'in_review')
        self.step('in_review')
        self.record['review_for'] = 'local'
        self.assertEqual(self.evaluate()['reason'], 'uncovered_stage')
        self.record['origins'].append(self.origin('authorize', scope='implement'))
        self.assertEqual(self.evaluate()['reason'], 'continue_stage')
        self.record['independent'] = True
        self.step('in_progress')
        self.assertEqual(self.evaluate()['review_for'], 'independent')
        self.step('in_review')
        self.record.update(operator='ops', review_for='independent',
                           review=dict(reviewer='ops', artifact='sample', version='v3',
                                       passed=True, evidence='checks'))
        self.assertNotEqual(self.evaluate()['target'], 'in_progress')
        self.record['review']['reviewer'] = 'other'
        self.assertEqual(self.evaluate()['scope'], 'implement')

    def test_explicit_decision_and_limited_rework(self):
        self.step('in_review')
        d = dict(member=uid(), actor_type='member', comment_id=uid(), artifact='sample',
                 version='v3', current=True, action='accept', scope='implement')
        self.record.update(decision=d, decider=d['member'], scope='proposal',
                           review_for='acceptance', returns=0)
        self.record['origins'] = [self.origin('authorize'), self.origin('review', ref='hold'),
                                  self.origin('accept', ref=d['comment_id'])]
        self.sources = [self.original('authorize', 'proposal'), self.original('review', 'proposal', ref='hold'),
                        self.original('accept', 'proposal', ref=d['comment_id'])]
        self.assertEqual(self.evaluate()['target'], 'done')
        for field, value in [('member', uid()), ('actor_type', 'agent'), ('artifact', 'old'),
                             ('version', 'v2'), ('action', 'question'), ('action', 'timeout'),
                             ('action', 'implement'), ('current', False)]:
            with patch.dict(d, {field: value}):
                self.assertIsNone(self.evaluate()['target'])
        d['action'] = 'implement'
        self.sources[-1] = self.original('implement', 'implement', ref=d['comment_id'])
        self.record['origins'][-1] = self.origin('implement', ref=d['comment_id'], scope='implement')
        self.assertIsNone(self.evaluate()['target'])
        self.sources[1]['decisions'][0]['question'] = '确认方案'
        self.sources[1]['decisions'].append(dict(self.sources[1]['decisions'][0], question='确认范围'))
        self.record['origins'][1].update(question='确认方案')
        self.record['origins'].insert(1, self.origin('review', ref='hold', question='确认范围'))
        grant = self.original('accept', 'proposal', ref='approved')
        grant['decisions'][0].update(questions=['确认方案'], review_ref='hold', review_revision=1)
        self.sources.append(grant)
        self.record['origins'].insert(1, self.origin('accept', ref='approved'))
        self.assertIsNone(self.evaluate()['target'])
        grant['decisions'][0]['questions'].append('确认范围')
        self.assertEqual(self.evaluate()['scope'], 'implement')
        self.sources.append(dict(self.original('prerequisite', 'implement', ref='check'), author_type='system'))
        self.assertEqual(self.evaluate(), outcome('check_prerequisite'))
        self.sources.pop()
        self.sources.pop()
        self.record['origins'].pop(1)
        d['action'] = 'revise'
        self.sources[-1] = self.original('revise', 'proposal', ref=d['comment_id'])
        self.record['origins'][-1] = self.origin('revise', ref=d['comment_id'])
        self.assertIsNone(self.evaluate()['target'])
        d['reason'] = '补合成边界'
        self.assertEqual(self.evaluate()['scope'], 'proposal')
        self.assertEqual(self.evaluate()['returns'], 1)
        self.record['returns'] = 2
        self.assertEqual(self.evaluate()['reason'], 'review_limit')

    def test_decision_beats_route_and_artifact_order(self):
        self.step('in_review')
        self.record.update(scope='proposal', returns=0)
        for action, target in [('revise', 'in_progress'), ('accept', 'done'), ('implement', 'in_progress')]:
            scope = 'implement' if action == 'implement' else 'proposal'
            reply = self.original(action, scope, ref='reply')
            reply['decisions'].append(dict(reply['decisions'][0], artifact='other'))
            self.sources = [self.original('authorize', 'proposal'), reply]
            self.record['origins'] = [self.origin('authorize'), self.origin(action, ref='reply', scope=scope)]
            self.record['decision'] = dict(action=action, scope=scope, member=self.record['decider'],
                                           actor_type='member', comment_id='reply', artifact='sample',
                                           version='v3', current=True, reason='修改示例')
            for route in ('local', 'acceptance', 'changes', 'implementation', 'independent', 'checks'):
                self.record['review_for'] = route
                for _ in range(2):
                    reply['decisions'].reverse()
                    with self.subTest(action=action, route=route):
                        self.assertEqual(self.evaluate()['target'], target)
            if action == 'revise':
                self.record['origins'].pop()
                self.assertEqual(self.evaluate()['reason'], 'check_revision')

    def test_automatic_checks_resume(self):
        self.sources = [self.original('authorize', 'proposal')]
        self.record.update(scope='proposal', gates_passed=False)
        self.record['origins'] = [self.origin('authorize')]
        held = self.evaluate()
        self.assertEqual((held['target'], held['review_for']), ('in_review', 'checks'))
        self.step('in_review')
        self.record['review_for'] = held['review_for']
        self.assertIsNone(self.evaluate()['target'])
        self.record['gates_passed'] = True
        self.assertEqual(self.evaluate()['target'], 'done')
        for change in [dict(risk='high'), dict(automatic=False), dict(independent=True),
                       dict(verified=False), dict(checks=[]), dict(artifact='')]:
            with self.subTest(change=change), patch.dict(self.record, change):
                self.assertIsNone(self.evaluate()['target'])
        self.sources.append(self.original('review', 'proposal', ref='hold'))
        self.record['origins'].append(self.origin('review', ref='hold'))
        self.assertIsNone(self.evaluate()['target'])
        self.record['origins'].pop()
        self.sources.pop()
        old = dict(enabled=False, instruction='General 自动检查 旧登记')
        self.assertEqual(self.evaluate(wakes=[old])['reason'], 'stale_check')
        self.record['check_source'] = 'job-1'
        self.assertIsNone(self.evaluate()['target'])
        event = dict(current=True, passed=True, timeout=False, version='v3', artifact='sample',
                     source='job-1', expires=50, issue=self.card['id'])
        self.record['event'] = event
        self.assertEqual(self.evaluate()['target'], 'done')
        for change in [dict(version='v2'), dict(artifact='other'), dict(source='old'),
                       dict(passed=False), dict(current=False), dict(timeout=True),
                       dict(expires=40), dict(issue='other')]:
            with self.subTest(change=change), patch.dict(event, change):
                self.assertIsNone(self.evaluate()['target'])

    def test_one_recovery_and_deadline(self):
        self.step('blocked')
        wait = dict(stage='todo', source=uid(), version='v3', kind='dependency', entries=1,
                    owner=self.lead, missing='report', evidence='receipt', condition='ok',
                    expires=50, on_expiry='diagnose')
        event = dict(source=wait['source'], version='v3', condition='ok', evidence='receipt',
                     kind='dependency', current=True, state='done', delivered=True, cancelled=False)
        self.record.update(wait=wait, event=event)
        self.assertEqual(self.evaluate()['target'], 'todo')
        self.assertEqual(self.evaluate(False)['reason'], 'missed_resume')
        self.assertEqual(self.evaluate(now=50)['reason'], 'expired')
        for field, value in [('cancelled', True), ('current', False), ('timeout', True),
                             ('state', 'cancelled'), ('state', 'removed'), ('delivered', False),
                             ('version', 'old'), ('source', uid()), ('evidence', 'wrong')]:
            with patch.dict(event, {field: value}):
                self.assertIsNone(self.evaluate()['target'])
        wait.update(stage='in_review', kind='once')
        event['kind'] = 'once'
        self.assertEqual(self.evaluate()['target'], 'in_review')
        wait['entries'] = 2
        self.assertIsNone(self.evaluate()['target'])

    def test_wait_must_not_bypass_review(self):
        self.step('in_review')
        self.record['wait'] = dict(stage='in_progress', source='s', version='v3', kind='once',
                                   entries=1, owner=self.lead, missing='input', evidence='ref',
                                   condition='ok', expires=50, on_expiry='diagnose')
        self.record['event'] = dict(source='s', version='v3', kind='once', current=True,
                                    condition='ok', evidence='ref', delivered=True, cancelled=False)
        self.assertIsNone(self.evaluate()['target'])
        self.step('todo')
        self.assertIsNone(self.evaluate()['target'])

    def test_expired_native_wait_is_visible(self):
        self.step('blocked')
        self.record['wait'] = dict(stage='in_progress', source='s', version='v3', kind='once',
                                   entries=1, owner=self.lead, missing='input', evidence='ref',
                                   condition='ok', expires=50, on_expiry='diagnose')
        self.assertEqual(self.evaluate(False, now=51, wakes=[{'enabled': True}])['reason'], 'expired')
        self.record['wait']['kind'] = 'dependency'
        self.card['blocked_count'] = 1
        self.assertEqual(self.evaluate(False, now=51)['reason'], 'expired')

    def test_terminal_and_stale(self):
        for status in ('backlog', 'done', 'cancelled'):
            self.step(status)
            self.assertEqual(self.evaluate()['reason'], 'stop')
        self.step('in_progress')
        for field, value in [('assignee_id', uid()), ('project_id', uid()), ('revision', 9),
                             ('workspace_id', uid()), ('blocked_count', 1)]:
            with patch.dict(self.card, {field: value}):
                self.assertIsNone(self.evaluate()['target'])
        self.record['authorized'] = False
        self.assertIsNone(self.evaluate()['target'])

    def test_no_competing_entry(self):
        for status in ('running', 'queued', 'dispatched', 'retrying', 'waiting_local_directory'):
            other = dict(self.run, id=uid(), agent_id=uid(), status=status)
            self.assertEqual(self.evaluate(extra=[other])['reason'], 'stale_run')
            self.assertEqual(self.evaluate(False, extra=[other])['reason'], 'occupied')
        self.assertEqual(self.evaluate(wakes=[{'enabled': True}])['reason'], 'waiting')
        self.record['retry_pending'] = True
        self.assertEqual(self.evaluate(False)['reason'], 'waiting')

    def test_lost_response_retry_and_restart(self):
        failed = dict(self.run, status='failed')
        receipt = dict(key=uid(), version='v3', run_id=failed['id'], result='not_applied',
                       platform_retry=False, transient=True, attempt=1, failed_at=100)
        self.record['receipt'] = receipt
        def check(now):
            return self.evaluate(False, now=now, extra=[failed])
        for attempt, due in [(1, 1000), (2, 3700)]:
            receipt['attempt'] = attempt
            self.assertEqual(check(due - 1)['reason'], 'backoff')
            self.assertEqual(check(due)['reason'], 'retry_requires_atomic_dispatch')
            self.assertIsNone(check(due)['target'])
        receipt['attempt'] = 3
        self.assertEqual(check(4000)['reason'], 'exhausted')
        receipt['result'] = 'unknown'
        self.assertEqual(check(4000)['reason'], 'failed_unconfirmed')
        receipt['run_id'] = uid()
        self.assertEqual(check(5000)['reason'], 'receipt_conflict')

    def test_reconcile_exact_original_after_lost_response(self):
        self.record['intent'] = dict(key='op-7', version='v3', prepared_at=1)
        original = dict(self.run, status='completed', created_at='2026-01-01T01:00:00Z',
                        handoff_note='op-7', kind='direct', attempt=1, attribution=dict(
                            precise=True, evidence=dict(kind='issue_assignment', ref_id=self.card['id'])))
        retry = dict(original, id=uid(), retry_of_task_id=original['id'])
        recovered = self.evaluate(False, extra=[retry, original])
        self.assertEqual(recovered['run_id'], original['id'])
        self.assertEqual(self.evaluate(False, extra=[retry])['reason'], 'receipt_unconfirmed')
        for key in ('retry_of_task_id', 'rerun_of_task_id'):
            replay = dict(original, id=uid(), attribution=dict(original['attribution'], **{key: original['id']}))
            self.assertEqual(self.evaluate(False, extra=[replay])['reason'], 'receipt_unconfirmed')
        other = dict(original, id=uid())
        self.assertEqual(self.evaluate(False, extra=[other, original])['reason'], 'receipt_conflict')
        with TemporaryDirectory() as folder:
            db = Path(folder) / 'receipts.db'
            def poll(run):
                result = self.evaluate(False, extra=[run])
                return changed(db, 'w', 'p', [(self.card, result)])
            self.assertEqual(poll(original)[0]['run_id'], original['id'])
            self.assertEqual(poll(original), [])
            self.assertEqual(poll(other)[0]['reason'], 'receipt_conflict')

    def test_two_observers_report_once(self):
        with TemporaryDirectory() as folder:
            db = Path(folder) / 'seen.db'
            def poll(_):
                return changed(db, 'w', 'p', [(self.card, outcome('interrupted'))])
            with ThreadPoolExecutor(2) as pool:
                self.assertEqual(sum(map(len, pool.map(poll, range(2)))), 1)
            self.assertEqual(poll(0), [])
            changed(db, 'w', 'p', [])
            self.assertEqual(len(poll(0)), 1)


class Cloud:
    """仅支持本次用到的 CLI 形状。未声明写操作一律导致测试失败。"""
    def __init__(self):
        self.workspace, self.agent, self.runtime, self.daemon, self.skill = [uid() for _ in range(5)]
        self.order = [uid() for _ in range(6)]
        self.pid = self.order[0]
        self.writes, self.cards, self.runs, self.wakes = [], [], [], []
        self.migrate = False
        self.old = self.flow(dict(definition(), key='project-maintenance', name='旧流程'), self.order[:])
        self.flows = [self.old]
        self.projects = [dict(id=pid, workspace_id=self.workspace, lead_id=self.agent,
                              lead_type='agent', workflow_id=self.old['id'], visibility='private',
                              description='合成') for pid in self.order]
        self.role = dict(id=self.agent, workspace_id=self.workspace, visibility='private',
                         permission_mode='private', max_concurrent_tasks=1, runtime_id=self.runtime,
                         runtime_mode='local', runtime_bound=True, instructions='沿用项目环境',
                         description='[workbench agent key: project-maintainer version: 1]',
                         status='idle', skills=[dict(id=self.skill, name='feipi-multica-operations', enabled=True)])
        self.resources = [dict(id=uid(), project_id=self.pid, workspace_id=self.workspace,
                          resource_type='local_directory', resource_ref=dict(
                              execution_mode='in_place', daemon_id=self.daemon, local_path='/synthetic/repo'))]

    def flow(self, data, refs):
        return dict(id=uid(), workspace_id=self.workspace, name=data['name'], is_default=False,
                    description=f'{data["description"]}\n\n[workbench workflow version: {data["version"]}]\n'
                                + workflow_marker(data), steps=data['steps'], project_ids=refs)

    def __call__(self, *args, output=True):
        return deepcopy(self.call(*args))

    def call(self, *args):
        verb = args[:2]
        if verb == ('project', 'list'):
            return [] if '--archived' in args else self.projects
        if verb == ('project', 'get'):
            return next(p for p in self.projects if p['id'] == args[2])
        if verb == ('project', 'resource'):
            return self.resources
        if verb == ('agent', 'list'):
            return [self.role]
        if verb == ('agent', 'get'):
            return self.role
        if verb == ('runtime', 'list'):
            return [dict(id=self.runtime, workspace_id=self.workspace, daemon_id=self.daemon, provider='codex',
                         status='online', max_concurrent_tasks=8)]
        if verb == ('skill', 'list'):
            return [dict(id=self.skill, workspace_id=self.workspace, name='feipi-multica-operations')]
        if verb == ('squad', 'list'):
            return []
        if verb == ('autopilot', 'list'):
            return dict(total=0, autopilots=[])
        if verb == ('issue', 'list'):
            return dict(issues=self.cards, total=len(self.cards), has_more=False)
        if verb == ('issue', 'runs'):
            return self.runs
        if verb == ('issue', 'wakeup'):
            return self.wakes
        if verb == ('workflow', 'list'):
            return self.flows
        if verb == ('workflow', 'get'):
            return next(f for f in self.flows if f['id'] == args[2])
        if verb == ('workflow', 'create'):
            flow = self.flow(definition(), [])
            flow['steps'] = json.loads(Path(args[args.index('--steps-file') + 1]).read_text())
            flow['description'] = args[args.index('--description') + 1]
            self.flows.append(flow)
            self.writes.append('publish')
            return flow
        if args[:3] == ('project', 'workflow', 'get'):
            p = next(p for p in self.projects if p['id'] == args[3])
            return dict(project_id=p['id'], uses_default=False,
                        workflow=self.call('workflow', 'get', p['workflow_id']))
        if args[:3] == ('project', 'workflow', 'set'):
            if '--dry-run' in args:
                return dict(dry_run=True, plan=dict(affected_issues=int(self.migrate), required=[],
                            total_issues=len(self.cards), unchanged=[dict(issue_count=len(self.cards))]))
            assert args[3] == self.pid and args[4] in {f['id'] for f in self.flows}
            self.manual('')
            return {}
        raise AssertionError(args)

    def manual(self, prompt):
        p = next(p for p in self.projects if p['id'] == self.pid)
        self.call('workflow', 'get', p['workflow_id'])['project_ids'].remove(p['id'])
        dest = next(f for f in self.flows if f['id'] != p['workflow_id'])
        p['workflow_id'] = dest['id']
        dest['project_ids'].append(p['id'])
        self.writes.append(dest['id'])
        return ''


class Release(unittest.TestCase):
    def setUp(self):
        self.cloud = Cloud()
        self.enterContext(patch('builtins.input', side_effect=self.cloud.manual))
        self.enterContext(redirect_stdout(StringIO()))

    def approval(self, plan):
        c = self.cloud
        return dict(expected=plan['expected'], workspace=c.workspace, project=c.pid, action=plan['action'],
                    review=dict(reviewer='independent', head='head', passed=True, evidence='review'),
                    operator='release', main='merge', candidate='head', pilot=c.order[0],
                    ci=dict(head='head', passed=True, evidence='checks'), projects=c.order, accepted={})

    def apply(self, rollback=False, **options):
        c = self.cloud
        plan = preview(c, c.pid, rollback)
        return execute(c, plan, dict(self.approval(plan), **options))

    def test_device_does_not_interrupt_managed_audit(self):
        from audit import reconcile
        cloud = Cloud()
        cloud.flows = [cloud.flow(definition(), cloud.order[:2])]
        trial, other = sorted(cloud.order[:2])
        role = dict(cloud.role, id=uid(), description='[workbench agent key: device-0123456789-general-task-executor version: 3]')
        cloud.call('project', 'get', trial)['lead_id'] = role['id']

        def client(*args):
            if args == ('agent', 'list'):
                return [cloud.role, role]
            return cloud(*args)
        client.workspace = cloud.workspace
        with TemporaryDirectory() as path, patch('audit.scan', return_value=dict(changes=[])) as scan:
            reconcile(client, cloud.workspace, Path(path))
            self.assertEqual([c.args[1] for c in scan.call_args_list], [other])
        self.assertEqual(cloud.writes, [])

    def test_collection_install_is_an_explicit_maintenance_operation(self):
        import runpy
        script = ROOT / 'components/multica/maintenance/operate.py'
        with patch.object(sys, 'argv', [str(script), 'collection']), patch('lib.collect.install') as install, \
                patch('lib.cli.Multica') as cli, self.assertRaises(SystemExit) as result:
            runpy.run_path(str(script), run_name='__main__')
        self.assertEqual(result.exception.code, 0)
        install.assert_called_once_with(cli.return_value)

    def test_single_general_workflow(self):
        cmd = [sys.executable, '-IB', str(ROOT / 'components/multica/maintenance/operate.py'), 'preview']
        flow = json.loads(subprocess.check_output(cmd))
        self.assertEqual([s['status_key'] for s in flow['steps']], STATES)
        self.assertEqual(flow['key'], 'kit-general')
        self.assertEqual([s['handler'] for s in flow['steps'] if 'handler' in s], [{'type': 'project_lead'}])
        self.assertIn('原卡', flow['steps'][1]['instructions'])
        for bad in [{'handler': {'type': 'agent', 'id': uid()}}, {'route_by_instructions': True},
                    {'next_status_key': 'done'}, {'instructions': '越权'}]:
            modified = self.cloud.flow(definition(), [])
            modified['steps'][3].update(bad)
            with self.assertRaises(CommandError):
                validate_flow(modified, definition())

    def test_admin_receipt_is_json(self):
        def admin(**kwargs):
            print('选择工作区')
            return self.cloud

        out, err = StringIO(), StringIO()
        args = SimpleNamespace(operation='plan', project=self.cloud.pid, rollback=False)
        with patch('lib.maintenance.in_task_context', return_value=False), \
                patch('lib.maintenance.Multica', admin), redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(maintenance(args), 0)
        self.assertEqual(json.loads(out.getvalue())['action'], 'publish')
        self.assertIn('选择工作区', err.getvalue())

    def test_later_main_keeps_original_switch_and_rollback(self):
        merge, head, tip = '1' * 40, '2' * 40, '3' * 40
        replies = {('remote', 'get-url', 'origin'): 'https://github.com/iampkuhz/feipi-agent-kit',
                   ('rev-parse', 'HEAD'): merge, ('status', '--porcelain'): '',
                   ('rev-parse', merge + '^2'): head, ('merge-base', merge, tip): merge,
                   ('ls-remote', 'origin', 'refs/heads/main'): tip + ' refs/heads/main'}

        def git(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, stdout=replies[tuple(cmd[3:])])

        approval = dict(main=merge, candidate=head, operator='operator',
                        recheck=dict(tip=tip, merge=merge, passed=True, reviewer='audit', evidence='report'))
        with patch('lib.maintenance_release.subprocess.run', git):
            for action in ['switch', 'rollback']:
                verify_checkout(dict(approval, action=action))
            for key, value in [('passed', False), ('tip', '4' * 40), ('merge', tip), ('reviewer', 'operator')]:
                with patch.dict(approval['recheck'], {key: value}), self.assertRaises(CommandError):
                    verify_checkout(approval)
            replies[('merge-base', merge, tip)] = '4' * 40
            with self.assertRaises(CommandError):
                verify_checkout(approval)

    def test_publish_switch_rollback(self):
        c = self.cloud
        original = deepcopy(c.old)
        self.assertEqual(preview(c, c.pid)['action'], 'publish')
        self.assertEqual(c.writes, [])
        self.apply()
        self.assertEqual(c.old, original)
        self.assertEqual(c.flows[1]['project_ids'], [])
        receipt = self.apply()
        self.assertEqual(c.flows[1]['project_ids'], [c.pid])
        self.assertEqual(preview(c, c.pid)['action'], 'unchanged')
        self.apply(True, switch_receipt=receipt, side_effects_checked=True)
        self.assertEqual(set(c.old['project_ids']), set(c.order))
        self.assertEqual(c.flows[1]['project_ids'], [])
        self.assertEqual(c.writes, ['publish', c.flows[1]['id'], c.old['id']])

    def test_adding_another_project_preserves_local_scope(self):
        c = self.cloud
        self.apply()
        self.apply()
        before = scope(c, c.pid)
        c.flows[1]['project_ids'].append(c.order[1])
        self.assertEqual(scope(c, c.pid), before)
        c.flows[1]['project_ids'].pop()
        c.flows.pop(0)
        self.assertEqual(preview(c, c.pid)['action'], 'unchanged')
        with self.assertRaises(CommandError):
            preview(c, c.pid, True)

    def test_unconfirmed_switch_cannot_pass(self):
        self.apply()
        with patch.object(self.cloud, 'manual'), self.assertRaisesRegex(CommandError, '读回不符'):
            self.apply()
        self.assertEqual(self.cloud.writes, ['publish'])

    def test_reject_drift_and_wrong_target(self):
        c = self.cloud
        plan = preview(c, c.pid)
        for field, value in [('max_concurrent_tasks', 2), ('permission_mode', 'public'),
                             ('description', f'[workbench agent key: project-maintainer-{uid()} version: 1]'),
                             ('status', 'working'), ('skills', [])]:
            with patch.dict(c.role, {field: value}), self.assertRaises(CommandError):
                preview(c, c.pid)
        with patch.dict(c.resources[0], project_id=uid()), self.assertRaises(CommandError):
            preview(c, c.pid)
        with patch.dict(c.role, instructions='变更'), self.assertRaises(CommandError):
            execute(c, plan, self.approval(plan))
        with self.assertRaises(CommandError):
            self.apply(review=dict(reviewer='release'))
        self.assertEqual(c.writes, [])

    def test_drift_after_native_preview(self):
        c = self.cloud
        self.apply()
        plan = preview(c, c.pid)
        original = c.call

        def drift(*args):
            result = original(*args)
            if '--dry-run' in args:
                c.projects[0]['lead_id'] = uid()
            return result

        with patch.object(c, 'call', drift), self.assertRaises(CommandError):
            execute(c, plan, self.approval(plan))
        self.assertEqual(c.writes, ['publish'])

    def test_empty_migration_and_guarded_rollback(self):
        c = self.cloud
        self.apply()
        c.migrate = True
        with self.assertRaises(CommandError):
            self.apply()
        c.migrate = False
        receipt = self.apply()
        c.resources[0]['resource_ref']['local_path'] = '/other/repo'
        with self.assertRaises(CommandError):
            self.apply(True, switch_receipt=receipt, side_effects_checked=True)
        self.assertEqual(len(c.writes), 2)

    def test_pilot_before_every_other_project(self):
        c = self.cloud
        self.apply()
        pilot = c.pid
        c.pid = c.order[1]
        c.resources[0]['project_id'] = c.pid
        with self.assertRaises(CommandError):
            self.apply()
        c.pid = pilot
        c.resources[0]['project_id'] = c.pid
        self.apply()
        c.pid = c.order[1]
        c.resources[0]['project_id'] = c.pid
        plan = preview(c, c.pid)
        approval = self.approval(plan)
        states = dict(checks='in_review', hold='in_review', stage='in_review', old_decision='in_review', external='blocked', cancel='cancelled', stale='blocked',
                      isolation='backlog', rollback='in_review', **{'return': 'in_review'})
        counts = dict(retry=2, old_decision=0, duplicate=0, stale=0, cancel=0, isolation=0, rollback=0)
        evidence = dict(environment='offline', spec=plan['before']['spec'], project=pilot, candidate='head',
                        workflow=c.flows[1]['id'], unchanged=True, passed=True, evidence={
                            case: dict(issue=uid(), owner=c.agent, expected_owner=c.agent,
                                       actual=states.get(case, 'done'), expected=states.get(case, 'done'),
                                       expected_runs=counts.get(case, 1),
                                       runs=[uid() for _ in range(counts.get(case, 1))],
                                       artifact='report') for case in CASES})
        for case, origin in [('feedback', 'stage'), ('return', 'hold'), ('accept', 'hold'),
                             ('old_decision', 'hold'), ('check_resume', 'checks'),
                             ('resume', 'external'), ('stale', 'external'), ('duplicate', 'delivery')]:
            evidence['evidence'][case]['issue'] = evidence['evidence'][origin]['issue']
        approval['accepted'][pilot] = evidence
        with self.assertRaises(CommandError):
            gate(plan, approval)
        evidence['environment'] = 'cloud'
        evidence['evidence']['delivery']['expected_runs'] = 2
        with self.assertRaises(CommandError):
            gate(plan, approval)
        evidence['evidence']['delivery']['expected_runs'] = 1
        for case, row in evidence['evidence'].items():
            wrong = 'done' if row['expected'] != 'done' else 'cancelled'
            with self.subTest(case=case, field='state'), patch.dict(row, actual=wrong, expected=wrong):
                with self.assertRaises(CommandError):
                    gate(plan, approval)
            with self.subTest(case=case, field='count'), patch.dict(
                    row, runs=[*row['runs'], uid()], expected_runs=row['expected_runs'] + 1):
                with self.assertRaises(CommandError):
                    gate(plan, approval)
        for case in ['feedback', 'return', 'accept', 'old_decision', 'duplicate', 'resume', 'stale']:
            with self.subTest(mismatched=case), patch.dict(evidence['evidence'][case], issue=uid()):
                with self.assertRaises(CommandError):
                    gate(plan, approval)
        with patch.dict(approval, projects=[*c.order[:4], uid(), uid()]), self.assertRaises(CommandError):
            gate(plan, approval)
        with patch.dict(approval, projects=[*c.order[:4], *reversed(c.order[4:])]), self.assertRaises(CommandError):
            gate(plan, approval)
        with patch.dict(evidence['evidence']['resume'], runs=evidence['evidence']['external']['runs']):
            with self.assertRaises(CommandError):
                gate(plan, approval)
        execute(c, plan, approval)
        self.assertEqual(c.flows[1]['project_ids'], c.order[:2])

    def test_existing_release_does_not_accept_another_manifest(self):
        c = self.cloud
        self.apply()
        plan = preview(c, c.pid)
        approval = self.approval(plan)
        approval['candidate'] = approval['review']['head'] = approval['ci']['head'] = 'new'
        with self.assertRaises(CommandError):
            execute(c, plan, approval)
        self.assertEqual(c.writes, ['publish'])

    def test_scan_refuses_unmanaged_and_never_dispatches(self):
        c = self.cloud
        with TemporaryDirectory() as tmp:
            db = Path(tmp) / 'ledger.db'
            with self.assertRaises(CommandError):
                scan(c, c.pid, {}, db, 1)
            self.assertFalse(db.exists())
            self.apply()
            self.apply()
            c.cards = [dict(id=uid(), workspace_id=c.workspace, project_id=c.pid, assignee_id=c.agent,
                            assignee_type='agent', revision=1, blocked_count=0, status=s)
                       for s in ['todo', 'in_review']]
            self.assertEqual(scan(c, c.pid, {}, db, 1)['changes'][0]['reason'], 'missing_takeover')
            self.assertEqual(scan(c, c.pid, {}, db, 2)['changes'], [])
            self.assertEqual(len(c.writes), 2)
            c.cards[0]['status'] = 'backlog'
            with self.assertRaises(CommandError):
                scan(c, c.pid, {}, db, 3)


if __name__ == '__main__':
    unittest.main()
