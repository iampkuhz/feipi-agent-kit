#!/usr/bin/env bash
set -euo pipefail

# 视频 URL 读取 skill 的统一依赖安装/检查脚本
# 依赖：yt-dlp、ffmpeg、Python 3、本地 oMLX 服务与 ASR 模型
#
# 用法：
#   bash scripts/install_deps.sh              # 安装或更新下载依赖并检查 oMLX 转写模型
#   bash scripts/install_deps.sh --check      # 仅检查，不安装

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/lib/yt_dlp_common.sh"

usage() {
  cat <<'USAGE'
用法:
  bash scripts/install_deps.sh [--check]

参数:
  --check     仅检查依赖，不执行安装
USAGE
}

CHECK_ONLY=0
if [[ $# -gt 0 ]]; then
  for arg in "$@"; do
    case "$arg" in
      --check)
        CHECK_ONLY=1
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      *)
        echo "未知参数: $arg" >&2
        usage
        exit 1
        ;;
    esac
  done
fi

need_cmd() {
  local cmd="$1"
  if [[ "$cmd" == "yt-dlp" ]]; then
    yt_common_select_ytdlp || return 1
    yt_common_report_ytdlp_provenance
  else
    command -v "$cmd" >/dev/null 2>&1
  fi
}

check_and_install() {
  local cmd="$1" pkg="$2" selected prefix action=install
  if need_cmd "$cmd"; then
    echo "[OK] $cmd"
    if [[ "$CHECK_ONLY" -eq 1 ]] || ! command -v brew >/dev/null 2>&1; then
      return 0
    fi
    # yt-dlp 可能优先选中 PATH 之外的版本。仅更新实际选中的 Homebrew 工具。
    if [[ "$cmd" == yt-dlp ]]; then
      selected="$YT_DLP_BIN"
    else
      selected=$(command -v "$cmd")
    fi
    prefix=$(brew --prefix "$pkg" 2>/dev/null) || return 0
    if [[ -z "$prefix" || ! "$selected" -ef "$prefix/bin/$cmd" ]]; then
      echo "保留外部工具 ${selected}，请通过原渠道更新。"
      return 0
    fi
    action=upgrade
  elif [[ "$CHECK_ONLY" -eq 1 ]]; then
    echo "[MISS] $cmd"
    return 1
  elif ! command -v brew >/dev/null 2>&1; then
    echo "未安装 Homebrew，请手动安装 ${pkg}。" >&2
    return 1
  fi

  # brew upgrade 会自行判断是否已有新版。刷新一次索引，后续只处理指定软件。
  if [[ "$REFRESHED" -eq 0 ]]; then
    brew update || return 1
    REFRESHED=1
  fi
  HOMEBREW_NO_AUTO_UPDATE=1 brew "$action" --formula "$pkg" || return 1
  need_cmd "$cmd"
}

FAILED=0
REFRESHED=0
check_and_install yt-dlp yt-dlp || FAILED=1
check_and_install ffmpeg ffmpeg || FAILED=1
check_and_install python3 python || FAILED=1

python3 "$SCRIPT_DIR/lib/omlx_transcribe.py" --check || FAILED=1
if [[ "$FAILED" -ne 0 ]]; then
  echo "依赖检查/安装未完全通过。请启动 oMLX 并在服务中配置 Qwen3-ASR-1.7B-8bit；本脚本不修改服务配置或下载模型。" >&2
  exit 1
fi

echo "依赖已就绪。"
