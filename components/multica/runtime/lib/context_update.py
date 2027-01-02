"""按原 ID 给工程四席补上下文指令，不把局部同步登记为整席升级。"""
from lib.agents import resolve_agent
from lib.bindings import require
from lib.release_apply import role_patch, role_signature

PRINCIPLE = 'principle-guard-the-context-window'
SEATS = ('feitato-analyst', 'feitato-coordinator', 'feitato-implementer', 'feitato-verifier')


def preview_context(client, roles, changes, skill):
    require(skill.current and (skill.action == '跳过' or skill.selected) and not skill.full_only,
            f'请先明确选择工作区 {PRINCIPLE} 升级，或核实已安装版本')
    rows = client('agent', 'list', '--include-archived')
    updates = []
    for key in SEATS:
        role = roles[key]
        row = resolve_agent(client, rows, key, role)
        require(row and row['id'] == (changes[key].current or {}).get('id'), f'{key} 缺少原席')
        current = client('agent', 'get', row['id'])
        require(current['id'] == row['id'] and current['workspace_id'] == client.workspace
                and current['updated_at'] == row['updated_at'] and current['visibility'] == 'private'
                and current['permission_mode'] == 'private' and not current.get('invocation_targets')
                and not current.get('custom_env_key_count'), f'{key} 身份、权限或快照不符')
        patch = role_patch(key, role, current)
        require(not patch.keys() - {'instructions', 'description'}, f'{key} 需要完整升级')
        attached = [s for s in current['skills'] if s['name'] == PRINCIPLE]
        require(len(attached) == 1 and attached[0]['id'] == skill.current['id']
                and attached[0]['enabled'] is True, f'{key} 尚未启用原上下文包')
        if 'instructions' not in patch:
            continue
        # 仅接受在原文中新增一条指定原则的触发句，其他指令变化必须另行完整审核。
        target = patch['instructions']
        sentences = [s for s in target.split('。') if f"`${PRINCIPLE}`" in s]
        require(len(sentences) == 1 and target.replace(sentences[0] + '。', '', 1) == current['instructions'],
                f'{key} 包含其他指令差异，请使用完整升级')
        print(f"仅更新 {key} 指令，保留版本、权限与挂载：{sentences[0]}。")
        updates.append((current, target))
    return updates


def sync_context(client, updates, *, write=False):
    for before, target in updates:
        uid = before['id']
        current = client('agent', 'get', uid)
        require(role_signature(current) == role_signature(before) and current['updated_at'] == before['updated_at'],
                '工程席位在确认后变化，请重新预览')
        if write:
            client('agent', 'update', uid, '--instructions', target, output=False)
            saved = client('agent', 'get', uid)
            require(role_signature(saved) == role_signature(dict(before, instructions=target)), '工程席位回读不符')
            print(f"已按原 ID 核对 {saved['name']} 指令和挂载")
