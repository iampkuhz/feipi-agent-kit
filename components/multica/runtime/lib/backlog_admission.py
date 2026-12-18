"""校验平台返回的共享资源准入快照。"""
from uuid import UUID


PROTOCOL = 'kit-backlog-admission-v1'
RECOVERY = {
    'capacity_unavailable': '由项目负责人核对目标 Agent 和 Runtime 的完整共享容量回执。',
    'agent_capacity_full': '等待分析席空出名额后重新核对容量。',
    'runtime_capacity_full': '等待执行资源空出名额后重新核对容量。',
    'runtime_unavailable': '等待目标执行机恢复可用后重新核对容量。',
    'runtime_changed': '重新读取分析席绑定的执行机及容量。',
    'active_run': '等待已有 Run 结束，再读回状态与授权。',
    'effective_wakeup': '等待有效唤醒处理完毕，再核对本卡。',
    'write_domain_busy': '等待重叠写入范围释放，再核对本卡。',
    'qualification_changed': '重新读取工单版本、授权、依赖与 Workflow。',
    'dependencies_pending': '等待未完成的依赖关闭，再读回资格。',
    'dependency_snapshot_inconsistent': '核对未结依赖明细与平台计数，待两者一致后再读回资格。',
}


def check_snapshot(data, issue, analyst_id):
    if (data.get('result') != 'ready' or data.get('issue_id') != issue['id']
            or data.get('workspace_id') != issue['workspace_id'] or data.get('project_id') != issue['project_id']
            or data.get('analyst_id') != analyst_id):
        return 'capacity_unavailable', {}
    revision = data.get('revision')
    if type(revision) is not int or revision < 1:
        return 'capacity_unavailable', {}
    expected = issue.get('revision')
    if type(expected) is not int or revision != expected:
        return 'qualification_changed', {}

    try:
        runtime_id = str(UUID(data['runtime_id']))
        signals = ('runtime_online', 'active_work', 'effective_wakeup', 'write_domain_busy')
        if any(type(data[key]) is not bool for key in signals):
            return 'capacity_unavailable', {}
        remaining = {}
        for resource in ('agent', 'runtime'):
            limit = data[f'{resource}_capacity']['limit']
            used = data[f'{resource}_capacity']['occupied']
            if any(type(value) is not int or value < 0 for value in (limit, used)):
                return 'capacity_unavailable', {}
            remaining[resource] = max(0, limit - used)
    except (KeyError, ValueError, TypeError, AttributeError):
        return 'capacity_unavailable', {}

    evidence = {'analyst_id': analyst_id, 'runtime_id': runtime_id,
                'agent_remaining': remaining['agent'], 'runtime_remaining': remaining['runtime']}
    for rejected, reason in (
        (data['active_work'], 'active_run'),
        (data['effective_wakeup'], 'effective_wakeup'),
        (data['write_domain_busy'], 'write_domain_busy'),
        (not data['runtime_online'], 'runtime_unavailable'),
        (not remaining['agent'], 'agent_capacity_full'),
        (not remaining['runtime'], 'runtime_capacity_full'),
    ):
        if rejected:
            return reason, evidence
    return None, evidence
