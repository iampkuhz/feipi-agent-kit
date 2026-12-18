"""原卡接续、受管恢复及独立设备维护。日常工作区升级使用 workbench multica apply。"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from lib.cli import Multica
from lib.config import agent_configs, workflow_config
from lib.maintenance import maintenance
from lib.skills import skill_versions, workspace_skill_sources


def main():
    os.umask(0o077)
    cmd = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    tasks = cmd.add_subparsers(dest='operation', required=True)
    tasks.add_parser('preview', help='离线校验并显示完整流程与角色')
    for name, help_text in [('evaluate', '离线核对一个原卡检查点'),
                            ('advance', '原席提交当前 General 验收并核实换列或一次检查')]:
        task = tasks.add_parser(name, help=help_text)
        task.add_argument('checkpoint', type=Path)
        task.add_argument('--sources', type=Path, help='由当前运行独立回查的私有来源清单')
    monitor = tasks.add_parser('monitor', help='预览、逐步发布、核对工作区异常重审或只读筛选')
    monitor.add_argument('mode', choices=['plan', 'apply', 'verify', 'scan'])
    monitor.add_argument('request', type=Path)
    routes = tasks.add_parser('routes', help='运维、日常和资讯的单项目配置')
    routes.add_argument('mode', choices=['plan', 'apply', 'verify', 'rollback'])
    routes.add_argument('request', type=Path)
    controlled = tasks.add_parser('deliver', help='运维任务按已复核请求发布、关联或回退')
    controlled.add_argument('request', type=Path)
    retire = tasks.add_parser('retire-switch', help='原机管理终端核对旧版只读关联意图')
    retire.add_argument('mode', choices=['plan', 'apply', 'verify', 'rollback'])
    retire.add_argument('request', type=Path)
    retire.add_argument('--expected', help='只读预览返回的处置指纹')
    for name, help_text in [('plan', '只读核查目标项目和配置差异'),
                            ('scan', '只读核对 General 项目异常，按变化报告'),
                            ('release', '发布独立定义或执行零迁移关联')]:
        sub = tasks.add_parser(name, help=help_text)
        sub.add_argument('project', type=lambda x: str(UUID(x)), metavar='项目UUID')
        if name == 'scan':
            sub.add_argument('--records', type=Path, help='已核验的脱敏证据，按工单 UUID 索引')
            sub.add_argument('--ledger', type=Path, required=True, help='项目私有对账数据库')
        else:
            sub.add_argument('--rollback', action='store_true', help='按已核实的原回执恢复流程')
        if name == 'release':
            sub.add_argument('--approval', type=Path, required=True, help='已复核的本机发布记录')
    tasks.add_parser('collection', help='安装本机长时采集入口和终态通知（macOS）')
    tasks.add_parser('device', help='安装独立试跑身份，不重绑已有角色')
    entry = tasks.add_parser('entry', help='按原绑定修复单个项目的本机入口')
    entry.add_argument('project', help='项目全名或 ID')
    args = cmd.parse_args()
    if args.operation == 'collection':
        from lib.collect import install
        install(Multica(purpose='绑定本机采集终态通知'))
        return 0
    if args.operation == 'device':
        from lib.device import device
        roles = agent_configs('codex')
        device(Multica(purpose='设备试跑'), roles, workspace_skill_sources(roles), workflow_config(roles))
        return 0
    if args.operation == 'entry':
        from lib.projects import projects
        roles = agent_configs('codex')
        return projects(Multica(purpose='修复本机入口'), SimpleNamespace(names=[args.project], prepare=True),
                        roles, workflow_config(roles), skill_versions(workspace_skill_sources(roles))) or 0
    return maintenance(args)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, EOFError, KeyError, TypeError, subprocess.SubprocessError) as error:
        sys.exit(f'Multica 维护失败（{error}）')
