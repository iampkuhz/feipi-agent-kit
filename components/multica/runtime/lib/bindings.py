"""项目角色模板与受管实例。工作区标识和项目约束只保存在当前 profile。"""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from lib.agents import agent_identity, description_with_release
from lib.cli import CommandError
from lib.config import CONFIG, load_json
from lib.workflow import step_settings

ROLES = CONFIG / 'project-roles'
SKILL = 'feipi-multica-operations'
LEGACY = 'feipi-multica-manage-tasks'
OPERATOR = 'multica-operator'
MAINTAINER = 'project-maintainer'
STATES = 'backlog todo in_progress in_review blocked done cancelled'.split()


def require(condition, message):
    if not condition:
        raise CommandError(message)


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def check_route(flow, lead=None):
    steps = step_settings(flow['steps'])
    require([s[0] for s in steps] == STATES, '维护流程状态不符')
    for status, kind, receiver, text, forward, back in steps:
        target = ('agent', lead) if lead else ('project_lead', None)
        expected = target if status == 'todo' else ('none', None)
        require((kind, receiver) == expected and not forward and not back
                and (bool(text.strip()) == (status == 'todo')), '流程含其他接手人、指令或跳转，停止替换')


def declarations():
    flow = load_json(CONFIG / 'workflows/maintenance.json')
    check_route(flow)
    roles = load_json(ROLES / 'roles.json')
    require(set(roles) == {MAINTAINER, OPERATOR} and flow['schema_version'] == 1, '项目角色或流程声明不符')
    for key, item in roles.items():
        require(type(item['version']) is int and item['version'] > 0 and item['name'], '项目角色版本无效')
        item['instructions'] = (ROLES / 'common.md').read_text().strip()
        item['scope'] = (ROLES / f'{key}.md').read_text().strip()
    return roles, flow


def state_file(client):
    return client.config_path.with_name(f'kit-projects-{client.workspace}.json')


def load_state(client):
    path = state_file(client)
    empty = dict(server=client.server, workspace=client.workspace, projects={})
    if not path.exists():
        return empty
    require(not path.is_symlink() and not path.stat().st_mode & 0o077, '项目配置须为当前用户私有文件（600）')
    saved = load_json(path)
    require(saved['server'] == client.server and saved['workspace'] == client.workspace, '项目配置与当前服务或工作区不符')
    return saved


def save_state(client, state):
    path = state_file(client)
    with TemporaryDirectory(dir=path.parent) as tmp:
        new = Path(tmp) / path.name
        new.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
        new.chmod(0o600)
        new.replace(path)


def agent_fields(agent):
    return dict(instructions=agent['instructions'], description=agent['description'],
                skills=sorted(s['id'] for s in agent['skills']))


def identity(project, agent, resources, role, daemon):
    pid = project['id']
    require(project['visibility'] == 'private' and project['lead_type'] == 'agent'
            and project['lead_id'] == agent['id'] and not project.get('archived_at'), '项目必须有独立的 Agent 负责人')
    require(not agent.get('archived_at') and agent['permission_mode'] == agent['visibility'] == 'private'
            and agent['max_concurrent_tasks'] == 1 and agent['runtime_bound'] and agent['runtime_mode'] == 'local'
            and agent['custom_env_key_count'] and not agent.get('invocation_targets')
            and all(s.get('enabled') for s in agent['skills']), '维护员权限、并发、环境或运行时不符')
    require(len(resources) == 1 and resources[0]['resource_type'] == role['resource']
            and resources[0]['project_id'] == pid and resources[0]['workspace_id'] == project['workspace_id'],
            '项目资源类型、数量或归属不符')
    ref = resources[0]['resource_ref']
    if role['resource'] == 'local_directory':
        path = Path(ref['local_path'])
        require(ref['daemon_id'] == daemon and ref['execution_mode'] == 'in_place'
                and path.is_absolute() and path.resolve(strict=True) == path and (path / '.git').exists()
                and path.name == 'repo' and path.parent.name in agent['instructions'], '本机仓库与维护员项目标识不符')
    else:
        require(ref['ref'] == 'main' and ref['url'].startswith('https://github.com/')
                and ref['url'].rstrip('/').endswith('/feipi-agent-kit')
                and ref['url'].rstrip('/').split('github.com/')[-1] in agent['instructions']
                and '独立复核' in agent['instructions'], '运维仓库、主干或全局审查要求不符')
    # 只保存保护字段指纹，避免抄录机器参数。
    protected = {k: v for k, v in agent.items() if k not in
                 ('instructions', 'description', 'skills', 'updated_at', 'status')}
    return dict(title=project['title'], agent=agent['id'], resource=digest(resources), protected=digest(protected))


def adopt(project, agent, flow, role_key, pin):
    pid = project['id']
    check_route(flow, agent['id'])
    require(set(flow['project_ids']) == {pid} and not flow['is_default'], '旧流程须为本项目独用')
    require(not agent_identity(agent)[0] and pid in agent['instructions']
            and project['title'] in agent['instructions'] and agent['description']
            and [s['name'] for s in agent['skills']] in ([SKILL], [LEGACY]), '无法确认原始项目指令或技能，请先核查绑定')
    policy = agent['instructions'].replace(LEGACY + ' 或本机等效 ' + SKILL, SKILL).replace(LEGACY, SKILL)
    # 某些专属流程只在 Todo 写明只读、主干或材料限制，随原负责人迁入本机项目约束。
    policy += '\n\n项目接手要求\n' + flow['steps'][1]['instructions'].replace(LEGACY, SKILL)
    return dict(**pin, role=role_key, old_flow=flow['id'], old_steps=digest(flow['steps']),
                original=agent_fields(agent), policy=policy)


def render(pid, item, role, skill_id):
    key = f"{item['role']}-{pid}"
    version = role['version']
    policy = item['policy'].strip()
    require(pid in policy and item['title'] in policy and LEGACY not in policy, '项目约束缺少本项目身份或仍引用旧技能')
    instructions = role['instructions'].format(
        title=item['title'], role=role['name'], project_id=pid, policy=role['scope'] + '\n\n' + policy)
    description = description_with_release({}, item['original'], key, version)
    return dict(instructions=instructions, description=description, skills=[skill_id])


def check_current(item, actual):
    # 只接受最近一次成功结果，或本机已记录的写入及其中间态。
    allowed = [item.get('installed', item['original'])]
    if pending := item.get('pending'):
        start, end = pending['before'], pending['after']
        both = sorted(set(start['skills'] + end['skills']))
        allowed = [start, end, {**start, 'skills': both}, {**end, 'skills': both}]
    require(actual in allowed, 'Agent 已有计划外变化，停止覆盖。请复核本机配置与线上指令')
