"""工程角色写作挂载迁移的纯规划与并发复核。"""
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.cli import CommandError
from lib import release_apply as apply
from lib import release_plan as release_plan
from lib.writing_upgrade import (LEGACY_BY_ROLE, WRITING_SKILL, check_writing_upgrade,
                                 plan_writing_upgrade)


class WritingUpgrade(unittest.TestCase):
    def setup_case(self, role):
        names = LEGACY_BY_ROLE[role]
        legacy = {name: {'id': f'id-{name}', 'updated_at': 't1', 'version': 2}
                  for name in names}
        desired = {'feipi-skill-govern': 'id-govern', WRITING_SKILL: 'id-compose'}
        skills = [{'id': 'id-govern', 'name': 'feipi-skill-govern', 'enabled': True}]
        skills.extend({'id': legacy[name]['id'], 'name': name, 'enabled': True} for name in names)
        agent = {'id': 'agent-1', 'updated_at': 'agent-t1', 'skills': skills}
        return desired, legacy, deepcopy(legacy), agent

    def test_plans_only_exact_legacy_skill_replacements_for_registered_roles(self):
        for role in LEGACY_BY_ROLE:
            with self.subTest(role=role):
                desired, old, observed, agent = self.setup_case(role)
                plan = plan_writing_upgrade(role, agent, desired, old, observed)
                self.assertEqual(plan.role, role)
                self.assertEqual(set(plan.after_ids), set(desired.values()))
                self.assertEqual(set(plan.before_ids) - {uid for _, uid in plan.replaced},
                                 {'id-govern'})
                self.assertEqual({old_name for old_name, _ in plan.replaced}, set(LEGACY_BY_ROLE[role]))
                check_writing_upgrade(plan, deepcopy(agent))

    def test_already_current_agent_is_noop(self):
        desired, old, observed, agent = self.setup_case('feitato-implementer')
        agent['skills'] = [{'id': uid, 'name': name, 'enabled': True}
                           for name, uid in desired.items()]
        self.assertIsNone(plan_writing_upgrade('feitato-implementer', agent, desired, old, observed))

    def test_rejects_wrong_role_mapping_or_unexpected_attachment(self):
        desired, old, observed, agent = self.setup_case('feitato-implementer')
        with self.assertRaises(CommandError):
            plan_writing_upgrade('feitato-verifier', agent, desired, old, observed)
        agent['skills'].append({'id': 'id-extra', 'name': 'feipi-extra', 'enabled': True})
        with self.assertRaises(CommandError):
            plan_writing_upgrade('feitato-implementer', agent, desired, old, observed)

    def test_rejects_incomplete_or_changed_old_receipts(self):
        desired, old, observed, agent = self.setup_case('feitato-analyst')
        missing = dict(old)
        missing.pop(LEGACY_BY_ROLE['feitato-analyst'][0])
        with self.assertRaises(CommandError):
            plan_writing_upgrade('feitato-analyst', agent, desired, missing, observed)
        changed = deepcopy(observed)
        changed[LEGACY_BY_ROLE['feitato-analyst'][0]]['version'] += 1
        with self.assertRaises(CommandError):
            plan_writing_upgrade('feitato-analyst', agent, desired, old, changed)

    def test_rejects_mismatched_mount_name_id_or_disabled_skill(self):
        for change in ('name', 'id', 'enabled'):
            desired, old, observed, agent = self.setup_case('feitato-implementer')
            if change == 'name':
                agent['skills'][-1]['name'] = 'feipi-writing-refine-text'
            elif change == 'id':
                agent['skills'][-1]['id'] = 'unknown-id'
            else:
                agent['skills'][-1]['enabled'] = False
            with self.subTest(change=change), self.assertRaises(CommandError):
                plan_writing_upgrade('feitato-implementer', agent, desired, old, observed)

    def test_prewrite_check_rejects_agent_or_complete_mount_change(self):
        desired, old, observed, agent = self.setup_case('feitato-implementer')
        plan = plan_writing_upgrade('feitato-implementer', agent, desired, old, observed)
        changed = deepcopy(agent)
        changed['updated_at'] = 'agent-t2'
        with self.assertRaises(CommandError):
            check_writing_upgrade(plan, changed)
        changed = deepcopy(agent)
        changed['skills'][-1]['name'] = 'renamed-skill'
        with self.assertRaises(CommandError):
            check_writing_upgrade(plan, changed)
        changed = deepcopy(agent)
        changed['skills'].append({'id': 'id-new', 'name': 'new-skill', 'enabled': True})
        with self.assertRaises(CommandError):
            check_writing_upgrade(plan, changed)

    def integration_case(self):
        role = 'feitato-analyst'
        names = ('feipi-skill-govern', WRITING_SKILL)
        ids = {'feipi-skill-govern': 'skill-govern', WRITING_SKILL: 'skill-compose'}
        old = {name: {'id': f'old-{name}', 'updated_at': 'receipt-t1', 'version': 3}
               for name in LEGACY_BY_ROLE[role]}
        agent = {'id': 'agent-1', 'updated_at': 'agent-t1', 'name': 'Analyst',
                 'visibility': 'private', 'permission_mode': 'private', 'invocation_targets': [],
                 'custom_env_key_count': 0, 'runtime_id': 'runtime-1', 'runtime_bound': True,
                 'runtime_mode': 'local', 'instructions': 'unchanged', 'description': 'unchanged',
                 'skills': [{'id': 'skill-govern', 'name': names[0], 'enabled': True}] +
                           [{'id': old_name['id'], 'name': old_name_key, 'enabled': True}
                            for old_name_key, old_name in old.items()]}
        receipts = {'skills': dict(old)}
        role_spec = {'workspace_skills': list(names), 'provider': 'codex'}
        package_rows = {
            name: SimpleNamespace(current={'id': uid}, action='跳过', selected=False,
                                  installed='1', version='1', package_plan=SimpleNamespace(before={'id': uid}),
                                  source={'files': {}})
            for name, uid in ids.items()
        }
        class FakeClient:
            def __init__(self):
                self.agent = deepcopy(agent)
                self.skill_writes = []
            def __call__(self, *args, **kwargs):
                if args[:2] == ('agent', 'get'):
                    return deepcopy(self.agent)
                if args[:3] == ('agent', 'skills', 'set'):
                    uid = args[3]
                    skill_ids = args[4].split('=', 1)[1].split(',')
                    self.skill_writes.append((uid, skill_ids))
                    name_by_id = {uid: name for name, uid in ids.items()}
                    self.agent['skills'] = [dict(id=uid, name=name_by_id[uid], enabled=True)
                                            for uid in skill_ids]
                    self.agent['updated_at'] = 'agent-t2'
                    return None
                if args == ('skill', 'list'):
                    return [dict(id=uid, name=name) for name, uid in ids.items()]
                raise AssertionError(f'unexpected fake-client call: {args!r}')

        client = FakeClient()
        job = SimpleNamespace(
            facts={}, checks=SimpleNamespace(inventory=({}, {'runtime-1': {}},
                {uid: {'name': name} for name, uid in ids.items()})),
            roles={role: role_spec}, actors={role: deepcopy(agent)}, packages=package_rows,
            errors=[], receipts=receipts, client=client)
        rollout = apply.Rollout.__new__(apply.Rollout)
        rollout.client = client
        rollout.roles = {role: role_spec}
        rollout.actors = {role: deepcopy(agent)}
        rollout.facts = {'writing': {role: {name: value['id'] for name, value in old.items()}},
                         'add_skills': {}, 'new_roles': {}, 'policy_changes': {}}
        rollout.packages = package_rows
        rollout.sources = {name: {'files': {}} for name in ids}
        rollout.receipts = receipts
        return job, rollout, client, role, ids, old, agent

    def test_fake_client_shared_role_plan_then_rollout_writes_once_and_reads_back(self):
        job, rollout, client, role, ids, old, agent = self.integration_case()
        with patch.object(release_plan, 'runtime_problem', return_value=None), \
             patch.object(release_plan, 'runtime_policy', return_value=[]), \
             patch('lib.feitato.writing_receipt', side_effect=lambda _client, name, receipt: deepcopy(receipt)):
            release_plan.shared_roles(job)
        self.assertEqual(job.facts['writing'][role], {name: value['id'] for name, value in old.items()})
        receipts = {name: {'id': ids[name]} for name in ids}
        local = {name: {'files': {}} for name in ids}
        with patch.object(apply, 'catalog_skill', side_effect=lambda _client, _catalog, name:
                          {'id': ids[name], 'name': name}), \
             patch.object(apply, 'read_package', side_effect=lambda _client, row:
                          ({'id': row['id']}, local[next(name for name, uid in ids.items() if uid == row['id'])])), \
             patch.object(apply, 'local_package', side_effect=lambda change, _source:
                          local[next(name for name, uid in ids.items() if uid == change.current['id'])]), \
             patch.object(apply, 'update_role', return_value=deepcopy(agent)), \
             patch('lib.feitato.writing_receipt', side_effect=lambda _client, name, receipt: deepcopy(receipt)):
            resolved = rollout.role_dependencies(role, installing=True)
            rollout.role(role, {}, resolved)
        self.assertEqual(len(client.skill_writes), 1)
        self.assertEqual(set(client.skill_writes[0][1]), set(ids.values()))
        self.assertTrue(apply.published_skills_match(client('agent', 'get', agent['id']), list(ids.values())))

    def test_fake_client_changed_legacy_mount_or_lost_receipt_causes_zero_writes(self):
        for failure in ('changed_mount', 'lost_receipt'):
            with self.subTest(failure=failure):
                job, rollout, client, role, ids, old, agent = self.integration_case()
                if failure == 'changed_mount':
                    job.actors[role]['skills'][-1]['id'] = 'unexpected-id'
                else:
                    job.receipts['skills'].pop(next(iter(old)))
                with patch.object(release_plan, 'runtime_problem', return_value=None), \
                     patch.object(release_plan, 'runtime_policy', return_value=[]), \
                     patch('lib.feitato.writing_receipt', side_effect=lambda _client, name, receipt: receipt):
                    with self.assertRaises(CommandError):
                        release_plan.shared_roles(job)
                self.assertEqual(client.skill_writes, [])
                self.assertEqual(client.agent['skills'], agent['skills'])


if __name__ == '__main__':
    unittest.main()
