"""单次迁移工具。逐个归档旧的专属维护员，不创建或改写任何项目关联。"""
import argparse
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.agents import agent_identity
from lib.bindings import MAINTAINER, agent_fields, load_state, require
from lib.cli import Multica
from lib.config import agent_configs, workflow_config
from lib.projects import projects, scoped
from lib.skills import skill_versions, workspace_skill_sources


def no_references(client, aid, pid):
    for flags in ((), ('--archived',)):
        rows = client('project', 'list', *flags)
        require(not any(p.get('lead_id') == aid for p in rows), '仍有项目负责人引用')
    for flow in client('workflow', 'list'):
        require(not (flow.get('project_ids') or flow['is_default']) or
                all((s.get('handler') or {}).get('id') != aid for s in flow['steps']), '在用流程仍有引用')
    for squad in client('squad', 'list'):
        members = client('squad', 'member', 'list', squad['id'])
        require(squad.get('leader_id') != aid and all(m['member_id'] != aid for m in members), '小队仍有引用')
    auto = client('autopilot', 'list')
    require(len(auto['autopilots'] or []) == auto['total'] and aid not in json.dumps(auto), '自动化未核清')
    seen = set()
    while True:
        page = client('issue', 'list', '--include-closed', '--limit', '100', '--offset', str(len(seen)),
                      '--fields', 'id,assignee_id,project_id,workspace_id,status_category')
        for issue in page['issues'] or []:
            require(issue['workspace_id'] == client.workspace and issue['id'] not in seen, '工单清单漂移')
            seen.add(issue['id'])
            if issue['status_category'] not in ('done', 'closed', 'cancelled'):
                require(issue.get('assignee_id') != aid, '仍有未结束的工单指派给旧身份')
            if issue.get('project_id') == pid or issue.get('assignee_id') == aid:
                wakeups = client('issue', 'wakeup', 'list', issue['id'])
                require(aid not in json.dumps(wakeups), '请核对旧身份的工单唤醒')
        if not page['has_more']:
            require(len(seen) == page['total'], '工单清单不完整')
            break
        require(page['issues'], '工单分页不完整')
    runs = client('agent', 'tasks', aid, '--limit', '200')
    require(len(runs) < 200 and all(r.get('completed_at') for r in runs), '旧身份仍有运行或历史需复核')


def verify(client, old, proof):
    aid = old['id']
    key, version = agent_identity(old)
    require(key and key.startswith(MAINTAINER + '-') and version == 1, '只接受旧版专属维护员')
    pid = str(UUID(key.removeprefix(MAINTAINER + '-')))
    item = load_state(client)['projects'][pid]
    require(item['agent'] == aid and item['role'] == MAINTAINER and not item.get('pending')
            and item['installed'] == agent_fields(old), '旧配置未登记、已漂移或迁移未完成')
    roles = agent_configs('codex')
    args = SimpleNamespace(names=[pid], prepare=False)
    require(projects(client, args, roles, workflow_config(roles),
                     skill_versions(workspace_skill_sources(roles))) == 0, '项目核对未通过')
    project = client('project', 'get', pid)
    lead = client('agent', 'get', project['lead_id'])
    require(project['workspace_id'] == client.workspace == lead['workspace_id'] == old['workspace_id']
            and project['id'] == pid and project['lead_type'] == 'agent' and lead['id'] == project['lead_id']
            and agent_identity(lead)[0] == MAINTAINER and not lead.get('archived_at')
            and not old.get('archived_at') and old['status'] == 'idle', '负责人尚未替换或旧身份未空闲')
    card = client('issue', 'get', proof)
    runs = client('issue', 'runs', card['id'])
    require(card['workspace_id'] == client.workspace and card['project_id'] == pid
            and card['status_category'] == 'done' and card.get('assignee_id') == lead['id']
            and len(runs) == 1 and runs[0]['agent_id'] == lead['id'] and runs[0]['status'] == 'completed',
            '缺少新负责人在本项目中完成的单次验收')
    no_references(client, aid, pid)
    require(client('agent', 'get', aid) == old and client('project', 'get', pid) == project,
            '核查期间旧身份或项目有变化')
    return pid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old', type=UUID, help='旧专属维护员 UUID')
    parser.add_argument('proof', help='已人工核实的本项目验收工单编号')
    args = parser.parse_args()
    client = Multica(purpose='归档工作区')
    aid = str(args.old)
    old = scoped(client, client('agent', 'list'))[aid]
    if input(f'仅在核对全部通过后归档「{old["name"]}」，保留历史。确认？[y/N] ').lower() not in ('y', 'yes'):
        return
    verify(client, old, args.proof)
    client('agent', 'archive', aid, output=False)
    saved = scoped(client, client('agent', 'list', '--include-archived'))[aid]
    require(saved.get('archived_at'), '请核查归档结果，不要直接重试')
    print('已归档并读回：' + old['name'])


if __name__ == '__main__':
    try:
        main()
    except (KeyError, ValueError, OSError, EOFError) as exc:
        sys.exit(f'停止归档，请先复核：{exc}')
