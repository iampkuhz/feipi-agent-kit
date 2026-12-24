#!/usr/bin/env bash
# 仅处理联网补装和升级，不发布配置或注册登录任务。
set -euo pipefail

BOOTSTRAP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ "$(uname -s)" != Darwin || "$(id -u)" == 0 || "${HOME:-}" != /* || "$HOME" == / || ! -d "$HOME" ]]; then
  echo '请以 macOS 普通用户在有效的 HOME 下运行 ./workbench upgrade mac。' >&2
  exit 2
fi

# 全量与分组共用同一顺序，单独更新时只执行选中的阶段。
group="${1-all}"
if [[ $# -gt 1 || ! "$group" =~ ^(all|brew|tools|apps)$ ]]; then
  echo '用法：./workbench upgrade mac [brew|tools|apps]' >&2
  exit 2
fi
stages=()
labels=()
if [[ "$group" == all || "$group" == brew ]]; then
  stages+=(brew)
  labels+=(Homebrew)
fi
if [[ "$group" == all || "$group" == tools ]]; then
  stages+=(node rust agents ohmyzsh)
  labels+=(Node/npm Rust "Agent CLI" oh-my-zsh)
fi
if [[ "$group" == all || "$group" == apps ]]; then
  stages+=(apps desktop-extras)
  labels+=(桌面清单 原生桌面应用)
fi
for index in "${!stages[@]}"; do
  stage="${stages[$index]}"
  printf '[%s/%s] %s\n' "$((index + 1))" "${#stages[@]}" "${labels[$index]}"
  if [[ "$stage" == node || "$stage" == agents ]]; then
    # 只在工具组激活 nvm。安装子进程不能更新父进程环境，在 CLI 阶段重新激活。
    # shellcheck source=bootstrap/environment.sh
    source "$BOOTSTRAP_DIR/environment.sh"
  fi
  # 已完成阶段可重用，失败通过 Bash 的退出码返回工作台。
  bash "$BOOTSTRAP_DIR/$stage.sh" install
done
