"""项目角色模板与受管实例。工作区标识和项目约束只保存在当前 profile。"""
from hashlib import sha256
import json

from lib.agents import agent_identity, description_with_release
from lib.cli import CommandError
from lib.workflow import step_settings
from lib.config import CONFIG, MAINTAINER, concurrency_problem, load_json

ROLES = CONFIG / 'project-roles'
SKILL = 'feipi-multica-operations'
LEGACY = 'feipi-multica-manage-tasks'
OPERATOR = 'multica-operator'


def require(condition, message):
    if not condition:
        raise CommandError(message)


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def operator_limits(role):
    """仅接受本次确认的运维额度。隔离试合并不占用新的平台任务。"""
    tasks = role.get('max_concurrent_tasks')
    checks = role.get('candidate_checks', 1)
    require(type(tasks) is int and tasks == 3, '运维任务上限须为 3')
    require(type(checks) is int and checks in (1, 2), '隔离候选检查上限须为 1 或 2')
    return tasks, checks


def declarations():
    flow = load_json(CONFIG / 'workflows/general.json')
    steps = step_settings(flow['steps'])
    states = 'backlog todo in_progress in_review blocked done cancelled'.split()
    require(flow['key'] == 'kit-general' and type(flow['version']) is int and flow['version'] > 0
            and [s[0] for s in steps] == states, '维护流程声明无效')
    for status, kind, receiver, text, forward, back in steps:
        require(kind == ('project_lead' if status == 'todo' else 'none') and not receiver
                and not forward and not back and (bool(text.strip()) == (status == 'todo')),
                '维护流程仅允许 Todo 交接给当前项目负责人')
    roles = load_json(ROLES / 'roles.json')
    require(set(roles) == {OPERATOR} and flow['schema_version'] == 1, '项目角色或流程声明不符')
    operator_limits(roles[OPERATOR])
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


def agent_fields(agent):
    return dict(instructions=agent['instructions'], description=agent['description'],
                skills=sorted(s['id'] for s in agent['skills']))


def protected_digest(agent):
    return digest({k: v for k, v in agent.items() if k not in
                   ('instructions', 'description', 'skills', 'updated_at', 'status')})


def identity(project, agent, resources, role):
    pid = project['id']
    require(project['visibility'] == 'private' and project['lead_type'] == 'agent'
            and project['lead_id'] == agent['id'] and not project.get('archived_at'), '项目必须有独立的 Agent 负责人')
    require(not agent.get('archived_at') and agent['permission_mode'] == agent['visibility'] == 'private'
            and not concurrency_problem(agent, operator_limits(role)[0])
            and agent['runtime_bound'] and agent['runtime_mode'] == 'local'
            and agent['custom_env_key_count'] and not agent.get('invocation_targets')
            and all(s.get('enabled') for s in agent['skills']), '维护员权限、并发、环境或运行时不符')
    require(len(resources) == 1 and resources[0]['resource_type'] == role['resource']
            and resources[0]['project_id'] == pid and resources[0]['workspace_id'] == project['workspace_id'],
            '项目资源类型、数量或归属不符')
    ref = resources[0]['resource_ref']
    require(ref['ref'] == 'main' and ref['url'].startswith('https://github.com/')
            and ref['url'].rstrip('/').endswith('/feipi-agent-kit')
            and '独立复核' in agent['instructions'], '运维仓库、主干或全局审查要求不符')
    # 只保存保护字段指纹，避免抄录机器参数。
    return dict(title=project['title'], agent=agent['id'], resource=digest(resources), protected=protected_digest(agent))


def matches_registration(item, pin, agent):
    """仅对已通过 identity 的运维实例重算旧指纹。保留原登记和当前指纹。"""
    if item.get('role') != OPERATOR or item.get('pending'):
        return False
    if any(item.get(k) != v for k, v in pin.items() if k != 'protected'):
        return False
    if item.get('protected') == pin['protected']:
        return True
    # 只有把当前整份受保护快照中的上限还原为 1 才能匹配的历史登记可兼容。
    return item.get('protected') == protected_digest(dict(agent, max_concurrent_tasks=1))


def render(pid, item, role, skill_id):
    key = f"{item['role']}-{pid}"
    version = role['version']
    policy = item['policy'].strip()
    require(pid in policy and item['title'] in policy and LEGACY not in policy, '项目约束缺少本项目身份或仍引用旧技能')
    instructions = role['instructions'].format(
        title=item['title'], role=role['name'], project_id=pid, policy=role['scope'] + '\n\n' + policy)
    description = description_with_release({}, item['original'], key, version)
    return dict(instructions=instructions, description=description, skills=[skill_id])
