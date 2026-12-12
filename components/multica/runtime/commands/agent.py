"""workbench multica agent。"""
import os

from lib.agents import apply_agents, bindings, resolve_agents
from lib.cli import CommandError, Multica, add_target_options
from lib.config import agent_configs


def run(args):
    if os.environ.get('MULTICA_TASK_ID') or os.environ.get('MULTICA_TOKEN', '').startswith('mat_'):
        raise CommandError('Agent 配置应在管理员终端发布')
    client = Multica(args)
    roles = agent_configs(client.runtime['provider'], args.name_prefix)
    if args.role:
        unknown = set(args.role) - roles.keys()
        if unknown:
            raise CommandError(f'未知角色：{", ".join(sorted(unknown))}')
        roles = {key: roles[key] for key in dict.fromkeys(args.role)}
    current = resolve_agents(client, roles, bindings(args.bind), allow_create=True)
    apply_agents(client, roles, current, args.preview)


def register(commands):
    entry = commands.add_parser('agent', help='管理工程 Agent')
    parser = entry.add_subparsers(dest='operation', required=True).add_parser('apply', help='按逐角色声明安装 Agent')
    add_target_options(parser)
    parser.add_argument('--role', action='append', help='只应用指定角色，可重复')
    parser.add_argument('--bind', action='append', default=[], metavar='ROLE=UUID', help='显式接管同 runtime 上的既有 Agent')
    parser.set_defaults(run=run)
