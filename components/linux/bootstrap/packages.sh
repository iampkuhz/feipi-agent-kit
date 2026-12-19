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
if ! command -v python3 >/dev/null && [[ ! -x /usr/libexec/platform-python ]]; then
  missing+=(python3)
fi
command -v git >/dev/null || missing+=("$git_package")
[[ -s "$bundle" ]] || missing+=(ca-certificates)
home_zsh=false
if ! command -v zsh >/dev/null; then
  if [[ "$ID" == alinux && "$mode" == install && "$EUID" != 0 ]]; then
    home_zsh=true
  else
    missing+=(zsh)
  fi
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
  echo "准备安装 ${missing[*]}"
  if [[ "$manager" == apt-get ]]; then
    "${prefix[@]}" apt-get update
    "${prefix[@]}" apt-get install -y --no-install-recommends "${missing[@]}"
  else
    "${prefix[@]}" "$manager" install -y "${missing[@]}"
  fi
fi
# 用户目录安装也需要前面的 CA 证书。
if [[ "$home_zsh" == true ]]; then
  bash "$(dirname "$0")/home-zsh.sh"
fi
