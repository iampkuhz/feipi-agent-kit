#!/bin/bash
# 极简系统可能还没有 Python，先用 Bash 识别发行版和现有命令。
set -euo pipefail
mode="${1:-check}"
if [[ "$(uname -s)" != Linux || ! -r /etc/os-release ]]; then
  echo "Linux 终端组件需要 Ubuntu、Debian 或 Alibaba Cloud Linux 3。" >&2
  exit 1
fi
# shellcheck source=/dev/null
. /etc/os-release
case "${ID:-}:${VERSION_ID:-}" in
ubuntu:* | debian:*)
  manager=apt-get
  bundle=/etc/ssl/certs/ca-certificates.crt
  git_package=git
  ;;
alinux:3 | alinux:3.*)
  manager=dnf
  command -v dnf >/dev/null || manager=yum
  bundle=/etc/pki/tls/certs/ca-bundle.crt
  git_package=git-core
  ;;
*)
  echo "暂不支持 ${PRETTY_NAME:-当前系统}，请使用 Ubuntu、Debian 或 Alibaba Cloud Linux 3。" >&2
  exit 1
  ;;
esac
if [[ -z "${HOME:-}" || "$HOME" != /* || "$HOME" == / || ! -d "$HOME" ]] ||
  [[ "$mode" == install && "$EUID" == 0 && -n "${SUDO_USER:-}" ]]; then
  echo "请以目标用户在自己的 HOME 执行，不要 sudo 整个工作台。" >&2
  exit 1
fi

missing=()
for tool in curl tar gzip; do
  command -v "$tool" >/dev/null || missing+=("$tool")
done
if [[ "$manager" == apt-get ]]; then
  for tool in zip unzip; do
    command -v "$tool" >/dev/null || missing+=("$tool")
  done
fi
if ! command -v python3 >/dev/null && [[ ! -x /usr/libexec/platform-python ]]; then
  missing+=(python3)
fi
command -v git >/dev/null || missing+=("$git_package")
[[ -s "$bundle" ]] || missing+=(ca-certificates)
if ! command -v zsh >/dev/null && [[ -x "$HOME/.local/bin/zsh" ]]; then
  export PATH="$PATH:$HOME/.local/bin"
fi
if ! command -v zsh >/dev/null && [[ "$ID" != alinux || "$mode" != install || "$EUID" == 0 ]]; then
  missing+=(zsh)
fi
# 只复查由这个入口补装的系统包。
state="$HOME/.local/state/feipi-workbench"
record="$state/linux-packages"
if [[ "$mode" == install && ! -L "$record" && -f "$record" && -s "$record" ]]; then
  while IFS= read -r previous; do
    case "$previous" in
    curl | tar | gzip | zip | unzip | git | git-core | ca-certificates | python3 | zsh)
      if [[ " ${missing[*]} " != *" $previous "* ]]; then
        missing+=("$previous")
      fi
      ;;
    esac
  done <"$record"
fi
if ((${#missing[@]})); then
  if [[ "$mode" != install ]]; then
    echo "缺少依赖：${missing[*]}，请运行 ./workbench install linux。" >&2
    exit 1
  fi
  prefix=()
  if ((EUID != 0)); then
    if ! command -v sudo >/dev/null; then
      echo "请管理员先用 $manager install ${missing[*]} 补齐依赖。" >&2
      exit 1
    fi
    prefix=(sudo)
  fi
  for dir in "$HOME/.local" "$HOME/.local/state" "$state" "$record"; do
    if [[ -L "$dir" ]]; then echo "保留外部链接：$dir" >&2; exit 1; fi
  done
  echo "检查并安装受管软件包 ${missing[*]}"
  if [[ "$manager" == apt-get ]]; then
    "${prefix[@]}" apt-get update
    "${prefix[@]}" apt-get install -y --no-install-recommends "${missing[@]}"
  else
    "${prefix[@]}" "$manager" --refresh install -y "${missing[@]}"
  fi
  mkdir -p "$state"
  printf '%s\n' "${missing[@]}" >"$record"
fi
if [[ "$mode" == install && "$ID" == alinux ]] && {
  [[ -L "$HOME/.local/bin/zsh" || -e "$HOME/.local/bin/zip" || -e "$HOME/.local/bin/unzip" ]] ||
    ! command -v zsh >/dev/null || ! command -v zip >/dev/null || ! command -v unzip >/dev/null
}; then
  interpreter=/usr/libexec/platform-python
  [[ -x "$interpreter" ]] || interpreter=python3
  "$interpreter" -IB "$(dirname "$0")/alinux.py"
fi
if [[ "$ID" == alinux && -L "$HOME/.local/bin/zsh" ]]; then
  link=$(readlink "$HOME/.local/bin/zsh")
  root="${link%/*}"
  [[ "$root" == "$HOME"/.local/share/feipi-workbench/zsh-* && "${link##*/}" == zsh ]] || exit 0
  # 不执行用户启动文件，直接验证 RPM 二进制、行编辑模块和补全文件。
  if [[ ! -r "$root/.zshenv" ]] || ! "$root/usr/bin/zsh" -fs -- "$root" <<'ZSH'
module_path=("$1/usr/lib64/zsh/$ZSH_VERSION")
fpath=("$1/usr/share/zsh/$ZSH_VERSION/functions")
zmodload zsh/zle && autoload -Uz +X compinit
ZSH
  then
    echo "用户 Zsh 不可用，请将 $root 和 $HOME/.local/bin/zsh 移到备份位置后重新执行 ./workbench install linux。" >&2
    exit 1
  fi
fi
