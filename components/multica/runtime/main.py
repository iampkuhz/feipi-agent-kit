"""Multica 组件命令。"""
import argparse
import os
import subprocess
import sys

from commands import agent, feitato, issue, skill, verify, workflow


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog='./workbench multica', description='安装 Multica 工程配置并执行工单辅助命令')
    commands = parser.add_subparsers(dest='command', required=True)
    for module in (skill, agent, workflow, issue, verify, feitato):
        module.register(commands)
    args = parser.parse_args()
    try:
        return args.run(args)
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f'Multica 命令失败：{error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
