#!/usr/bin/env python3
"""检查 Agent CLI 并通过包管理器安装或更新受管工具。"""
import argparse
from pathlib import Path
import shutil
import subprocess

INSTALL_COMMANDS = {
    'codex': ('brew', 'install', '--cask', 'codex'),
    'qwen': ('npm', 'install', '-g', '--no-audit', '--no-fund', '@qwen-code/qwen-code@latest'),
    'claude': ('brew', 'install', '--cask', 'claude-code'),
    'qodercli': ('brew', 'install', '--cask', 'qoderai/qoder/qodercli'),
}


def managed_update(command, path):
    """确认当前命令属于目标包，避免替换其他渠道的安装。"""
    executable = Path(path).resolve()
    if command[0] == 'npm':
        root = subprocess.check_output(['npm', 'root', '-g'], text=True, timeout=30).strip()
        if (Path(root) / '@qwen-code/qwen-code').resolve() in executable.parents:
            return command
    else:
        casks = subprocess.check_output(['brew', '--caskroom'], text=True, timeout=30).strip()
        if (Path(casks) / command[-1].split('/')[-1]).resolve() in executable.parents:
            return ('brew', 'upgrade', '--cask', command[-1])
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'install', 'check'], default='check', nargs='?')
    args = parser.parse_args()
    missing = []
    updates = {}
    # 先检查命令路径，已有安装沿用原渠道。
    for name in INSTALL_COMMANDS:
        path = shutil.which(name)
        if path:
            print(f'{name}：{path}', flush=True)
            if args.action == 'install':
                command = managed_update(INSTALL_COMMANDS[name], path)
                if command:
                    updates[name] = command
                else:
                    print(f'{name} 沿用外部安装渠道。')
        else:
            print(f'{name}：缺失，可运行 {" ".join(INSTALL_COMMANDS[name])}', flush=True)
            missing.append(name)
    if args.action == 'plan':
        return
    if args.action == 'check' and missing:
        raise ValueError('缺少 Agent CLI：'+', '.join(missing))
    updates.update((name, INSTALL_COMMANDS[name]) for name in missing)
    for name, command in updates.items():
        subprocess.run(command, check=True, timeout=1200)
        if not shutil.which(name):
            raise ValueError(name+' 安装后未出现在 PATH 中。')
    print('四个 Agent CLI 均已找到；账号认证和真实任务另行验收。')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
