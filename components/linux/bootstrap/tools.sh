#!/bin/bash
# 登录和 doctor 只读用户环境，查询上游的动作仅由 install 触发。
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
export PYENV_ROOT="${PYENV_ROOT:-$HOME/.pyenv}"
export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
export SDKMAN_DIR="${SDKMAN_DIR:-$HOME/.sdkman}"
for tool in curl tar gzip zip unzip; do
  command -v "$tool" >/dev/null || { echo "缺少 ${tool}，请重新安装 Linux 组件。" >&2; exit 1; }
done
if [[ "${1:-check}" == install ]]; then
  interpreter=python3
  command -v python3 >/dev/null || interpreter=/usr/libexec/platform-python
  "$interpreter" -IB "$(dirname "$0")/releases.py"
fi
nvim --version >/dev/null
PATH="$PYENV_ROOT/bin:$PATH" pyenv --version >/dev/null
[[ -s "$NVM_DIR/nvm.sh" ]] || { echo "找不到 $NVM_DIR/nvm.sh" >&2; exit 1; }
bash -n "$NVM_DIR/nvm.sh"
if [[ ! -s "$SDKMAN_DIR/var/candidates" || ! -s "$SDKMAN_DIR/var/platform" ||
  ! -s "$SDKMAN_DIR/src/sdkman-main.sh" || ! -s "$SDKMAN_DIR/bin/sdkman-init.sh" ]]; then
  echo "SDKMAN! 安装不完整，请检查 ${SDKMAN_DIR}。" >&2
  exit 1
fi
bash -n "$SDKMAN_DIR/bin/sdkman-init.sh"
echo "Neovim、pyenv、nvm 和 SDKMAN! 已就绪。"
