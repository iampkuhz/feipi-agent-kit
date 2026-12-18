"""实际接管指纹、原帖及发布回执共用隔离夹具，禁止访问真实工作区。"""
from contextlib import ExitStack
from copy import deepcopy
import unittest

import test_skill_publication as publication
import test_wait_transfer as transfer
from lib.cli import CommandError
from lib.skills import PLATFORM


class TransferPublication(unittest.TestCase):
    def exercise(self, mode, fault, stack):
        wait = transfer.Transfer()
        app = publication.Publication()
        stack.callback(wait.doCleanups)
        stack.callback(app.doCleanups)
        wait.setUp()
        app.setUp()
        marker = wait.plan()['before']
        wait.flow.update(name='kit-engineering', description=marker + '\n' + wait.before['description'])
        original = deepcopy(wait.flow)
        changed = False

        class Workspace(publication.Cloud):
            def __call__(self, *args, **kwargs):
                if args[:2] == ('issue', 'comment'):
                    return [deepcopy(wait.post)]
                if args[0] == 'issue':
                    if changed and args[:2] == ('issue', 'list'):
                        if fault == 'during':
                            wait.flow['description'] = wait.before['description']
                        if fault == 'package':
                            self.packages[PLATFORM]['content'] += ' 取件后变化'
                    return deepcopy(wait.read(*args))
                if changed and args[:2] == ('workflow', 'get'):
                    if fault == 'unreadable':
                        raise TimeoutError()
                    if fault == 'detail':
                        return dict(wait.flow, project_ids=[])
                return super().__call__(*args, **kwargs)

        cloud = app.cloud = Workspace(app.root)
        cloud.workspace = wait.read.workspace
        cloud.workflows = [wait.flow]
        app.sources.clear()
        app.add(PLATFORM)
        app.existing(PLATFORM, 2 if mode == 'refresh' else 1)
        cloud.packages[PLATFORM]['content'] += ' 旧入口'
        if mode == 'recover':
            def lose(event, row):
                if event == 'import':
                    raise TimeoutError()

            cloud.fault = lose
            with self.assertRaisesRegex(CommandError, '结果未知'):
                app.run_apply(bind=False)
            self.assertIn(PLATFORM, app.state['pending'])

        def drift(event, row):
            nonlocal changed
            if changed or event != ('get' if mode == 'recover' else 'import'):
                return
            # 查回时预览先取件一次，待发布窗口通过后才改变远端。
            if mode == 'recover' and cloud.calls['workflow', 'list'] < lists + 2:
                return
            changed = True
            if fault == 'withdraw':
                wait.flow['description'] = wait.before['description']
            elif fault == 'steps':
                wait.flow['steps'][3]['instructions'] += ' 变化'
            elif fault == 'unbind':
                wait.flow['project_ids'] = []

        lists = cloud.calls['workflow', 'list']
        cloud.fault = drift
        if fault == 'clean':
            app.run_apply(bind=False, refresh=mode == 'refresh')
        else:
            with self.assertRaises(CommandError):
                app.run_apply(bind=False, refresh=mode == 'refresh')
            self.assertTrue(changed)
            self.assertFalse(app.state['skills'])
            self.assertIn(PLATFORM, app.state['pending'])
            self.assertNotIn('已补回执', app.output.getvalue())
            self.assertNotIn('工作区 Skill  升级', app.output.getvalue())
            app.counts(1, 0)
            if fault == 'unbind':
                # 项目消失时即使下次预检没有发现等待，也不能丢掉上次的接管条件。
                with self.assertRaises(CommandError):
                    app.run_apply(bind=False)
                self.assertIn(PLATFORM, app.state['pending'])
            cloud.fault = None
            changed = False
            wait.flow.update(deepcopy(original))
            if fault == 'package':
                cloud.packages[PLATFORM]['content'] = cloud.upload['SKILL.md']
            app.run_apply(bind=False)
        app.counts(1, 0)
        self.assertFalse(app.state['pending'])
        self.assertIn(PLATFORM, app.state['skills'])
        self.assertFalse(wait.w.writes)

    def check_mode(self, mode):
        for fault in ('clean', 'withdraw', 'steps', 'unbind', 'detail', 'unreadable', 'during', 'package'):
            with self.subTest(fault=fault), ExitStack() as stack:
                self.exercise(mode, fault, stack)

    def test_upgrade_rechecks_transfer(self):
        self.check_mode('import')

    def test_refresh_rechecks_transfer(self):
        self.check_mode('refresh')

    def test_recovery_rechecks_transfer_without_resending(self):
        self.check_mode('recover')
