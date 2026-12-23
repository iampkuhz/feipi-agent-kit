#!/usr/bin/env bash
# 激活已有 Homebrew、用户 CLI、nvm default 与 Cargo 路径；不安装、不加载 shell 启动文件。
# 供 bootstrap/check/Agent 安装共用；直接执行 check 时实际核验 Node/npm。
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  set -euo pipefail
  if [[ "${1:-check}" != check || $# -gt 1 ]]; then
    echo '用法：bash bootstrap/environment.sh check' >&2
    exit 2
  fi
fi
# 复用公开的路径规则。只接收工具目录，不把私有服务变量导入安装进程。
# -f 关闭自动启动，ZDOTDIR 指向源码，避免执行 HOME 中的个人启动脚本。
bootstrap_zsh_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/zsh"
if [[ -r "$bootstrap_zsh_dir/.zshenv" ]] && command -v zsh >/dev/null 2>&1; then
  # NUL 分隔允许目录包含空格；不使用 eval 解析子进程输出。
  while IFS= read -r -d '' bootstrap_setting; do
    case "$bootstrap_setting" in
    PATH=* | NVM_DIR=* | NVM_BIN=* | CARGO_HOME=* | JAVA_HOME=*) export "${bootstrap_setting?}" ;;
    esac
  done < <(ZDOTDIR="$bootstrap_zsh_dir" zsh -fc '
    source "$ZDOTDIR/.zshenv" || exit 1
    for key in PATH NVM_DIR NVM_BIN CARGO_HOME JAVA_HOME; do
      if [[ -n ${(P)key:-} ]]; then printf "%s=%s\0" "$key" "${(P)key}"; fi
    done
  ')
fi
unset bootstrap_zsh_dir bootstrap_setting
if ! command -v brew >/dev/null 2>&1; then
  # SSH 和非交互 Bash 不读交互 Zsh 配置，仍应发现机器上已安装的原生 Homebrew。
  for bootstrap_brew_prefix in /opt/homebrew /usr/local; do
    if [[ -x "$bootstrap_brew_prefix/bin/brew" ]]; then
      export PATH="$bootstrap_brew_prefix/bin:$bootstrap_brew_prefix/sbin:$PATH"
      break
    fi
  done
  unset bootstrap_brew_prefix
fi
export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
# oMLX 首次打开会创建原生入口并检查 PATH；预先保留目录位置，避免重复入口触发弹窗。
# 通用 ~/.local/bin 仍可在应用尚未打开时提供已安装 CLI。
for bootstrap_bin in "${CARGO_HOME:-$HOME/.cargo}/bin" "$HOME/.local/bin" "$HOME/.omlx/bin"; do
  case ":$PATH:" in
  *":$bootstrap_bin:"*) ;;
  *) export PATH="$bootstrap_bin:$PATH" ;;
  esac
done
unset bootstrap_bin
if [[ -s "$NVM_DIR/nvm.sh" && (-z "${NVM_BIN:-}" || ! -x "$NVM_BIN/node") ]]; then
  # nvm 不兼容 nounset；恢复调用方原有选项，且检查时不维护 current 链接。
  bootstrap_had_nounset=0
  case "$-" in *u*) bootstrap_had_nounset=1 ;; esac
  set +u
  # shellcheck source=/dev/null
  source "$NVM_DIR/nvm.sh" --no-use
  # nvm 克隆成功、Node 尚未安装时，环境激活不能挡住 node.sh 的续装入口。
  # 已有版本或 default 的故障仍然交给 nvm 报错，不替换用户选择。
  if [[ "$(nvm version default)" != N/A || -d "$NVM_DIR/versions/node" ||
    -e "$NVM_DIR/alias/default" || -L "$NVM_DIR/alias/default" ]]; then
    NVM_SYMLINK_CURRENT=false nvm use --silent default
  fi
  if [[ "$bootstrap_had_nounset" == 1 ]]; then set -u; fi
  unset bootstrap_had_nounset
fi
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  command -v node
  node --version
  npm --version
fi
