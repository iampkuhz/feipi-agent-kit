"""按工作区的受管声明和执行机识别双端，名称只用于显示。"""
from lib.agents import published_skills_match
from lib.bindings import SKILL, require
from lib.config import agent_configs
from lib.engineering_check import project_devices
from lib.feitato import inspect_agent, missing_bindings, peer_entry, role_fields
from lib.maintenance_release import index
from lib.release_reads import parallel
from lib.skills import catalog_skill


PROVIDERS = ('codex', 'qoder')


def pair_device(client, targets, runtimes):
    require(set(targets) == set(PROVIDERS) and len(set(targets.values())) == 2, '请选择 Codex 和 Qoder')
    ids = set()
    for provider, uid in targets.items():
        rt = runtimes.get(uid)
        require(rt and rt['id'] == uid and rt['workspace_id'] == client.workspace and rt['provider'] == provider
                and rt['runtime_mode'] == 'local' and rt['status'] == 'online' and rt.get('daemon_id')
                and rt.get('owner_id') and 'local-worktree-v1' in rt['metadata']['capabilities'],
                '双端需要在线且支持隔离工作树的本地执行机')
        ids.add((rt['daemon_id'], rt['owner_id']))
    require(len(ids) == 1, 'Codex 和 Qoder 必须在同一台机器并归属同一所有者')
    return ids.pop()


def pair_for(client, daemon, owner, agents, runtimes, catalog):
    rows = {}
    for agent in agents.values():
        rt = runtimes.get(agent.get('runtime_id')) or {}
        if (agent.get('archived_at') or rt.get('daemon_id') != daemon
                or agent.get('owner_id') != owner or not peer_entry(client, agent)):
            continue
        provider = rt['provider']
        require(provider in PROVIDERS and provider not in rows, '本机同一所有者的配对入口重复或类型不符')
        rows[provider] = agent
    targets = {kind: a['runtime_id'] for kind, a in rows.items()}
    require(pair_device(client, targets, runtimes) == (daemon, owner), '双端归属不一致')
    roles = {kind: agent_configs(kind, directory='optional')['feitato'] for kind in PROVIDERS}
    names = roles['codex']['workspace_skills']
    known = {}
    for name in names:
        entry = catalog_skill(client, catalog, name)
        require(entry, f'缺少工作区 Skill {name}')
        known[name] = entry['id']

    def check(kind):
        role, row = roles[kind], rows[kind]
        expected = role_fields(dict(role, name=row['name']), row['runtime_id'])
        current = inspect_agent(client, expected, row)
        require(current.get('visibility') == 'private' and current['owner_id'] == owner
                and not current.get('invocation_targets') and role['workspace_skills'] == names
                and published_skills_match(current, known.values()) and not missing_bindings(current, names, known),
                '双端私有权限或受管挂载不一致')
        verified = {k: current[k] for k in ('name', 'id', 'model', 'runtime_id')}
        return kind, dict(verified, platform=known[SKILL])
    return dict(parallel(check, PROVIDERS))


def installed_pair(client, targets):
    agents, runtimes, catalog = parallel(lambda key: client(key, 'list'), ['agent', 'runtime', 'skill'])
    runtimes = index(client, runtimes)
    daemon, owner = pair_device(client, targets, runtimes)
    pair = pair_for(client, daemon, owner, index(client, agents), runtimes, catalog)
    require(all(pair[k]['runtime_id'] == v for k, v in targets.items()), '回读的执行机与选择不一致')
    return daemon, pair


def resource_kind(client, project, resources, daemon):
    devices = project_devices(client, project, resources)
    if not devices:
        return 'github_repo' if resources else 'none'
    refs = [r['resource_ref'] for r in resources if r['resource_type'] == 'local_directory']
    require(len(refs) == len(devices), '同一执行机有多个本地目录')
    modes = {r.get('execution_mode') for r in refs}
    if modes == {'in_place'}:
        require(len(resources) == 1, '受保护副本不能附加第二目录')
        return 'in_place' if devices == {daemon} else 'remote'
    require(modes == {'worktree'}, '本地目录未明确启用隔离工作树')
    return 'worktree' if daemon in devices else 'missing'


def managed_route(client, project, agent, agents, resources, checks, platform):
    """常规发布和独立验收共同使用同一套检查，不把历史角色当作现任负责人。"""
    _, runtimes, catalog = checks.inventory
    rt = runtimes[agent['runtime_id']]
    daemon, owner = rt['daemon_id'], agent['owner_id']
    if not hasattr(checks, 'feitato_pairs'):
        checks.feitato_pairs = {}
    cache = checks.feitato_pairs
    if (daemon, owner) not in cache:
        cache[daemon, owner] = pair_for(client, daemon, owner, agents, runtimes, list(catalog.values()))
    pair = cache[daemon, owner]
    require(agent['id'] == pair['codex']['id'] and pair['codex']['platform'] == platform, '项目负责人或平台操作包不符')
    kind = resource_kind(client, project, resources, daemon)
    require(kind not in ('missing', 'remote'), '该执行机未绑定项目目录')
    if kind == 'in_place' and project['visibility'] == 'workspace':
        return 'Feitato（仅路由，受保护命令停用）', None
    if kind == 'in_place' and daemon not in checks.inventory[0]:
        return 'Feitato（外机，本机入口需在原设备核对）', None
    return 'Feitato', ((resources, daemon) if kind == 'in_place' else None)
