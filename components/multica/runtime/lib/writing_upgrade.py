"""精确迁移工程席位上遗留的写作 Skill 挂载。"""
from dataclasses import dataclass

from lib.bindings import require
from lib.feitato import receipt_matches


WRITING_SKILL = 'feipi-writing-compose-text'
LEGACY_BY_ROLE = {
    'general-task-executor': ('feipi-writing-refine-text',),
    'feitato-analyst': ('feitato-remove-ai-patterns', 'feipi-writing-refine-text'),
    'feitato-coordinator': ('feitato-remove-ai-patterns', 'feipi-writing-refine-text'),
    'feitato-implementer': ('feitato-remove-ai-patterns',),
}


@dataclass(frozen=True)
class WritingUpgradePlan:
    role: str
    agent_id: str
    updated_at: str
    before_ids: tuple[str, ...]
    before_bindings: tuple[tuple[str, str], ...]
    after_ids: tuple[str, ...]
    replaced: tuple[tuple[str, str], ...]


def plan_writing_upgrade(role, agent, desired_ids, old_receipts, observed_old_receipts):
    """Return an exact skills-only migration plan, or None when already current.

    ``desired_ids`` maps every current role Skill name to its verified workspace ID.
    The two receipt maps contain the locally saved and freshly read package receipts
    for each expected legacy Skill. Agent permissions and other configuration are
    deliberately outside the returned write set.
    """
    require(role in LEGACY_BY_ROLE, f'未登记的写作挂载迁移角色：{role}')
    require(isinstance(agent, dict) and isinstance(agent.get('id'), str)
            and isinstance(agent.get('updated_at'), str), 'Agent 缺少并发复核标识')
    require(isinstance(desired_ids, dict) and WRITING_SKILL in desired_ids
            and all(isinstance(name, str) and isinstance(uid, str) and uid for name, uid in desired_ids.items())
            and len(set(desired_ids.values())) == len(desired_ids), '当前目标 Skill ID 不完整或重复')

    desired_names = set(desired_ids)
    legacy_names = LEGACY_BY_ROLE[role]
    require(not desired_names.intersection(legacy_names), '当前目标仍包含旧写作 Skill')
    attached = agent.get('skills')
    require(isinstance(attached, list), '无法核对 Agent 当前 Skill 挂载')
    require(all(isinstance(item, dict) and isinstance(item.get('id'), str)
                and isinstance(item.get('name'), str) and item.get('enabled') is True for item in attached),
            'Agent 存在未启用或无法核对的 Skill 挂载')
    current_names = [item['name'] for item in attached]
    current_ids = [item['id'] for item in attached]
    require(len(set(current_names)) == len(current_names) and len(set(current_ids)) == len(current_ids),
            'Agent Skill 挂载重复')

    require(all(desired_ids.get(item['name']) == item['id'] for item in attached
                if item['name'] not in legacy_names), '原挂载名称与 ID 不符')
    target_ids = tuple(desired_ids.values())
    if set(current_ids) == set(target_ids) and len(current_ids) == len(target_ids):
        require(set(current_names) == desired_names, '当前挂载 ID 与名称不一致')
        return None

    current_legacy = tuple(name for name in current_names if name in legacy_names)
    require(set(current_legacy) == set(legacy_names) and len(current_legacy) == len(legacy_names),
            '旧写作挂载与该角色的核定迁移关系不符')
    require(isinstance(old_receipts, dict) and isinstance(observed_old_receipts, dict)
            and set(old_receipts) == set(legacy_names) and set(observed_old_receipts) == set(legacy_names),
            '旧写作 Skill 回执不完整')
    attached_by_name = {item['name']: item['id'] for item in attached}
    replaced = []
    for name in legacy_names:
        previous = old_receipts.get(name)
        observed = observed_old_receipts.get(name)
        require(isinstance(previous, dict) and isinstance(observed, dict)
                and attached_by_name[name] == previous.get('id') == observed.get('id')
                and receipt_matches(previous, observed),
                f'{name} 的旧挂载或发布回执已变化，保留原配置')
        replaced.append((name, attached_by_name[name]))

    expected_before = (set(target_ids) - {desired_ids[WRITING_SKILL]}
                       | {uid for _, uid in replaced})
    require(len(current_ids) == len(expected_before) and set(current_ids) == expected_before,
            'Agent 其他挂载与当前角色目标不符，保留原配置')
    expected_names = (desired_names - {WRITING_SKILL}) | set(legacy_names)
    require(set(current_names) == expected_names, 'Agent 当前挂载名称与目标替换关系不符')
    before_bindings = tuple((item['name'], item['id']) for item in attached)
    return WritingUpgradePlan(role, agent['id'], agent['updated_at'], tuple(current_ids), before_bindings,
                              target_ids, tuple(replaced))


def check_writing_upgrade(plan, current):
    """Recheck the exact Agent and complete pre-write mount set before mutation."""
    require(isinstance(plan, WritingUpgradePlan) and isinstance(current, dict)
            and current.get('id') == plan.agent_id and current.get('updated_at') == plan.updated_at,
            'Agent 在确认后已变化，请重新预览')
    attached = current.get('skills')
    require(isinstance(attached, list) and all(isinstance(item, dict) and item.get('enabled') is True
                                               for item in attached)
            and len(attached) == len(plan.before_ids)
            and {item.get('id') for item in attached} == set(plan.before_ids)
            and {(item.get('name'), item.get('id')) for item in attached} == set(plan.before_bindings),
            'Agent Skill 挂载在确认后已变化，请重新预览')
