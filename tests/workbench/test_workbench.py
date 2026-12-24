"""验证切换与回收的边界，全部使用临时 HOME/源码。"""
import importlib.util
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
from unittest.mock import patch

directory = Path(__file__).resolve().parents[2]/'scripts/workbench'
sys.path.insert(0, str(directory))
spec = importlib.util.spec_from_file_location('workbench', directory/'main.py')
wb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wb)


class Recovery(unittest.TestCase):
    def test_multica_is_not_a_standalone_component(self):
        for action in ('install', 'doctor'):
            with self.subTest(action=action):
                result = subprocess.run(
                    [str(wb.ROOT/'workbench'), action, 'multica'],
                    capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("invalid choice: 'multica'", result.stderr)

    def test_service_does_not_forward_unlisted_operations(self):
        with patch.object(wb, 'run') as run:
            for component, args in (
                ('multica', ['start']), ('startup', ['run-services']), ('litellm', []),
                ('litellm', ['logs', 'litellm']), ('searxng', ['status', 'extra']),
            ):
                with self.subTest(component=component, args=args), self.assertRaises(ValueError):
                    wb.service(component, args)
            run.assert_not_called()

    def test_openclaw_up_uses_native_service_and_waits_on_its_local_port(self):
        for installed, state, operation in [(False, 'stopped', 'install'),
                                            (True, 'stopped', 'start'),
                                            (True, 'running', None)]:
            with self.subTest(operation=operation), patch.object(wb, 'openclaw_status') as status, \
                    patch.object(wb, 'run') as run, patch.object(wb, 'wait_service') as wait:
                status.return_value = {
                    'gateway': {'bindMode': 'loopback', 'port': 18790},
                    'service': {'command': {'sourcePath': 'exists'} if installed else None,
                                'runtime': {'status': state}},
                }
                wb.service('openclaw', ['up'])
                if operation:
                    run.assert_called_once_with(wb.openclaw_gateway(operation), timeout=60)
                else:
                    run.assert_not_called()
                wait.assert_called_once_with('openclaw', 'http://127.0.0.1:18790/readyz', seconds=45)

    def test_openclaw_down_confirms_native_stop(self):
        with patch.object(wb, 'run') as run:
            wb.service('openclaw', ['down'])
        run.assert_called_once_with(wb.openclaw_gateway('stop', '--force'), timeout=60)

    def test_startup_failure_restores_managed_plist(self):
        with tempfile.TemporaryDirectory(prefix='feipi startup ') as scratch:
            root = Path(scratch); runtime = root/'runtime'; home = root/'home'
            script = runtime/'services/tools/runtime/startup.py'
            script.parent.mkdir(parents=True); script.write_text('fixture')
            agents = home/'Library/LaunchAgents'
            agents.mkdir(parents=True)
            plist = agents/'com.feipi.podman-services.plist'
            plist.write_text('original')

            def fail_after_writing(_):
                plist.write_text('changed')
                raise subprocess.CalledProcessError(1, 'install')

            with patch.object(wb, 'HOME', home), patch.object(wb, 'RUNTIME', runtime), \
                    patch.object(wb, 'run', side_effect=fail_after_writing), \
                    self.assertRaises(subprocess.CalledProcessError):
                wb.service('startup', ['install'])
            self.assertEqual(plist.read_text(), 'original')

    def test_mac_doctor_detects_installed_nvm_node_outside_inherited_path(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory(prefix='feipi nvm doctor ') as scratch:
            home = Path(scratch); nvm = home/'.nvm'; nvm.mkdir(); (nvm/'nvm.sh').write_text('fixture')
            runtime = home/'runtime'; target = runtime/'mac/zsh/.zshrc'
            target.parent.mkdir(parents=True); target.write_bytes((wb.ROOT/'components/mac/zsh/.zshrc').read_bytes())
            (home/'.zshrc').symlink_to(target)
            state = home/'state'; state.mkdir(); (state/'mac.json').write_text('{}')
            with patch.object(wb, 'HOME', home), patch.object(wb, 'RUNTIME', runtime), \
                    patch.object(wb, 'STATE', state), patch.object(wb, 'differences', return_value=[]), \
                    patch.dict(wb.os.environ, {'NVM_DIR': str(nvm)}), \
                    patch.object(wb.shutil, 'which', side_effect=lambda name, **kwargs: None if name == 'node' else '/mock/'+name), \
                    patch.object(wb.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='/nvm/bin/node\nv26.13.1\n11.20.0\n')) as run, \
                    patch('builtins.print'):
                self.assertEqual(wb.doctor('mac'), 0)
                self.assertEqual(run.call_args.args[0], ['bash', str(wb.ROOT/'components/mac/bootstrap/environment.sh'), 'check'])

    def test_mac_doctor_finds_homebrew_tools_outside_ssh_path(self):
        with tempfile.TemporaryDirectory(prefix='feipi ssh doctor ') as scratch:
            home = Path(scratch); runtime = home/'runtime'; target = runtime/'mac/zsh/.zshrc'
            target.parent.mkdir(parents=True); target.write_bytes((wb.ROOT/'components/mac/zsh/.zshrc').read_bytes())
            (home/'.zshrc').symlink_to(target)
            state = home/'state'; state.mkdir(); (state/'mac.json').write_text('{}')
            def which(name, path=None):
                if name in ['brew', 'nvim', 'podman']:
                    return '/opt/homebrew/bin/'+name if path and '/opt/homebrew/bin' in path.split(':') else None
                return '/usr/bin/'+name
            with patch.object(wb, 'HOME', home), patch.object(wb, 'RUNTIME', runtime), \
                    patch.object(wb, 'STATE', state), patch.object(wb, 'differences', return_value=[]), \
                    patch.object(wb.shutil, 'which', side_effect=which), patch('builtins.print'):
                self.assertEqual(wb.doctor('mac'), 0)

    def test_mac_doctor_accepts_canonical_target_under_home_alias(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            home = root/'home'; home.mkdir()
            alias = root/'home-alias'; alias.symlink_to(home)
            runtime = alias/'.local/share/feipi-workbench'
            target = runtime/'mac/zsh/.zshrc'
            target.parent.mkdir(parents=True); target.write_bytes((wb.ROOT/'components/mac/zsh/.zshrc').read_bytes())
            (home/'.zshrc').symlink_to(target.resolve())
            state = root/'state'; state.mkdir(); (state/'mac.json').write_text('{}')
            with patch.object(wb, 'HOME', alias), patch.object(wb, 'RUNTIME', runtime), \
                 patch.object(wb, 'STATE', state), patch.object(wb, 'differences', return_value=[]), \
                 patch.object(wb.shutil, 'which', return_value='/mock/bin'), patch('builtins.print'):
                self.assertEqual(wb.doctor('mac'), 0)

    def test_mac_install_only_runs_software_stages_for_full_and_rejects_conflicts_first(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); home = root/'home'; home.mkdir()
            source = root/'components/mac/zsh/.zshrc'
            target = home/'.zshrc'
            source.parent.mkdir(parents=True)
            source.write_text('export EDITOR=nvim\n')
            pairs = {'zsh/.zshrc': (source, target)}
            with patch.object(wb, 'ROOT', root), patch.object(wb, 'HOME', home), \
                 patch.object(wb, 'run') as run, patch.object(wb, 'STATE', root/'state'), \
                 patch.object(wb, 'RUNTIME', root/'runtime'), patch.object(wb, 'snapshot') as publish, \
                 patch.object(wb, 'mappings', return_value=pairs), patch.object(wb, 'receipt'), patch('builtins.print'):
                snapshot = root/'runtime/mac'
                stow = ['stow', '--dir', snapshot.resolve(), '--target', home.resolve(), '--no-folding']
                (home/'bin').mkdir()
                publish_steps = [
                    [*stow, '--simulate', 'dotfiles'],
                    [*stow, 'dotfiles'],
                    [wb.sys.executable, root/'runtime/mac/bootstrap/env-history.py', 'install'],
                ]
                wb.install('mac')
                self.assertEqual([entry.args[0] for entry in run.call_args_list], publish_steps)
                run.reset_mock()
                wb.install('mac', full=True)
                self.assertEqual([entry.args[0] for entry in run.call_args_list], [
                    ['bash', root/'components/mac/bootstrap/run.sh'], *publish_steps])
                self.assertEqual(publish.call_args.args[2][source], Path('dotfiles/.zshrc'))
                self.assertEqual(run.call_args_list[1].kwargs['env']['HOME'], str(snapshot.resolve()))
                run.reset_mock()
                target.write_text('local configuration')
                for full in (False, True):
                    with self.assertRaisesRegex(ValueError, '内容不同'):
                        wb.install('mac', full=full)
                run.assert_not_called()

    def test_mac_upgrade_does_not_read_or_publish_dotfiles(self):
        for scope in ([], ['brew'], ['tools'], ['apps']):
            with self.subTest(scope=scope), patch.object(sys, 'argv', ['workbench', 'upgrade', 'mac', *scope]), \
                    patch.object(wb, 'run') as run, patch.object(wb, 'mappings') as mappings:
                self.assertEqual(wb.main(), 0)
                run.assert_called_once_with(['bash', wb.ROOT/'components/mac/bootstrap/run.sh', *scope])
                mappings.assert_not_called()

    def test_mac_install_missing_stow_does_not_start_software_install(self):
        with patch.object(sys, 'argv', ['workbench', 'install', 'mac']), patch.object(sys, 'platform', 'darwin'), \
                patch.object(wb.os, 'getuid', return_value=501), patch.object(wb, 'install') as install, \
                patch.object(wb.shutil, 'which', side_effect=lambda name: None if name == 'stow' else name):
            with self.assertRaisesRegex(ValueError, 'stow.*--full'):
                wb.main()
            install.assert_not_called()

    def test_openclaw_install_rolls_back_files_when_deployment_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            live = root/'openclaw.json'
            live.write_text('previous configuration')

            def failed_deployment(command):
                self.assertEqual(command, ['bash', root/'components/openclaw/scripts/deploy.sh', '--yes'])
                live.write_text('new configuration')
                raise subprocess.CalledProcessError(1, command)

            with patch.object(wb, 'ROOT', root), patch.object(wb, 'HOME', root), \
                 patch.object(wb, 'STATE', root/'state'), \
                 patch.object(wb, 'mappings', return_value={'openclaw.json': (root/'source', live)}), \
                 patch.object(wb, 'run', side_effect=failed_deployment), patch('builtins.print'), \
                 self.assertRaises(subprocess.CalledProcessError):
                wb.install('openclaw')
            self.assertEqual(live.read_text(), 'previous configuration')

    def test_targeted_skill_publish_backs_up_only_selected_client_and_skill(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            name = 'feipi-test-maintain-records'
            source = root/'skills/agent/skills'/name
            (source/'scripts').mkdir(parents=True)
            (source/'SKILL.md').write_text(f'---\nname: {name}\ndescription: fixture\n---\n')
            (root/'skills/registry.yaml').write_text(f'skills:\n  - {source.relative_to(root)}\n')
            (source/'maintenance').mkdir()
            (source/'maintenance/setup.sh').write_text('# $REPO_ROOT/maintenance-only/resource.txt\n')
            (root/'maintenance-only').mkdir()
            home = root/'home'
            codex = home/'.codex'
            with patch.object(wb, 'ROOT', root), patch.object(wb, 'HOME', home), \
                 patch.dict(wb.os.environ, {'CODEX_HOME':str(codex)}), \
                 patch.object(wb, 'mappings', return_value={}), patch.object(wb, 'rollback_on_failure') as rollback, \
                 patch.object(wb, 'run') as run, patch.object(wb, 'receipt'), patch('builtins.print'):
                wb.install('skills', agent='codex', skill=name)
                rollback.assert_called_once_with([codex/'skills'/name])
                run.assert_called_once_with(['bash', root/'scripts/install_skills.sh', '--copy', '--agent', 'codex', '--skill', name])

    def test_skill_mapping_excludes_nested_maintenance(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source = root/'skills/content/writing/feipi-example-review-rules'
            runtime = source/'references/rules.md'
            maintenance = source/'references/examples/maintenance/design.md'
            maintenance.parent.mkdir(parents=True)
            runtime.write_text('runtime')
            (source/'SKILL.md').write_text(f'---\nname: {source.name}\ndescription: fixture\n---\n')
            (root/'skills/registry.yaml').write_text(f'skills:\n  - {source.relative_to(root)}\n')
            maintenance.write_text('source only')
            home = root/'home'
            (home/'.codex').mkdir(parents=True)
            with patch.object(wb, 'ROOT', root), patch.object(wb, 'HOME', home), \
                 patch.object(wb, 'source_files', return_value=[runtime, maintenance]):
                pairs = wb.mappings('skills')
            self.assertEqual(list(pairs), ['codex/feipi-example-review-rules/references/rules.md'])

    def test_skill_selection_rejects_other_components_and_unsafe_names(self):
        with self.assertRaisesRegex(ValueError, '只适用'):
            wb.install('mac', agent='codex')
        for skill in ('../../escape', ''):
            with self.subTest(skill=skill), self.assertRaisesRegex(ValueError, '无效'):
                wb.install('skills', skill=skill)

    def test_failed_mac_publish_restores_existing_links_and_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            home = root/'home'; home.mkdir()
            runtime = root/'runtime'; (runtime/'mac').mkdir(parents=True)
            (runtime/'mac/keep').write_text('previous runtime')
            original = root/'original'; original.write_text('previous config')
            (home/'.zshrc').symlink_to(original)
            with patch.object(wb, 'HOME', home), patch.object(wb, 'RUNTIME', runtime), patch.object(wb, 'STATE', root/'state'), patch.object(wb, 'mappings', return_value={}), patch.object(wb, 'snapshot', side_effect=OSError('disk write failed')), patch.object(wb, 'run'):
                with self.assertRaises(OSError): wb.install('mac')
            self.assertTrue((home/'.zshrc').is_symlink())
            self.assertEqual((home/'.zshrc').read_text(), 'previous config')
            self.assertEqual((runtime/'mac/keep').read_text(), 'previous runtime')
            self.assertFalse((home/'bin').exists())

    def test_rollback_restores_symlinks_files_absence_and_directory(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src = root/'source'; src.write_text('source')
            link = root/'link'; link.symlink_to(src)
            file = root/'file'; file.write_text('old')
            missing = root/'missing'
            tree = root/'tree'; tree.mkdir(); (tree/'keep').write_text('data')
            with self.assertRaises(OSError), wb.rollback_on_failure([link, file, missing, tree]):
                link.unlink(); link.write_text('new')
                file.write_text('new'); missing.write_text('added')
                (tree/'keep').write_text('new'); (tree/'extra').write_text('new')
                raise OSError('deployment failed')
            self.assertTrue(link.is_symlink())
            self.assertEqual(file.read_text(), 'old')
            self.assertFalse(missing.exists())
            self.assertEqual((tree/'keep').read_text(), 'data')
            self.assertFalse((tree/'extra').exists())
            self.assertEqual(src.read_text(), 'source')

    def test_drift_check_never_prints_or_exports_private_content(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src = root/'source'; src.write_text('old')
            live = root/'live'; live.write_text('secret-content')
            with patch.object(wb, 'STATE', root/'state'), \
                    patch.object(wb, 'mappings', return_value={'config': (src, live)}), patch('builtins.print') as out:
                self.assertEqual(wb.differences('mac'), ['config'])
            self.assertEqual(src.read_text(), 'old')
            self.assertNotIn('secret-content', str(out.call_args_list))
            self.assertFalse((root/'state').exists())


if __name__ == '__main__':
    unittest.main()
