#!/usr/bin/env bash
set -euo pipefail

URL="${1:-}"
OUT_DIR="${2:-./downloads}"
MODE="${3:-video}"

usage() {
  cat <<'USAGE'
用法:
  bash scripts/download_video.sh <url> [output_dir] [mode] [--opencli]

参数:
  mode: dryrun | video | audio | subtitle | whisper
  --opencli：仅明确要求 video 时，先在后台核对站点详情再独立下载
USAGE
}

detect_source() {
  local url="$1"

  if [[ "$url" =~ ^https?://([a-zA-Z0-9-]+\.)?(youtube\.com|youtu\.be)(/|$) ]]; then
    echo "youtube"
    return 0
  fi

  if [[ "$url" =~ ^https?://([a-zA-Z0-9-]+\.)?(bilibili\.com|b23\.tv)(/|$) ]]; then
    echo "bilibili"
    return 0
  fi

  if [[ "$url" =~ ^https://(www\.)?drvoice\.cn/v2/(speaker|article)/[0-9]+/?$ ]]; then
    echo "drvoice"
    return 0
  fi
  if [[ "$url" =~ ^https?://(www\.)?(xiaohongshu\.com|xhslink\.com|xhslink\.cn)(/|$) ]]; then
    echo "xiaohongshu"
    return 0
  fi
  echo "不支持的视频来源: $url（支持 YouTube / Bilibili / 小红书 / 严道单讲或文章视频）" >&2
  return 1
}

if [[ -z "$URL" || $# -gt 4 || ( $# -eq 4 && ( "$4" != --opencli || "$MODE" != video ) ) ]]; then
  usage
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ $# -eq 4 ]]; then
  exec python3 "$SCRIPT_DIR/opencli_media.py" download "$URL" "$OUT_DIR"
fi
if [[ ! "$URL" =~ ^https?:// ]]; then
  exec python3 "$SCRIPT_DIR/lib/read_local_media.py" "$URL" "$OUT_DIR" "$MODE"
fi
SOURCE="$(detect_source "$URL")"

case "$SOURCE" in
  xiaohongshu)
    TARGET_SCRIPT="$SCRIPT_DIR/download_xiaohongshu.sh"
    ;;
  drvoice)
    TARGET_SCRIPT="$SCRIPT_DIR/download_drvoice.sh"
    ;;
  youtube)
    TARGET_SCRIPT="$SCRIPT_DIR/download_youtube.sh"
    ;;
  bilibili)
    TARGET_SCRIPT="$SCRIPT_DIR/download_bilibili.sh"
    ;;
  *)
    echo "未知来源: $SOURCE" >&2
    exit 1
    ;;
esac

if [[ ! -x "$TARGET_SCRIPT" ]]; then
  echo "缺少来源适配脚本或不可执行: $TARGET_SCRIPT" >&2
  exit 1
fi

echo "source=$SOURCE"
exec bash "$TARGET_SCRIPT" "$URL" "$OUT_DIR" "$MODE"
