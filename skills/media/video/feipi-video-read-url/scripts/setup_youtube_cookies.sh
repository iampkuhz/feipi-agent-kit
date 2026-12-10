#!/usr/bin/env bash
set -euo pipefail
if [[ $# -gt 1 ]]; then
  printf '%s\n' '用法：bash scripts/setup_youtube_cookies.sh [--check]' >&2
  exit 1
fi

case "${1:-}" in
  "")
    cat <<'GUIDE'
在执行当前任务的机器上，把已授权的 YouTube Netscape Cookie 文件路径设置为 AGENT_YOUTUBE_COOKIE_FILE。
当前 shell 的设置只会传给它启动的进程。独立运行的 Codex 或 Multica 需要在实际执行环境里配置这个变量。
配置后可运行本脚本 --check 检查本地文件。实际授权由原视频的提取结果确认。
GUIDE
    ;;
  --check)
    if ! command -v python3 >/dev/null 2>&1; then
      echo "缺少 python3，请先安装视频 Skill 的依赖。" >&2
      exit 1
    fi
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    exec python3 "$SCRIPT_DIR/lib/youtube_credentials.py"
    ;;
  -h|--help)
    printf '%s\n' '用法：bash scripts/setup_youtube_cookies.sh [--check]'
    ;;
  *)
    printf '%s\n' '用法：bash scripts/setup_youtube_cookies.sh [--check]' >&2
    exit 1
    ;;
esac
