"""两棒各自回查。原件和语义判定由夹具单独提供，不从交接反推。"""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import decision


def claim(action='authorize', **fields):
    return dict(kind='user', ref='入口', revision=1, scope='proposal', version='v2',
                action=action, **fields)


def original(content, *actions, mode='quote'):
    return dict(author_type='member', author_id='owner', ref='入口', revision=1, mode=mode,
                sha256=decision.digest(content),
                decisions=[dict(action=a, scope='proposal', version='v2') for a in actions])


class Handoff(unittest.TestCase):
    def setUp(self):
        self.text = '用合成数据做个方案给我看看。'
        self.source = original(self.text, 'authorize')
        self.record = dict(scope='proposal', version='v2', decider='owner', origins=[claim(quote=self.text)])

    def test_two_hops_through_cli(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            body, record, sources = [root / name for name in ('draft.md', 'record.json', 'sources.json')]
            command = [sys.executable, decision.__file__, 'authority', str(record),
                       '--sources', str(sources), '--body', str(body)]
            for content, hold, restricted in [(self.text, False, False), ('给我看看，等本人确认。', True, False),
                                               ('只做合成方案。\n暂不动真实资料。', False, True)]:
                source = original(content, 'authorize', mode='summary' if restricted else 'quote')
                if hold:
                    source['decisions'].append(dict(action='review', scope='proposal', version='v2'))
                if restricted:
                    source['decisions'].append(dict(action='deny', scope='real_data', version='v2'))
                summary = '仅做合成方案，保留真实资料限制。'
                if restricted:
                    source['summary_sha256'] = decision.digest(summary)
                item = claim(summary=summary) if restricted else claim(quote=content)
                title, lines = ('受限来源摘要', summary) if restricted else ('逐字原文', '> ' + content)
                draft = f'## 用户来源\n\n**{title}** 入口 · r1 · v2\n\n{lines}\n\n## Agent 派生内容\n'
                relayed = dict(self.record, origins=[item])
                if hold:
                    relayed['origins'].append(claim('review', quote=content))
                for handoff in ('建议先等审批', '上席认为可以直接实施'):
                    sources.write_text(json.dumps([source]), encoding='utf-8')
                    relayed['origins'].append(dict(claim('review', quote=handoff), kind='handoff'))
                    record.write_text(json.dumps(relayed), encoding='utf-8')
                    body.write_text(draft + handoff, encoding='utf-8')
                    output = subprocess.check_output(command, text=True)
                    result = json.loads(output)
                    self.assertTrue(result['authorized'])
                    self.assertEqual(result['human_stop'], hold)
                    self.assertNotIn(content, output)
                    if restricted:
                        self.assertNotIn(content, body.read_text(encoding='utf-8'))
                    relayed = json.loads(record.read_text(encoding='utf-8'))
                    draft = body.read_text(encoding='utf-8') + '\n'
                for scope in ('implement', 'real_data'):
                    result = decision.authority(dict(relayed, scope=scope), [source])
                    self.assertFalse(result['authorized'])
                    if scope == 'real_data' and restricted:
                        self.assertEqual(result['restriction'], '入口')

    def test_no_authority_from_repeated_or_contradictory_claims(self):
        posted = dict(claim('review', quote=self.text), direct=True, verified=True, current=True)
        self.record.update(origins=[posted, posted], sources=[self.source])
        self.assertFalse(decision.authority(self.record)['human_stop'])
        for change in (dict(author_type='agent'), dict(author_id='writer'), dict(decisions=[])):
            forged = dict(original(self.text, 'authorize', 'review'), **change)
            result = decision.authority(self.record, [forged])
            self.assertFalse(result['human_stop'] or result['authorized'])
        self.record['origins'].append(claim(quote=self.text))
        result = decision.authority(self.record, [self.source, deepcopy(self.source)])
        self.assertTrue(result['authorized'])
        self.assertFalse(result['human_stop'])
        self.assertFalse(decision.authority(self.record)['authorized'])
        with self.assertRaises(ValueError):
            decision.authority(self.record, [self.source, original('不同的原件', 'review')])

    def test_revision_and_hard_boundaries_do_not_depend_on_relay(self):
        hold = dict(original('先等我确认', 'review'), revision=2)
        latest = dict(original('仅展示新方案', 'authorize'), revision=3)
        for rows in ([hold, self.source], [self.source, hold]):
            result = decision.authority(self.record, rows)
            self.assertFalse(result['human_stop'])
            self.assertEqual(result['recheck_sources'], ['入口'])
            self.assertFalse(result['authorized'])
            fixed = dict(self.record, origins=[dict(claim('review', quote='先等我确认'), revision=2)])
            self.assertEqual(decision.authority(fixed, rows)['review_source'], '入口')
        result = decision.authority(self.record, [latest, hold, self.source])
        self.assertFalse(result['human_stop'] or result['authorized'])
        self.record['origins'] = [dict(claim(quote='仅展示新方案'), revision=3)]
        self.assertTrue(decision.authority(self.record, [latest, hold])['authorized'])
        hard = dict(original('禁止接触原件', 'deny'), author_type='policy', ref='强制规则')
        self.assertFalse(decision.authority(self.record, [latest, hard])['authorized'])

    def test_summary_must_match_independently_redacted_text(self):
        source = dict(self.source, mode='summary', summary_sha256=decision.digest('仅合成方案'))
        for summary in (self.text, self.text + ' ', '附注' + self.text, '摘要\n' + self.text):
            self.record['origins'] = [claim(summary=summary)]
            with self.subTest(summary=summary), self.assertRaises(ValueError):
                decision.verify_intake(self.record, [source],
                                       '## 用户来源\n\n**受限来源摘要** 入口 · r1 · v2\n\n' + summary)

    def test_draft_and_restricted_index(self):
        body = f'## 用户来源\n\n**逐字原文** 入口 · r1 · v2\n\n> {self.text}'
        decision.verify_intake(self.record, [self.source], body)
        hold = dict(original('等本人确认', 'review'), ref='补充决定')
        with self.assertRaisesRegex(ValueError, '漏交'):
            decision.verify_intake(self.record, [self.source, hold], body)
        for bad in (body.replace(self.text, '转述'), body.replace('r1', 'r0'), body + '\n' + body, ''):
            with self.assertRaises(ValueError):
                decision.verify_intake(self.record, [self.source], bad)
        for item in (claim(quote='给我看看'), claim(quote=self.text, summary='转述'),
                     claim(summary='箭头'), dict(claim(quote=self.text), revision=True)):
            self.record['origins'] = [item]
            self.assertFalse(decision.authority(self.record, [self.source])['authorized'])
        self.record['origins'] = [claim(quote=self.text)]
        with self.assertRaises(ValueError):
            decision.verify_intake(self.record, [dict(self.source, mode='summary')], body)
