"""单次迁移工具。逐个归档旧的专属维护员，不创建或改写任何项目关联。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.agents import agent_identity, resolve_agent
from lib.bindings import MAINTAINER, agent_fields, declarations, load_state, require
from lib.cli import Multica
from lib.config import agent_configs, workflow_config
from lib.projects import projects, scoped
from lib.skills import skill_versions, workspace_skill_sources
from lib.workflow import last_description_line, workflow_marker


def open_cards(client):
    seen = set()
    while True:
        page = client('issue', 'list', '--include-closed', '--limit', '100', '--offset', str(len(seen)),
                      '--fields', 'id,assignee_id,project_id,workspace_id,status,status_category')
        for issue in page['issues'] or []:
            require(issue['workspace_id'] == client.workspace and issue['id'] not in seen, '工单清单漂移')
            seen.add(issue['id'])
            if issue['status_category'] not in ('done', 'closed', 'cancelled'):
                yield issue
        if not page['has_more']:
            require(len(seen) == page['total'], '工单清单不完整')
            break
        require(page['issues'], '工单分页不完整')


def record(client, pid, lead_id, old_name=None, old_id=None):
    cards = {}
    for row in open_cards(client):
        if row.get('project_id') != pid:
            continue
        card = client('issue', 'get', row['id'])
        require(card['workspace_id'] == client.workspace and card['project_id'] == pid
                and card['id'] == row['id'] and card['assignee_type'] == 'agent'
                and card['assignee_id'] == lead_id, '项目非终态卡片未全部移交')
        if old_name:
            body = card.get('description') or ''
            require(old_id and old_name not in body and old_id not in body.lower(), '卡片正文仍指向原维护员')
        runs = client('issue', 'runs', row['id'])
        require(all(r.get('completed_at') for r in runs), '项目卡片仍有在途任务')
        cards[row['id']] = [card['status'], sorted(r['id'] for r in runs)]
    return cards


def no_references(client, aid):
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
    for scope in ('active', 'paused'):
        wakeups = client.admin_request('GET', f'issue-wakeups?scope={scope}&agent_id={aid}')
        require(wakeups['total'] == 0 and not wakeups['items'], '其他工单存在旧身份唤醒')
    chat = client.admin_request('GET', 'chat/my-wakeups')
    require(not any(w['agent_id'] == aid and w['status'] not in ('fired', 'cancelled', 'expired')
                    for w in chat), '请核对旧身份的聊天唤醒')
    require(not any(i.get('assignee_id') == aid for i in open_cards(client)), '仍有未结束的工单指派给旧身份')
    runs = client('agent', 'tasks', aid, '--limit', '200')
    require(len(runs) < 200 and all(r.get('completed_at') for r in runs), '旧身份仍有运行或历史需复核')


def recent_proof(path, card, run):
    # 迁移清单只创建一次。时间不明确或边界同秒时要求一张新的验收卡。
    cutoff = path.stat().st_mtime
    for value in (card['created_at'], run['created_at'], run['started_at']):
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        require(stamp.tzinfo and stamp.timestamp() > cutoff, '验收卡和执行都须晚于本轮迁移清单')


def verify(client, old, proof):
    aid = old['id']
    key, version = agent_identity(old)
    require(key and key.startswith(MAINTAINER + '-') and version == 1, '只接受旧版专属维护员')
    pid = str(UUID(key.removeprefix(MAINTAINER + '-')))
    item = load_state(client)['projects'][pid]
    require(item['agent'] == aid and item['role'] == MAINTAINER and not item.get('pending')
            and item['installed'] == agent_fields(old), '旧配置未登记、已漂移或迁移未完成')
    path = client.config_path.with_name(f'migration-{client.workspace}-{aid}.json')
    if not proof:
        project = client('project', 'get', pid)
        require(project['workspace_id'] == client.workspace and project['lead_id'] == aid,
                '迁移前须确认原负责人')
        before = record(client, pid, aid)
        with path.open('x', encoding='utf-8') as out:
            json.dump(before, out)
        print(f'仅保存迁移前的 {len(before)} 张未完卡状态及运行编号。未归档。')
        return
    require(path.is_file() and not path.is_symlink() and not path.stat().st_mode & 0o077,
            '需要私有的迁移前清单')
    before = json.loads(path.read_text())
    roles = agent_configs('codex')
    args = SimpleNamespace(names=[pid], prepare=False)
    require(projects(client, args, roles, workflow_config(roles),
                     skill_versions(workspace_skill_sources(roles))) == 0, '项目核对未通过')
    project = client('project', 'get', pid)
    flow = client('project', 'workflow', 'get', pid)
    require(flow['project_id'] == pid and not flow['uses_default']
            and project['workflow_id'] == flow['workflow']['id']
            and last_description_line(flow['workflow']) == workflow_marker(declarations()[1]),
            '请核查平台上的维护流程及负责人')
    lead = client('agent', 'get', project['lead_id'])
    require(project['workspace_id'] == client.workspace == lead['workspace_id'] == old['workspace_id']
            and project['id'] == pid and project['lead_type'] == 'agent' and lead['id'] == project['lead_id']
            and agent_identity(lead)[0] == MAINTAINER and not lead.get('archived_at')
            and not old.get('archived_at') and old['status'] == 'idle', '负责人尚未替换或旧身份未空闲')
    shared = resolve_agent(client, client('agent', 'list'), MAINTAINER, roles[MAINTAINER])
    require(shared and shared['id'] == lead['id'], '负责人未匹配唯一的共享维护员')
    card = client('issue', 'get', proof)
    runs = client('issue', 'runs', card['id'])
    require(card['workspace_id'] == client.workspace and card['project_id'] == pid
            and card['status_category'] == 'done' and card.get('assignee_id') == lead['id']
            and len(runs) == 1 and runs[0]['agent_id'] == lead['id'] and runs[0]['status'] == 'completed',
            '缺少新负责人在本项目中完成的单次验收')
    recent_proof(path, card, runs[0])
    no_references(client, aid)
    require(record(client, pid, lead['id'], old['name'], aid) == before, '未完卡清单、状态或执行记录有变化')
    require(client('agent', 'get', aid) == old and client('project', 'get', pid) == project,
            '核查期间旧身份或项目有变化')
    return pid


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old', type=UUID, help='旧专属维护员 UUID')
    parser.add_argument('proof', nargs='?', help='迁移前省略以保存清单，归档时传入验收卡编号')
    args = parser.parse_args()
    client = Multica(purpose='归档工作区')
    aid = str(args.old)
    old = scoped(client, client('agent', 'list'))[aid]
    if not args.proof:
        return verify(client, old, None)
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
