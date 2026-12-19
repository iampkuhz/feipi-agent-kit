#!/bin/bash
# 最小系统可能还没有工作台需要的 Python，因此入口先用 Bash 补齐依赖。
set -euo pipefail
if [[ "$(uname -s)" != Linux || ! -r /etc/os-release ]]; then
  echo "Linux 终端组件仅支持 Ubuntu 和 Debian。" >&2
  exit 1
fi
# shellcheck source=/dev/null
. /etc/os-release
case "${ID:-}" in
ubuntu | debian) ;;
*)
  echo "暂不支持 ${PRETTY_NAME:-当前系统}，请使用 Ubuntu 或 Debian。" >&2
  exit 1
  ;;
esac
if [[ -z "${HOME:-}" || "$HOME" != /* || "$HOME" == / || ! -d "$HOME" ]] ||
  [[ "${1:-}" == install && "$EUID" == 0 && -n "${SUDO_USER:-}" ]]; then
  echo "请以目标用户在自己的 HOME 执行，不要 sudo 整个工作台。" >&2
  exit 1
fi

# 已有可用命令时无需刷新软件包索引，也无需管理员权限。
missing=()
for cmd in python3 git zsh; do
  command -v "$cmd" >/dev/null || missing+=("$cmd")
done
[[ -s /etc/ssl/certs/ca-certificates.crt ]] || missing+=(ca-certificates)
if ((${#missing[@]})); then
  if [[ "${1:-}" != install ]]; then
    echo "缺少依赖：${missing[*]}，请运行 ./workbench install linux。" >&2
    exit 1
  fi
  prefix=()
  if ((EUID != 0)); then
    if ! command -v sudo >/dev/null; then
      echo "请管理员先执行 apt-get update 和 apt-get install ${missing[*]}。" >&2
      exit 1
    fi
    prefix=(sudo)
  fi
  echo "准备安装 ${missing[*]}"
  "${prefix[@]}" apt-get update
  "${prefix[@]}" apt-get install -y --no-install-recommends "${missing[@]}"
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "工作台需要 Python 3.11 或更新版本，请检查 PATH。")'
