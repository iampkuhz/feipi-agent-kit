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
    file="${AGENT_YOUTUBE_COOKIE_FILE:-}"
    if [[ -z "$file" ]]; then
      echo "youtube_cookie_file_not_configured" >&2
      exit 1
    fi
    if [[ "$file" == "~/"* ]]; then file="$HOME/${file:2}"; fi
    if [[ ! -f "$file" || ! -r "$file" ]]; then
      echo "youtube_cookie_file_unavailable" >&2
      exit 1
    fi
    IFS= read -r header < "$file" || true
    case "${header%$'\r'}" in
      '# Netscape HTTP Cookie File'|'# HTTP Cookie File') echo "youtube_cookie_file_ready=1" ;;
      *) echo "youtube_cookie_file_invalid_format" >&2; exit 1 ;;
    esac
    ;;
  -h|--help)
    printf '%s\n' '用法：bash scripts/setup_youtube_cookies.sh [--check]'
    ;;
  *)
    printf '%s\n' '用法：bash scripts/setup_youtube_cookies.sh [--check]' >&2
    exit 1
    ;;
esac
