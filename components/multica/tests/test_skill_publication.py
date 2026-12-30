"""真实打包和发布流程，只在合成的工作区与临时回执上注入故障。"""
from collections import Counter
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
import main
from lib.cli import CommandError
from lib.release_apply import Rollout, plan_package
from lib.skills import PLATFORM, REQUIREMENTS, VERSION_PATH, manifest, skill_receipts, stage_skill


class Cloud:
    server = 'https://fixture.invalid'
    workspace = 'test'
    uid = '00000000-0000-4000-8000-000000000001'

    def __init__(self, root):
        self.config_path = root / 'config.json'
        self.packages = {}
        self.workflows = []
        self.calls = Counter()
        self.agent = {}
        self.fault = None

    def store(self, name, package):
        prior = self.packages.get(name, {})
        revision = prior.get('revision', 0) + 1
        self.packages[name] = dict(id=name, name=name, workspace_id=self.workspace,
                                   revision=revision, updated_at=str(revision), content=package['SKILL.md'],
                                   files=[dict(path=k, content=v) for k, v in package.items() if k != 'SKILL.md'])

    def runtime_name(self, key):
        return '合成执行机'

    def choose_runtime(self):
        return 'rt'

    def for_runtime(self, key):
        return self

    def __call__(self, *args, **kwargs):
        command = args[:2]
        self.calls[command] += 1
        if command == ('skill', 'list'):
            return [{k: row[k] for k in ('id', 'name', 'workspace_id', 'updated_at')}
                    for row in self.packages.values()]
        if command == ('skill', 'get'):
            assert args[3:] == ('--with-content',)
            row = deepcopy(self.packages[args[2]])
            if self.fault:
                self.fault('get', row)
            return row
        if command == ('skill', 'import'):
            assert args[2] == '--file'
            name = Path(args[3]).stem
            assert args[4:] == ('--on-conflict', 'overwrite' if name in self.packages else 'fail')
            with ZipFile(args[3]) as archive:
                self.upload = {key: archive.read(key).decode() for key in archive.namelist()}
                assert len(self.upload) == len(archive.namelist())
            self.store(name, self.upload)
            row = deepcopy(self.packages[name])
            if self.fault:
                self.fault('import', row)
            return {'skill': row}
        if command == ('workflow', 'list'):
            return deepcopy(self.workflows)
        if command == ('workflow', 'get'):
            return deepcopy(next(w for w in self.workflows if w['id'] == args[2]))
        if command == ('squad', 'list'):
            return []
        if command == ('agent', 'list'):
            return [deepcopy(self.agent)] if self.agent else []
        if command == ('agent', 'create'):
            self.agent = dict(id=self.uid, name='合成角色', runtime_id='rt', workspace_id=self.workspace, skills=[])
            return self.agent
        if command == ('agent', 'update'):
            self.agent['description'] = args[-1]
        elif args[:3] == ('agent', 'skills', 'set'):
            self.calls['bind'] += 1
            self.agent['skills'] = [dict(id=name, enabled=True) for name in args[-1].split('=')[1].split(',')]
        elif args[:3] == ('agent', 'skills', 'list'):
            return self.agent['skills']
        else:
            raise AssertionError(args)


