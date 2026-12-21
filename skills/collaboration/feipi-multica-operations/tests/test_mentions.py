"""在隔离 CLI 下核对草稿、原文和服务端读回，不发送写请求。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from uuid import UUID

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/mentions.py'
WS, ISSUE, PROJECT, USER, AGENT, SQUAD, OTHER = (str(UUID(int=i)) for i in range(1, 8))
URL = 'https://app.example/team'
LINK = f'[DEMO-77](mention://issue/{ISSUE})'
PROJECT_LINK = f'[发布](mention://project/{PROJECT})'


class Mentions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('MULTICA_')}
        cli = self.root / 'multica'
        self.env.update(MULTICA_CLI_PATH=str(cli), PYTHONDONTWRITEBYTECODE='1')
        cli.write_text("""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
prefix = [] if os.environ.get('MULTICA_TASK_ID') else ['--profile', 'demo']
prefix.extend(['--workspace-id', os.environ['WORKSPACE']])
assert args[:len(prefix)] == prefix
assert args[-2:] == ['--output', 'json']
key = ' '.join(args[len(prefix):-2])
with open('calls', 'a') as log:
    print(key, file=log)
print(json.dumps(json.loads(os.environ['ROWS'])[key]))
""")
        cli.chmod(0o700)
        self.env['WORKSPACE'] = WS
        issue = dict(id=ISSUE, identifier='DEMO-77', workspace_id=WS)
        project = dict(id=PROJECT, title='发布', workspace_id=WS)
        self.rows = {
            'workspace get': dict(id=WS, slug='team'),
            'issue get DEMO-77': issue, f'issue get {ISSUE}': issue,
            'project list': [project], f'project get {PROJECT}': project,
            'workspace member list': [dict(name='甲', user_id=USER, id=OTHER, workspace_id=WS)],
            'agent list': [dict(name='乙', id=AGENT, workspace_id=WS)],
            'squad list': [dict(name='丙', id=SQUAD, workspace_id=WS, leader_id=AGENT)],
        }

    def invoke(self, *args, error=None):
        result = subprocess.run([sys.executable, str(SCRIPT), '--profile', 'demo', '--workspace-id', WS, *args],
                                cwd=self.root, env=dict(self.env, ROWS=json.dumps(self.rows)),
                                capture_output=True, text=True)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            self.assertEqual(result.stdout, '')
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def draft(self, text, name='draft.md'):
        (self.root / name).write_text(text, encoding='utf-8')
        return name

    def test_lookup_and_convert_same_workspace(self):
        self.assertEqual(self.invoke('link', 'issue', 'DEMO-77').strip(), LINK)
        self.assertEqual(self.invoke('link', 'project', '发布').strip(), PROJECT_LINK)
        draft = f'进展 [DEMO-77]({URL}/issues/{ISSUE}) 和 [发布]({URL}/projects/{PROJECT})'
        self.assertEqual(self.invoke('prepare', self.draft(draft), '--workspace-url', URL),
                         f'进展 {LINK} 和 {PROJECT_LINK}')
        self.assertEqual((self.root / 'draft.md').read_text(), draft)

    def test_isolated_installed_script_uses_its_own_project(self):
        scripts = self.root / 'installed' / 'scripts'
        scripts.mkdir(parents=True)
        entry = scripts / SCRIPT.name
        entry.write_bytes(SCRIPT.read_bytes())
        (self.root / 'project.py').write_text('raise RuntimeError("wrong project")')
        cmd = [sys.executable, '-IB', str(entry), '--profile', 'demo', '--workspace-id', WS,
               'prepare', self.draft('正文')]
        env = dict(self.env, ROWS=json.dumps(self.rows), PYTHONPATH=str(self.root))
        missing = subprocess.run(cmd, cwd=self.root, env=env, capture_output=True, text=True)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn('scripts/project.py', missing.stderr)
        self.assertFalse((self.root / 'calls').exists())
        (scripts / 'project.py').write_bytes(SCRIPT.with_name('project.py').read_bytes())
        result = subprocess.run(cmd, cwd=self.root, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '正文')
        self.assertEqual((self.root / 'calls').read_text().splitlines(), ['workspace get'])

    def test_cli_file_round_trip(self):
        for index, tail in enumerate(('', '\n', '\n\n', '\r\n', '  ', '  \n', '\t\n\n')):
            with self.subTest(tail=tail):
                draft = self.draft(f'/note\n[DEMO-77]({URL}/issues/{ISSUE})' + tail)
                cli = self.root / f'cli-{index}.md'
                expected = ('/note\n' + LINK + tail).encode()
                result = subprocess.run(
                    [sys.executable, '-B', str(SCRIPT), '--profile', 'demo', '--workspace-id', WS,
                     'prepare', draft, '--workspace-url', URL, '--cli-file', cli],
                    cwd=self.root, env=dict(self.env, ROWS=json.dumps(self.rows)), capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected)
                actual = cli.read_bytes().removesuffix(b'\n')
                self.assertEqual(actual, expected)
                (self.root / 'expected').write_bytes(expected)
                (self.root / 'actual').write_bytes(actual)
                self.invoke('verify', 'expected', 'actual')

    def test_prepare_reuses_only_same_private_copy(self):
        draft = self.draft('原文')
        prepare = ('prepare', draft, '--cli-file', 'ready')
        self.invoke(*prepare)
        ready = self.root / 'ready'
        self.assertEqual(self.invoke(*prepare), self.invoke('prepare', draft))
        self.invoke('prepare', draft, '--cli-file', draft, error='引用检查失败')
        self.invoke('prepare', self.draft('改动'), '--cli-file', 'ready', error='引用检查失败')
        self.assertEqual(ready.read_text(), '原文')
        (self.root / 'link').symlink_to(ready)
        self.invoke('prepare', self.draft('原文'), '--cli-file', 'link', error='引用检查失败')
        ready.chmod(0o644)
        self.invoke(*prepare, error='引用检查失败')

    def test_cli_file_rejects_collision_and_changes(self):
        draft = self.draft('正文\n')
        self.invoke('prepare', draft, '--cli-file', draft, error='引用检查失败')
        self.assertEqual((self.root / draft).read_bytes(), '正文\n'.encode())
        for text in ('正文', '正文\n\n', '正文\n[附件](https://example.com/wrong)'):
            self.invoke('verify', draft, self.draft(text, 'actual'), error='正文')
        self.invoke('prepare', self.draft('[@all](mention://all/all)'), '--cli-file', 'cli.md', error='授权')
        self.assertFalse((self.root / 'cli.md').exists())

    def test_same_text_is_not_enough_and_labels_are_not_discarded(self):
        for label in ('DEMO-78', '验收依据'):
            self.invoke('prepare', self.draft(f'[{label}]({URL}/issues/{ISSUE})'),
                        '--workspace-url', URL, error='标签')
        plain = self.draft(f'[DEMO-77]({URL}/issues/{ISSUE})')
        self.invoke('verify', plain, plain, '--workspace-url', URL, error='普通链接')

    def test_keep_specific_links_and_code(self):
        direct = f'[工单]({URL}/issues/DEMO-77)'
        text = '\n'.join([f'[评论]({URL}/issues/{ISSUE}#comment-1)', f'[定位]({URL}/issues/{ISSUE}?thread=2)',
                          f'[外部](https://other.example/team/issues/{ISSUE})',
                          f'[跨区](https://app.example/other/issues/{ISSUE})',
                          f'[资源]({URL}/projects/{PROJECT}/files)', f'`{direct}`', '~~~md', direct, '~~~',
                          'DEMO-77 是示例', '[附件](https://example.com/report)'])
        self.assertEqual(self.invoke('prepare', self.draft(text), '--workspace-url', URL), text)
        self.assertEqual((self.root / 'calls').read_text().splitlines(), ['workspace get'])

    def test_escaped_ticks_do_not_hide_body(self):
        def prose(link):
            return r'提及 \` ' + link + r' \`'

        for target in ('[@all](mention://all/all)', f'[@乙](mention://agent/{AGENT})'):
            self.invoke('prepare', self.draft(prose(target)), error='授权')
        old = self.draft(prose(LINK), 'old.md')
        self.invoke('prepare', self.draft('删除'), '--before', old, error='丢失')
        wrong = self.draft(prose(LINK.replace('77]', '78]')))
        self.invoke('verify', wrong, wrong, error='引用')

    def test_code_containers_and_hidden_notifications(self):
        direct = f'[DEMO-77]({URL}/issues/{ISSUE})'
        for sample in (f'    {direct}', f'> ```md\n> {direct}\n> ```', f'- ~~~\n  {direct}\n  ~~~'):
            with self.subTest(sample=sample):
                draft = self.draft(sample + '\n\n' + direct)
                self.assertEqual(self.invoke('prepare', draft, '--workspace-url', URL), sample + '\n\n' + LINK)
        broadcast = '[@all](mention://all/all)'
        for text in (f'- 示例\n  ~~~\n  代码\n\n{broadcast}', f'`{broadcast}`', f'    {broadcast}',
                     f'> ~~~\n> 文本\n\n{broadcast}'):
            self.invoke('prepare', self.draft(text), error='授权')

        self.assertEqual(self.invoke('prepare', self.draft('`[示例](mention://issue/UUID)`')),
                         '`[示例](mention://issue/UUID)`')
        hidden = self.draft('- 示例\n  ~~~\n  代码\n\n' + LINK.replace('77]', '78]'))
        self.invoke('verify', hidden, hidden, error='引用')

    def test_edit_cannot_drop_or_demote(self):
        old = self.draft('原文 ' + LINK + LINK, 'old.md')
        draft = self.draft('新增 ' + LINK + f'[DEMO-77]({URL}/issues/{ISSUE})')
        self.invoke('prepare', draft, '--before', old, error='丢失')
        self.assertEqual(self.invoke('prepare', draft, '--before', old, '--workspace-url', URL), '新增 ' + LINK + LINK)
        self.invoke('prepare', self.draft('新增 ' + LINK + '`' + LINK + '`'), '--before', old, error='丢失')

    def test_mismatched_readback(self):
        sent = self.draft(LINK + PROJECT_LINK)
        actual = self.draft(LINK + PROJECT_LINK, 'actual.md')
        self.invoke('verify', sent, actual)
        for wrong in (LINK.replace('77', '78'), LINK.replace(ISSUE, OTHER), LINK.replace('issue', 'project'),
                      f'[DEMO-77]({URL}/issues/{ISSUE})', ''):
            with self.subTest(wrong=wrong):
                self.invoke('verify', sent, self.draft(wrong + PROJECT_LINK, actual), error='引用')
        self.invoke('verify', sent, self.draft('有变动' + LINK + PROJECT_LINK, actual), error='正文')

    def test_identical_bad_links_are_not_evidence(self):
        for wrong in (LINK.replace('77]', '78]'), LINK.replace(ISSUE, 'DEMO-77'),
                      LINK.replace('issue', 'person'), LINK.replace('issue', 'project'),
                      PROJECT_LINK.replace('发布', '错误名称'), LINK.replace(ISSUE, OTHER)):
            with self.subTest(wrong=wrong):
                sent = self.draft(wrong)
                self.invoke('verify', sent, sent, error='引用')

    def test_reject_untrusted_lookup(self):
        self.rows['issue get DEMO-77']['workspace_id'] = OTHER
        self.invoke('link', 'issue', 'DEMO-77', error='工作区')
        self.rows['project list'].append(dict(self.rows['project list'][0], id=OTHER))
        self.invoke('link', 'project', '发布', error='唯一')
        self.invoke('prepare', self.draft(LINK), '--workspace-url', URL + '2', error='工作区')

    def test_no_implicit_notifications(self):
        for kind, label, key in [('member', '甲', USER), ('agent', '乙', AGENT),
                                 ('squad', '丙', SQUAD), ('all', 'all', 'all')]:
            with self.subTest(kind=kind):
                target = f'{kind}/{key}'
                link = f'[@{label}](mention://{target})'
                draft = self.draft(link)
                self.invoke('prepare', draft, error='授权')
                self.assertEqual(self.invoke('prepare', draft, '--allow', target), link)
                self.invoke('verify', draft, draft)
        self.invoke('prepare', self.draft(f'[@甲](mention://member/{OTHER})'),
                    '--allow', f'member/{OTHER}', error='引用')

    def test_task_only_fetches_workspace_details_for_web_links(self):
        env = dict(self.env, MULTICA_TASK_ID='task', MULTICA_WORKSPACE_ID=WS, ROWS=json.dumps(self.rows))

        def prepare(text, *flags):
            return subprocess.run([sys.executable, '-IB', str(SCRIPT), 'prepare', self.draft(text), *flags],
                                  env=env, cwd=self.root, capture_output=True, text=True)

        plain = prepare('正文')
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertFalse((self.root / 'calls').exists())
        draft = f'[DEMO-77]({URL}/issues/DEMO-77)'
        converted = prepare(draft, '--workspace-url', URL)
        self.assertEqual(converted.returncode, 0, converted.stderr)
        self.assertEqual(converted.stdout, LINK)
        self.assertEqual((self.root / 'calls').read_text().splitlines(), ['workspace get', 'issue get DEMO-77'])
        wrong = prepare(draft, '--workspace-url', URL + '2')
        self.assertNotEqual(wrong.returncode, 0)
        self.assertEqual(wrong.stdout, '')

    def test_task_never_falls_back_to_user(self):
        self.env['MULTICA_TASK_ID'] = 'task'
        self.invoke('link', 'issue', 'DEMO-77', error='身份')
        self.assertFalse((self.root / 'calls').exists())