class Publication(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.cloud = Cloud(self.root)
        self.sources = {}
        self.add('demo')
        self.output = self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(patch('main.choose_rebind', return_value=((), False)))
        self.enterContext(patch('main.prepare_agents', return_value={'role': (self.cloud, [], None, None, [])}))

    def add(self, name):
        source = self.sources[name] = self.root / name
        (source / 'agents').mkdir(parents=True)
        (source / 'SKILL.md').write_text(f'---\nname: {name}\n---\n合成入口\n')
        (source / VERSION_PATH).write_text('version: 2\n')
        (source / 'empty').write_text('')
        (source / 'run.py').write_text('pass\n')
        (source / 'LICENSE').write_text('测试许可')
        (source / '.hidden').write_text('本机文件')
        (source / 'icon').write_bytes(b'\xff')
        return source

    def existing(self, name='demo', version=1):
        with TemporaryDirectory() as d:
            package = stage_skill(self.sources[name], Path(d) / name)
        package[VERSION_PATH] = f'version: {version}\n'
        self.cloud.store(name, package)

    def run_apply(self, *, answer='y', select=True, bind=True, flow=False):
        def choose(label, changes, **kw):
            for item in changes.values():
                if (label == '工作区 Skill' and select) or (label == 'Agent' and bind):
                    item.selected = item.automatic
                if label == 'Workflow' and flow and item.key == 'kit-general':
                    item.selected = item.automatic
            return False, set()

        roles = {'role': dict(name='合成角色', version=1, workspace_skills=list(self.sources),
                              inherit_runtime_skills=False, forbidden=[])}
        squad = dict(key='squad', name='小队', version=1, id=None, members=[])
        flows = [dict(key=key, name=key, version=1, description='合成发布', steps=[])
                 for key in ('kit-engineering', 'kit-general')]
        with patch('main.choose_group', side_effect=choose), patch('main.read_selection', side_effect=(
                answer if callable(answer) else lambda prompt: answer)):
            main.publish(self.cloud, roles, self.sources, {k: 2 for k in self.sources}, squad, flows)

    @property
    def state(self):
        return skill_receipts(self.cloud)[1]

    def counts(self, imports, bindings):
        self.assertEqual(self.cloud.calls['skill', 'import'], imports)
        self.assertEqual(self.cloud.calls['bind'], bindings)
        self.assertEqual(self.cloud.calls['agent', 'create'], bindings)

    def test_repeat_staging_rechecks_new_nested_exclusions(self):
        source = self.sources['demo']
        initial = stage_skill(source, self.root / 'first')
        excluded = source / 'agents/tests'
        excluded.mkdir()
        (excluded / 'ignored.txt').write_text('不随包发布')
        self.assertEqual(stage_skill(source, self.root / 'second'), initial)
        self.assertFalse((self.root / 'second/agents/tests').exists())

    def test_archive_empty_file_filters_binding_and_steady_cache(self):
        self.run_apply()
        self.counts(1, 1)
        package = self.cloud.upload
        self.assertEqual(set(package), {'SKILL.md', VERSION_PATH, 'empty', 'run.py', 'LICENSE-KIT.txt'})
        self.assertEqual(package['empty'], '')
        self.assertEqual(self.state['skills']['demo']['manifest'], manifest(package))
        self.assertEqual(self.cloud.agent['skills'], [dict(id='demo', enabled=True)])
        reads = self.cloud.calls['skill', 'get']
        path, _ = skill_receipts(self.cloud)
        stamp = path.stat().st_mtime_ns
        self.run_apply()
        self.counts(1, 1)
        self.assertEqual(self.cloud.calls['skill', 'get'], reads)
        self.assertEqual(path.stat().st_mtime_ns, stamp)

    def test_cancel_and_drift_before_confirmation_writes_nothing(self):
        self.existing()
        self.run_apply(answer='n')
        self.counts(0, 0)

        def edit(prompt):
            (self.sources['demo'] / 'empty').write_text('本地修改')
            return 'y'

        def replace(prompt):
            self.cloud.packages['demo']['content'] = '其他人调整'
            return 'y'

        def switch(prompt):
            self.cloud.workspace = 'other'
            return 'y'
        for action in (edit, replace, switch):
            with self.subTest(action=action.__name__), self.assertRaises(CommandError):
                self.run_apply(answer=action)
            self.counts(0, 0)
        self.assertFalse(list(self.root.glob('*.json')))

    def test_legacy_receipt_and_unselected_older_dependency(self):
        self.existing(version=2)
        path, _ = skill_receipts(self.cloud)
        old = dict(id='demo', version=2, updated_at='1')
        path.write_text(json.dumps(dict(server=self.cloud.server, skills={'demo': old})))
        self.cloud.packages['demo']['content'] += '未验证'
        self.run_apply()
        self.assertEqual(self.cloud.calls['skill', 'get'], 1)
        self.counts(0, 0)
        self.existing()
        with self.assertRaises(CommandError):
            self.run_apply(select=False)
        self.counts(0, 0)

    def test_legacy_overwrite_requires_exact_old_record_and_stable_package(self):
        self.existing(version=2)
        package = self.cloud.packages['demo']
        package['content'] += '旧说明'
        path, _ = skill_receipts(self.cloud)
        old = dict(id='demo', version=2, updated_at='1')
        for record in (dict(old, id='other'), dict(old, version=1), dict(old, updated_at='0'),
                       dict(old, manifest='other'), dict(old, revision=1), dict(id='demo')):
            path.write_text(json.dumps(dict(skills={'demo': record})))
            with self.subTest(record=record), self.assertRaises(CommandError):
                self.release_package('demo', self.sources['demo'])
            self.assertEqual(self.state['skills']['demo'], record)

        path.write_text(json.dumps(dict(skills={'demo': old})))
        self.release_package('demo', self.sources['demo'], answer='n')
        self.assertEqual(self.state['skills']['demo'], old)
        package['files'].append(dict(path='online-only', content='保留'))
        with self.assertRaisesRegex(CommandError, '独有文件'):
            self.release_package('demo', self.sources['demo'])
        package['files'].pop()

        def drift(_):
            package['content'] += '确认期间变更'
            return 'y'

        with self.assertRaisesRegex(CommandError, '线上有其他修改'):
            self.release_package('demo', self.sources['demo'], answer=drift)
        self.counts(0, 0)

    def test_each_corrupt_readback_stops_binding_and_retry(self):
        def file(row, key):
            return next(x for x in row['files'] if x['path'] == key)
        for fault in (
                lambda r: r.update(content='敏感正文'),
                lambda r: file(r, 'run.py').update(content='敏感正文'),
                lambda r: r['files'].remove(file(r, 'empty')),
                lambda r: r['files'].append(dict(path='secret', content='敏感正文')),
                lambda r: r['files'].append(file(r, 'empty')),
                lambda r: r['files'].append(dict(path='SKILL.md', content='重复')),
                lambda r: file(r, 'empty').pop('content'),
                lambda r: file(r, VERSION_PATH).update(content='version: 1'),
                lambda r: r.update(id='other'), lambda r: r.update(name='other'),
                lambda r: r.update(workspace_id='other'), lambda r: r.update(revision=42)):
            with self.subTest(line=fault.__code__.co_firstlineno):
                self.cloud.packages.clear()
                self.cloud.calls.clear()
                path, _ = skill_receipts(self.cloud)
                path.unlink(missing_ok=True)
                self.existing()
                def corrupt(event, row):
                    if event == 'get' and self.cloud.calls['skill', 'import']:
                        fault(row)
                self.cloud.fault = corrupt
                with self.assertRaisesRegex(CommandError, '回读清单') as error:
                    self.run_apply()
                self.counts(1, 0)
                self.assertNotIn('demo', self.state['skills'])
                self.assertIn('demo', self.state['pending'])
                self.assertNotIn('敏感正文', str(error.exception) + path.read_text() + self.output.getvalue())
                self.cloud.fault = None
                self.cloud.packages['demo']['content'] = '第三方修改'
                self.run_apply()
                self.counts(1, 0)

    def test_lost_response_partial_batch_and_read_only_recovery(self):
        self.add('second')
        self.add('third')
        def lost(event, row):
            if event == 'import' and row['name'] == 'second':
                raise TimeoutError('私有报错')
        self.cloud.fault = lost
        with self.assertRaisesRegex(CommandError, '结果未知'):
            self.run_apply()
        self.counts(2, 0)
        self.assertEqual(list(self.state['skills']), ['demo'])
        self.assertEqual(list(self.state['pending']), ['second'])
        self.cloud.fault = None
        self.run_apply()
        self.counts(3, 1)
        self.assertEqual(self.state['pending'], {})
        self.assertEqual(set(self.state['skills']), set(self.sources))

    def release_package(self, name, source, version=2, answer='y'):
        # 走全量发布使用的同一条逐包计划、核对、导入及独立回读路径。
        job = Rollout.__new__(Rollout)
        job.client, job.sources, job.flows = self.cloud, {name: source}, {}
        job.path, job.receipts = skill_receipts(self.cloud)
        job.before, job.check = None, Mock()
        job.live_agents = {row['id']: row for row in self.cloud('agent', 'list')}
        rows = self.cloud('skill', 'list')
        change = plan_package(self.cloud, rows, name, source, version, job.receipts)
        job.packages = {name: change}
        job.facts = {}
        if change.selected and name == REQUIREMENTS:
            job.check_requirements_writer()
        if change.selected and (answer(None) if callable(answer) else answer) == 'y':
            job.package(name)

    def test_requirements_refresh_is_limited_to_the_approved_v2_manifests(self):
        from lib import skills
        # 已部署原包与同日核定包。后续升版不得复用这条同版修订路径。
        original = 'aa5ba82f2ad3f2909ba25e1856a186878f5227d28cef8895adbadbe9e3d83814'
        target = 'c1a19e3879afcb501436f03461a2b20209eff9347eda14741c86d9754f3a4487'
        skills.check_requirements_refresh(2, 2, original, target)
        with self.assertRaises(CommandError):
            skills.check_requirements_refresh(2, 2, target, original)

    def test_registered_requirements_package_upgrades_once_and_rejects_drift(self):
        from lib import skills
        name = skills.REQUIREMENTS
        source = skills.KIT / skills.load_json(skills.CONFIG / 'workspace-skills.json')[name]
        package = stage_skill(source, self.root / name)
        self.assertEqual(set(package), {'SKILL.md', VERSION_PATH, 'references/reassessment.md', 'scripts/reassess.py'})
        version = skills.skill_version(package[VERSION_PATH])
        self.assertGreater(version, 2)
        with self.assertRaises(CommandError):
            skills.check_requirements_refresh(2, version, skills.REQUIREMENTS_PAIR[1], manifest(package))
        self.cloud.store(name, {**package, VERSION_PATH: 'version: 2\n'})
        self.release_package(name, source, version)
        self.assertEqual(self.cloud.upload, package)
        self.release_package(name, source, version)
        self.cloud.store(name, dict(package, extra='未核定内容'))
        with self.assertRaisesRegex(CommandError, '正向范围'):
            self.release_package(name, source, version)
        self.counts(1, 0)

    def test_requirements_upgrade_without_operator_preserves_receipt_on_retry(self):
        from lib import maintenance_delivery as delivery
        source = self.add(REQUIREMENTS)
        self.existing(REQUIREMENTS, 1)
        root = self.root / 'absent'
        with patch.object(delivery, 'operator_data', return_value=root), patch.object(delivery, 'admin_publication') as admin:
            self.release_package(REQUIREMENTS, source)
            self.release_package(REQUIREMENTS, source)
            admin.assert_not_called()
        self.counts(1, 0)
        self.assertFalse(root.exists())
        self.assertEqual(self.state['skills'][REQUIREMENTS]['version'], 2)

    def test_requirements_upgrade_detects_operator_before_any_import(self):
        from lib import maintenance_delivery as delivery
        source = self.add(REQUIREMENTS)
        self.existing(REQUIREMENTS, 1)
        self.cloud.agent = dict(id='operator', skills=[], workspace_id=self.cloud.workspace,
                                description='[workbench agent key: multica-operator-p version: 1]')
        with patch.object(delivery, 'preview_requirements_ledger', side_effect=CommandError('原运维目录')):
            with self.assertRaisesRegex(CommandError, '原运维目录'):
                self.release_package(REQUIREMENTS, source)
        self.counts(0, 0)

    def test_requirements_upgrade_stops_if_ledger_appears_after_plan(self):
        from lib import maintenance_delivery as delivery
        source = self.add(REQUIREMENTS)
        self.existing(REQUIREMENTS, 1)
        ledger = self.root / f'maintenance-{self.cloud.workspace}.sqlite3'

        def confirm(_):
            ledger.touch()
            return 'y'

        with patch.object(delivery, 'operator_data', return_value=self.root):
            with self.assertRaisesRegex(CommandError, '运维登记在盘点后发生变化'):
                self.release_package(REQUIREMENTS, source, answer=confirm)
        self.counts(0, 0)

    def requirements_refresh(self):
        from contextlib import nullcontext
        from lib import maintenance_delivery, skills
        name = skills.REQUIREMENTS
        self.sources.clear()
        source = self.add(name)
        self.existing(name, 2)
        with TemporaryDirectory() as directory:
            old = stage_skill(source, Path(directory) / name)
        (source / 'run.py').write_text('pass  # 核实首次时间')
        with TemporaryDirectory() as directory:
            new = stage_skill(source, Path(directory) / name)
        self.enterContext(patch.object(skills, 'REQUIREMENTS_PAIR', (manifest(old), manifest(new))))
        self.enterContext(patch.object(maintenance_delivery, 'preview_requirements_ledger'))
        self.enterContext(patch.object(maintenance_delivery, 'admin_publication',
                                       return_value=nullcontext(), create=True))
        def refresh(answer='y'):
            self.release_package(name, source, answer=answer)
        return name, old, new, refresh

    def test_requirements_refresh_is_explicit_isolated_and_forward_only(self):
        name, old, new, refresh = self.requirements_refresh()
        self.run_apply()
        refresh('n')
        self.counts(0, 0)
        refresh()
        refresh()
        self.assertEqual(self.cloud.upload, new)
        (self.sources[name] / 'run.py').write_text(old['run.py'])
        with self.assertRaisesRegex(CommandError, '正向范围'):
            refresh()
        self.counts(1, 0)

    def test_requirements_refresh_stops_on_drift_or_missing_ledger(self):
        from lib import maintenance_delivery
        name, old, _, refresh = self.requirements_refresh()
        with patch.object(maintenance_delivery, 'admin_publication', None), self.assertRaises(CommandError):
            refresh()
        def drift(_):
            self.cloud.store(name, dict(old, extra='other'))
            return 'y'
        with self.assertRaises(CommandError):
            refresh(drift)
        with self.assertRaises(CommandError):
            refresh()
        self.counts(0, 0)

    def test_requirements_lost_response_confirms_exact_receipt_only(self):
        name, _, new, refresh = self.requirements_refresh()
        def lost(event, row):
            if event == 'import':
                raise TimeoutError()
        self.cloud.fault = lost
        with self.assertRaises(CommandError):
            refresh()
        self.assertIn(name, self.state['pending'])
        self.cloud.fault = None
        self.cloud.packages[name]['content'] += 'other'
        with self.assertRaises(CommandError):
            refresh()
        self.cloud.packages[name]['content'] = new['SKILL.md']
        refresh()
        self.assertFalse(self.state['pending'])
        self.counts(1, 0)

    def test_refresh_and_pending_overwrite_cannot_erase_conflict(self):
        self.sources.clear()
        source = self.add(PLATFORM)
        self.run_apply(bind=False)
        (source / 'run.py').write_text('print(42)\n')
        self.release_package(PLATFORM, source, answer='n')
        self.counts(1, 0)
        def lost(event, row):
            if event == 'get' and self.cloud.calls['skill', 'import'] == 2:
                raise CommandError('读取失败')
        self.cloud.fault = lost
        with self.assertRaisesRegex(CommandError, '回读清单'):
            self.release_package(PLATFORM, source)
        self.counts(2, 0)
        self.cloud.fault = None
        self.cloud.packages[PLATFORM]['content'] = '他人修改'
        with self.assertRaises(CommandError):
            self.release_package(PLATFORM, source)
        self.counts(2, 0)
        self.assertEqual(self.cloud.packages[PLATFORM]['content'], '他人修改')

    def waiting_workspace(self, version=1, *, transfer=False):
        self.sources.clear()
        self.add(PLATFORM)
        self.existing(PLATFORM, version)
        self.cloud.workflows = [dict(id=self.cloud.uid, workspace_id=self.cloud.workspace,
                                     name='kit-general', project_ids=['project'], steps=[],
                                     description='[workbench workflow key: kit-general]')]
        if transfer:
            self.cloud.workflows[0]['description'] = '[workbench wait transfer: original]\n' + self.cloud.workflows[0]['description']
        return {self.cloud.uid: ['original']}

    def test_transfer_requires_separate_import_and_rechecks_before_receipt(self):
        waiting = self.waiting_workspace(transfer=True)
        with patch('main.check_release_window', return_value=waiting):
            with self.assertRaisesRegex(CommandError, '单独发布'):
                self.run_apply()
        self.counts(0, 0)
        with patch('main.check_release_window', side_effect=[waiting, {}]) as window:
            with self.assertRaisesRegex(CommandError, '接管复核'):
                self.run_apply(bind=False)
        self.assertEqual(window.call_count, 2)
        self.counts(1, 0)
        self.assertNotIn(PLATFORM, self.state['skills'])
        self.assertIn(PLATFORM, self.state['pending'])
        with patch('main.check_release_window', side_effect=[waiting, {}]):
            with self.assertRaisesRegex(CommandError, '接管清单'):
                self.run_apply(bind=False)
        self.assertIn(PLATFORM, self.state['pending'])
        with patch('main.check_release_window', return_value=waiting) as window:
            self.run_apply(bind=False)
        self.assertEqual(window.call_count, 2)
        self.assertFalse(self.state['pending'])
        self.assertEqual(self.state['skills'][PLATFORM]['manifest'], manifest(self.cloud.upload))
        self.counts(1, 0)

    def test_transfer_verifies_original_object_again_after_import(self):
        waiting = self.waiting_workspace(transfer=True)

        def drift(event, row):
            if event == 'get' and self.cloud.calls['skill', 'import']:
                # 首次回读已取得快照，接管前内容又变，时间和修订保持不变。
                self.cloud.packages[PLATFORM]['content'] += ' drift'

        self.cloud.fault = drift
        with patch('main.check_release_window', return_value=waiting):
            with self.assertRaisesRegex(CommandError, '接管复核'):
                self.run_apply(bind=False)
        self.counts(1, 0)
        self.assertFalse(self.state['skills'])
        self.assertIn(PLATFORM, self.state['pending'])

    def test_bound_flow_checks_unselected_package_and_drift_after_confirmation(self):
        self.waiting_workspace(version=2)
        current = deepcopy(self.cloud.packages)
        for fault in ('missing', 'create', 'newer', 'different', 'after'):
            with self.subTest(fault=fault):
                self.cloud.packages = deepcopy(current)
                if fault in ('missing', 'create'):
                    self.cloud.packages.clear()
                elif fault == 'newer':
                    self.existing(PLATFORM, 3)
                elif fault == 'different':
                    self.cloud.packages[PLATFORM]['files'].pop()

                def confirm(prompt):
                    if fault == 'after':
                        self.cloud.packages[PLATFORM]['content'] += ' 同修订被编辑'
                    return 'y'

                with patch('main.check_release_window', return_value={}), patch('main.apply_workflow') as publish:
                    with self.assertRaisesRegex(CommandError, '操作包|重新预览'):
                        self.run_apply(bind=False, select=fault == 'create', flow=True, answer=confirm)
                    publish.assert_not_called()
                self.counts(0, 0)

    def test_bound_flow_rechecks_cached_package_without_transfers(self):
        self.waiting_workspace()
        with patch('main.check_release_window', return_value={}):
            self.run_apply(bind=False)
            self.cloud.packages[PLATFORM]['files'].pop()
            with self.assertRaisesRegex(CommandError, '重新预览'):
                self.run_apply(select=False, bind=False, flow=True)
        self.assertNotIn(PLATFORM, self.state['skills'])
        self.assertEqual(self.cloud.calls['workflow', 'update'], 0)
        self.counts(1, 0)

    def test_empty_general_cannot_gain_projects_during_status_check(self):
        self.waiting_workspace(version=2)
        flow, = self.cloud.workflows
        flow['project_ids'] = []

        def bind(*args):
            flow['project_ids'] = ['new']
            return {}

        with patch('lib.workflow.resolve_statuses', side_effect=bind) as window:
            with self.assertRaisesRegex(CommandError, '项目关联'):
                self.run_apply(select=False, bind=False, flow=True)
        window.assert_called_once()
        self.counts(0, 0)
        self.assertEqual(self.cloud.calls['workflow', 'update'], 0)

    def test_empty_project_list_still_requires_package_at_final_write(self):
        self.waiting_workspace(version=2)
        self.cloud.workflows[0]['project_ids'] = []

        def drift(*args):
            self.cloud.packages[PLATFORM]['content'] += ' 同修订漂移'
            return {}

        with patch('lib.workflow.resolve_statuses', side_effect=drift) as window:
            with self.assertRaisesRegex(CommandError, '操作包'):
                self.run_apply(select=False, bind=False, flow=True)
        window.assert_called_once()
        self.counts(0, 0)
        self.assertEqual(self.cloud.calls['workflow', 'update'], 0)

    def test_workflow_rereads_package_after_final_status_check(self):
        self.waiting_workspace()

        def drift(*args):
            self.cloud.packages[PLATFORM]['content'] += ' 导入后同修订漂移'
            return {}

        with patch('main.check_release_window', return_value={}), patch(
                'lib.workflow.resolve_statuses', side_effect=drift) as window:
            with self.assertRaisesRegex(CommandError, '操作包'):
                self.run_apply(bind=False, flow=True)
        window.assert_called_once()
        self.counts(1, 0)
        self.assertEqual(self.cloud.calls['workflow', 'update'], 0)
        self.assertNotIn(PLATFORM, self.state['skills'])

    def test_flow_only_transfer_rechecks_cached_package_before_workflow(self):
        waiting = self.waiting_workspace(transfer=True)
        with patch('main.check_release_window', return_value=waiting):
            self.run_apply(bind=False)
            self.cloud.packages[PLATFORM]['content'] += ' drift'
            with patch('main.apply_workflow') as publish:
                with self.assertRaisesRegex(CommandError, '重新预览'):
                    self.run_apply(select=False, bind=False, flow=True)
                publish.assert_not_called()
        self.assertNotIn(PLATFORM, self.state['skills'])
        self.counts(1, 0)

    def test_cached_dependency_is_reread_even_when_timestamp_unchanged(self):
        self.run_apply(bind=False)
        self.counts(1, 0)
        self.cloud.packages['demo']['content'] += '人工编辑'
        with self.assertRaisesRegex(CommandError, '重新预览'):
            self.run_apply()
        self.counts(1, 0)

        self.assertNotIn('demo', self.state['skills'])
        reads = self.cloud.calls['skill', 'get']
        self.run_apply(select=False, bind=False)
        self.assertEqual(self.cloud.calls['skill', 'get'], reads + 1)
        self.counts(1, 0)

    def test_recovery_rechecks_after_other_imports_without_agent(self):
        self.sources.clear()
        self.add('second')

        def lost(event, row):
            if event == 'import':
                raise TimeoutError()

        self.cloud.fault = lost
        with self.assertRaisesRegex(CommandError, '结果未知'):
            self.run_apply(bind=False)
        pending = self.state['pending']['second']
        self.add('first')
        trace = []

        def drift(event, row):
            trace.append((event, row['name']))
            if event == 'import' and row['name'] == 'first':
                self.cloud.packages['second'].update(content='他人修改', revision=2, updated_at='2')

        self.cloud.fault = drift
        with self.assertRaisesRegex(CommandError, '查回'):
            self.run_apply(bind=False)
        self.counts(2, 0)
        self.assertEqual(self.state['pending']['second'], pending)
        self.assertEqual(set(self.state['skills']), {'first'})
        self.assertNotIn('已补回执', self.output.getvalue())
        self.assertIn(('get', 'second'), trace[trace.index(('import', 'first')) + 1:])
        self.cloud.fault = None
        self.run_apply(bind=False)
        self.counts(2, 0)
        self.assertEqual(self.state['pending']['second'], pending)

    def test_recovery_checks_same_revision_drift_when_sorted_before_import(self):
        def lost(event, row):
            if event == 'import':
                raise TimeoutError()

        self.cloud.fault = lost
        with self.assertRaises(CommandError):
            self.run_apply(bind=False)
        self.add('later')

        def drift(event, row):
            if event == 'import' and row['name'] == 'later':
                self.cloud.packages['demo']['content'] = '同修订变化'

        self.cloud.fault = drift
        with self.assertRaisesRegex(CommandError, '查回'):
            self.run_apply(bind=False)
        self.counts(2, 0)
        self.assertIn('demo', self.state['pending'])
        self.assertEqual(set(self.state['skills']), {'later'})

    def test_invalid_details_invalidate_only_affected_proof(self):
        self.add('other')
        self.run_apply(bind=False)
        original = self.state['skills']['other']
        self.cloud.packages['demo']['files'].append(dict(path='SKILL.md', content='重复'))
        with self.assertRaises(CommandError):
            self.run_apply()
        self.assertEqual(self.state['skills'], {'other': original})
        self.counts(2, 0)

    def test_no_blind_create_after_timeout_without_visible_object(self):
        def vanished(event, row):
            if event == 'import':
                self.cloud.packages.clear()
                raise TimeoutError()
        self.cloud.fault = vanished
        with self.assertRaisesRegex(CommandError, '结果未知'):
            self.run_apply()
        self.cloud.fault = None
        self.run_apply()
        self.counts(1, 0)
        self.assertIn('demo', self.state['pending'])

    def test_wrong_import_identity_and_replacement_before_retry(self):
        self.existing()
        def wrong(event, row):
            if event == 'import':
                row['id'] = 'swapped'
        self.cloud.fault = wrong
        with self.assertRaisesRegex(CommandError, '结果未知'):
            self.run_apply()
        self.cloud.fault = None
        self.cloud.packages['other'] = dict(self.cloud.packages.pop('demo'), id='other')
        self.run_apply()
        self.counts(1, 0)
        self.assertEqual(self.state['pending']['demo']['id'], 'demo')

    def test_changed_before_binding_invalidates_just_saved_receipt(self):
        self.add('second')
        def drift(event, row):
            if event == 'import' and row['name'] == 'second':
                self.cloud.packages['demo']['content'] = '外部变化'
        self.cloud.fault = drift
        with self.assertRaisesRegex(CommandError, '绑定前'):
            self.run_apply()
        self.counts(2, 0)
        self.assertEqual(list(self.state['skills']), ['second'])
        self.assertEqual(list(self.state['pending']), ['demo'])
        self.run_apply()
        self.counts(2, 0)

    def test_same_version_refresh_rechecks_despite_prior_receipt(self):
        self.sources.clear()
        source = self.add(PLATFORM)
        self.run_apply(bind=False)
        (source / 'run.py').write_text('print(42)\n')
        self.run_apply()
        with self.assertRaisesRegex(CommandError, '依赖操作包同版更新'):
            self.run_apply(bind=False, flow=True)
        self.counts(1, 0)
        self.release_package(PLATFORM, source)
        self.counts(2, 0)
        self.assertEqual(self.cloud.upload['run.py'], 'print(42)\n')
        self.release_package(PLATFORM, source)
        self.counts(2, 0)
        self.cloud.packages[PLATFORM]['files'].append(dict(path='legacy', content='保留'))
        with self.assertRaises(CommandError):
            self.release_package(PLATFORM, source)
        self.counts(2, 0)

    def test_trusted_receipt_does_not_hide_agent_or_file_conflicts(self):
        self.run_apply(bind=False)
        role = dict(name='合成角色', version=2, workspace_skills=['demo'])
        agent = dict(id=self.cloud.uid, name=role['name'], workspace_id=self.cloud.workspace, runtime_bound=True,
                     description='[workbench agent key: role version: 1]')
        squad = dict(key='squad', name='小队', version=1, id=None, members=[])

        def inspect(**overrides):
            self.cloud.agent = dict(agent, **overrides)
            return main.inspect_workspace(self.cloud, {'role': role}, {'demo': 2}, self.state,
                                          squad, [], sources=self.sources)[:2]

        (self.sources['demo'] / 'run.py').write_text('print(42)\n')
        self.assertEqual(inspect()[1]['role'].action, '随全量升级')
        for fields, reason in ((dict(description='未登记'), '缺少 Kit 登记'),
                               (dict(archived_at='old'), '归档'), (dict(enabled=False), '停用'),
                               (dict(runtime_bound=False), '未绑定')):
            change = inspect(**fields)[1]['role']
            self.assertEqual(change.action, '受阻')
            self.assertIn(reason, change.reason)
        (self.sources['demo'] / 'empty').unlink()
        change = inspect()[0]['demo']
        self.assertEqual(change.action, '受阻')
        self.assertIn('独有文件', change.reason)
        self.counts(1, 0)

    def test_colliding_local_names_stop_before_import(self):
        (self.sources['demo'] / 'LICENSE-KIT.txt').write_text('另一个文件')
        self.run_apply()
        self.counts(0, 0)
        self.assertFalse(skill_receipts(self.cloud)[0].exists())

    def test_workspace_and_cache_drift_cancel_batch(self):
        self.existing(version=2)

        def change_receipt(prompt):
            path, _ = skill_receipts(self.cloud)
            path.write_text(json.dumps({'skills': {'other': {'version': 2}}}))
            return 'y'
        with self.assertRaisesRegex(CommandError, '回执已变化'):
            self.run_apply(answer=change_receipt)
        self.counts(0, 0)
        self.assertIn('other', self.state['skills'])
        self.cloud.workspace = 'new'
        self.assertFalse(skill_receipts(self.cloud)[0].exists())
        self.run_apply()
        self.counts(0, 0)


    def test_matching_legacy_version_gets_proof_only_on_confirmed_binding(self):
        self.existing(version=2)
        path, _ = skill_receipts(self.cloud)
        old = dict(id='demo', version=2, updated_at='1')
        path.write_text(json.dumps(dict(server=self.cloud.server, skills={'demo': old})))
        self.run_apply(answer='n')
        self.counts(0, 0)
        self.assertEqual(self.state['skills']['demo'], old)
        self.run_apply()
        self.counts(0, 1)
        self.assertIn('manifest', self.state['skills']['demo'])
        reads = self.cloud.calls['skill', 'get']
        self.run_apply()
        self.counts(0, 1)
        self.assertEqual(self.cloud.calls['skill', 'get'], reads)
