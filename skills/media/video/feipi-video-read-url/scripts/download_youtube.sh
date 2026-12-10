#!/usr/bin/env bash
set -euo pipefail

# YouTube 下载脚本（简化版）
#
# 用法：
#   bash scripts/download_youtube.sh <url> [output_dir] [mode]
#
# mode: video | audio | dryrun | subtitle | whisper
#
# 样例（whisper 快/慢档）：
#   bash scripts/download_youtube.sh "<youtube_url>" "./downloads" whisper fast
#   bash scripts/download_youtube.sh "<youtube_url>" "./downloads" whisper
#
# 认证配置：
# - 支持 AGENT_CHROME_PROFILE（浏览器 profile）
# - 支持 AGENT_YOUTUBE_COOKIE_FILE（cookies.txt 文件，Netscape 格式）
# - 默认不提示；仅在触发 bot 检测时给出配置建议
#
# 网络回退配置：
# - 若检测到本地代理端口可用，优先使用代理 http://127.0.0.1:<port>
# - 代理失败再回退直连
# - 未检测到代理时，先尝试直连，再回退代理
# - 可通过 AGENT_VIDEO_PROXY_PORT 覆盖默认端口

URL="${1:-}"
OUT_DIR_RAW="${2:-./downloads}"
MODE="${3:-video}"

normalize_out_dir() {
  local raw="$1"
  if [[ "$raw" == "~" ]]; then
    echo "$HOME"
    return 0
  fi
  if [[ "$raw" == "~/"* ]]; then
    echo "$HOME/${raw:2}"
    return 0
  fi
  echo "$raw"
}

OUT_DIR="$(normalize_out_dir "$OUT_DIR_RAW")"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
YT_COMMON_LIB="$SCRIPT_DIR/lib/yt_dlp_common.sh"

AGENT_CHROME_PROFILE="${AGENT_CHROME_PROFILE:-}"
AGENT_YOUTUBE_COOKIE_FILE_RAW="${AGENT_YOUTUBE_COOKIE_FILE:-}"
AGENT_VIDEO_PROXY_PORT="${AGENT_VIDEO_PROXY_PORT:-}"
AGENT_YOUTUBE_COOKIE_FILE="$(normalize_out_dir "$AGENT_YOUTUBE_COOKIE_FILE_RAW")"

# YouTube 反爬重试策略固定值（不通过环境变量暴露）。
YT_REMOTE_COMPONENTS_DEFAULT="ejs:github"
# client fallback 收敛为单 client 列表，不使用逗号分隔的组合项（如 "web,web_safari"），
# 以免日志和重试语义混乱。删除了 yt-dlp 不支持的 tv_embedded。
# 首次请求不显式指定 player_client，让 yt-dlp 使用默认策略。
# android_vr 默认不放入主链路：当前 yt-dlp 默认已会尝试 android_vr，且其列出
# 的 DASH 音频格式在实际下载时容易 403。如需强制加入，可通过环境变量开启。
YT_CLIENT_FALLBACKS=("web_safari" "ios" "web")
if [[ "${AGENT_YOUTUBE_ENABLE_ANDROID_VR_FALLBACK:-0}" == "1" ]]; then
  YT_CLIENT_FALLBACKS+=("android_vr")
fi
YT_CURRENT_CLIENT_IDX=-1
YT_CLIENT_TRIED=()
YT_BOT_HIT=0
YT_AUTH_RETRY_NOAUTH=0
YT_AUTH_RETRY_WITH_AUTH=0
YT_ACCESS_FAILURE=""
YT_CONNECT_TEST_URL="https://www.youtube.com/generate_204"
YT_CONNECT_TIMEOUT_SEC=8
YT_PROXY_SCHEME_DEFAULT="http"
YT_PROXY_HOST_DEFAULT="127.0.0.1"
YT_PROXY_PORT_DEFAULT="7890"
YT_DLP_NETWORK_ARGS=()
ACTIVE_PROXY_URL=""
YT_NETWORK_ROUTE="direct"
NETWORK_READY_FILE="${AGENT_VIDEO_NETWORK_CACHE_FILE:-$OUT_DIR/.network-ready}"

if [[ -z "$URL" || $# -gt 3 ]]; then
  echo "用法: bash scripts/download_youtube.sh <url> [output_dir] [video|audio|dryrun|subtitle|whisper]" >&2
  exit 1
fi


is_valid_port() {
  local value="${1:-}"
  if [[ ! "$value" =~ ^[0-9]+$ ]]; then
    return 1
  fi
  if (( value < 1 || value > 65535 )); then
    return 1
  fi
  return 0
}

if [[ -n "$AGENT_VIDEO_PROXY_PORT" ]] && ! is_valid_port "$AGENT_VIDEO_PROXY_PORT"; then
  echo "AGENT_VIDEO_PROXY_PORT 必须是 1~65535 的整数，当前: $AGENT_VIDEO_PROXY_PORT" >&2
  exit 1
fi

if [[ -n "$AGENT_YOUTUBE_COOKIE_FILE" ]]; then
  if [[ ! -f "$AGENT_YOUTUBE_COOKIE_FILE" ]]; then
    echo "AGENT_YOUTUBE_COOKIE_FILE 指向的文件不存在: $AGENT_YOUTUBE_COOKIE_FILE" >&2
    exit 1
  fi
  if [[ ! -r "$AGENT_YOUTUBE_COOKIE_FILE" ]]; then
    echo "AGENT_YOUTUBE_COOKIE_FILE 不可读: $AGENT_YOUTUBE_COOKIE_FILE" >&2
    exit 1
  fi
fi

if [[ ! -r "$YT_COMMON_LIB" ]]; then
  echo "缺少当前 skill 的通用脚本: $YT_COMMON_LIB" >&2
  exit 1
fi

# shellcheck disable=SC1090
source "$YT_COMMON_LIB"

YT_RETRY_POLICY_LIB="$SCRIPT_DIR/lib/youtube_retry_policy.sh"
if [[ ! -r "$YT_RETRY_POLICY_LIB" ]]; then
  echo "缺少 YouTube retry policy lib: $YT_RETRY_POLICY_LIB" >&2
  exit 1
fi
# shellcheck disable=SC1090
source "$YT_RETRY_POLICY_LIB"

echo "pipeline_stage=dependency" >&2
yt_common_require_tools "$MODE"
yt_common_init "$OUT_DIR" "$AGENT_CHROME_PROFILE"
trap 'yt_common_finish_identity' EXIT
AUTH_SOURCE="none"

apply_youtube_auth_mode() {
  local mode="${1:-none}"

  YT_COMMON_AUTH_ARGS=()
  case "$mode" in
    none)
      AUTH_SOURCE="none"
      ;;
    cookie_file)
      YT_COMMON_AUTH_ARGS=(--cookies "$AGENT_YOUTUBE_COOKIE_FILE")
      AUTH_SOURCE="cookie_file"
      ;;
    browser_profile)
      YT_COMMON_AUTH_ARGS=(--cookies-from-browser "$AGENT_CHROME_PROFILE")
      AUTH_SOURCE="browser_profile"
      ;;
    *)
      echo "未知认证模式: $mode" >&2
      return 1
      ;;
  esac
}

preferred_youtube_auth_mode() {
  if [[ -n "$AGENT_YOUTUBE_COOKIE_FILE" ]]; then
    echo "cookie_file"
  elif [[ -n "$AGENT_CHROME_PROFILE" ]]; then
    echo "browser_profile"
  else
    echo "none"
  fi
}

retry_with_current_auth_tuned() {
  local err_file="$1"
  shift

  yt_common_run_cmd "$err_file" \
    --remote-components "$YT_REMOTE_COMPONENTS_DEFAULT" \
    "$@"
}

# 遍历剩余 client 执行，直到成功或耗尽。
# 使用局部索引避免状态污染：每次调用从全局 YT_CURRENT_CLIENT_IDX 的下一个开始。
run_with_client_fallbacks() {
  local err_file="$1"
  shift
  local client
  local idx

  idx="$YT_CURRENT_CLIENT_IDX"
  while [[ "$idx" -lt $(( ${#YT_CLIENT_FALLBACKS[@]} - 1 )) ]]; do
    idx=$(( idx + 1 ))
    client="${YT_CLIENT_FALLBACKS[$idx]}"
    YT_CLIENT_TRIED+=("$client")
    echo "client_fallback: 切换到 youtube:player_client=$client" >&2

    if yt_common_run_cmd "$err_file" \
      --remote-components "$YT_REMOTE_COMPONENTS_DEFAULT" \
      --extractor-args "youtube:player_client=$client" \
      "$@"; then
      YT_CURRENT_CLIENT_IDX="$idx"
      return 0
    fi
  done

  return 1
}

if [[ "${AGENT_VIDEO_CONTENT_EXTRACTION:-0}" == 1 && -n "$AGENT_YOUTUBE_COOKIE_FILE" ]]; then
  apply_youtube_auth_mode cookie_file
else
  apply_youtube_auth_mode none
fi

build_proxy_url() {
  local port
  port="${AGENT_VIDEO_PROXY_PORT:-$YT_PROXY_PORT_DEFAULT}"
  echo "$YT_PROXY_SCHEME_DEFAULT://$YT_PROXY_HOST_DEFAULT:$port"
}

is_proxy_port_listening() {
  local port="$1"

  if command -v nc >/dev/null 2>&1; then
    nc -z -w 1 "$YT_PROXY_HOST_DEFAULT" "$port" >/dev/null 2>&1
    return $?
  fi

  if command -v lsof >/dev/null 2>&1; then
    lsof -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1
    return $?
  fi

  return 1
}

enable_proxy_for_yt_dlp() {
  local proxy_url="$1"

  if [[ -z "$proxy_url" ]]; then
    return 1
  fi

  if [[ "$ACTIVE_PROXY_URL" == "$proxy_url" ]]; then
    return 0
  fi

  YT_COMMON_ARGS+=(--proxy "$proxy_url")
  YT_DLP_NETWORK_ARGS=(--proxy "$proxy_url")
  ACTIVE_PROXY_URL="$proxy_url"
  YT_NETWORK_ROUTE="proxy"
}

probe_youtube_connectivity() {
  local proxy_url="${1:-}"
  local -a curl_cmd

  if ! command -v curl >/dev/null 2>&1; then
    # macOS 默认有 curl；若缺失则回退到 yt-dlp 轻量探测。
    local -a ytdlp_cmd
    ytdlp_cmd=(
      "${YT_DLP_BIN:-yt-dlp}"
      --skip-download
      --no-playlist
      --socket-timeout "$YT_CONNECT_TIMEOUT_SEC"
    )
    if [[ -n "$proxy_url" ]]; then
      ytdlp_cmd+=(--proxy "$proxy_url")
    fi
    ytdlp_cmd+=(--print id "https://www.youtube.com/watch?v=BaW_jenozKc")
    "${ytdlp_cmd[@]}" >/dev/null 2>&1
    return $?
  fi

  curl_cmd=(
    curl
    --silent
    --show-error
    --head
    --location
    --max-time "$YT_CONNECT_TIMEOUT_SEC"
    --connect-timeout "$YT_CONNECT_TIMEOUT_SEC"
  )
  if [[ -n "$proxy_url" ]]; then
    curl_cmd+=(--proxy "$proxy_url")
  fi
  curl_cmd+=("$YT_CONNECT_TEST_URL")

  "${curl_cmd[@]}" >/dev/null 2>&1
}

print_proxy_port_guidance() {
  local tested_proxy="$1"
  local retry_cmd
  retry_cmd="AGENT_VIDEO_PROXY_PORT=7891 bash scripts/download_youtube.sh \"$URL\" \"$OUT_DIR_RAW\" \"$MODE\""

  echo "直连 YouTube 失败，且默认代理也不可用: $tested_proxy" >&2
  echo "请提供可用代理端口后重试，例如:" >&2
  echo "  $retry_cmd" >&2
}

ensure_youtube_network_ready() {
  local fallback_proxy proxy_port

  # 同一次 extract 中若已有其他模式完成过网络探测，复用结果。
  if [[ -n "$NETWORK_READY_FILE" && -f "$NETWORK_READY_FILE" ]]; then
    YT_NETWORK_ROUTE="$(cat "$NETWORK_READY_FILE")"
    # 若缓存指示走代理，需重新启用 proxy args（进程间不共享数组）。
    if [[ "$YT_NETWORK_ROUTE" == "proxy" ]]; then
      local proxy_url
      proxy_url="$(build_proxy_url)"
      enable_proxy_for_yt_dlp "$proxy_url"
    fi
    return 0
  fi

  proxy_port="${AGENT_VIDEO_PROXY_PORT:-$YT_PROXY_PORT_DEFAULT}"
  fallback_proxy="$(build_proxy_url)"

  if is_proxy_port_listening "$proxy_port"; then
    echo "检测到本地代理端口可用，优先尝试代理: $fallback_proxy" >&2
    if probe_youtube_connectivity "$fallback_proxy"; then
      enable_proxy_for_yt_dlp "$fallback_proxy"
      echo "已启用代理下载: $fallback_proxy" >&2
      echo "$YT_NETWORK_ROUTE" > "$NETWORK_READY_FILE"
      return 0
    fi
    echo "代理可用但访问 YouTube 失败，回退直连探测。" >&2
  fi

  if probe_youtube_connectivity; then
    YT_NETWORK_ROUTE="direct"
    echo "$YT_NETWORK_ROUTE" > "$NETWORK_READY_FILE"
    return 0
  fi

  echo "检测到 YouTube 直连不可用，开始尝试代理: $fallback_proxy" >&2
  if probe_youtube_connectivity "$fallback_proxy"; then
    enable_proxy_for_yt_dlp "$fallback_proxy"
    echo "已启用代理下载: $fallback_proxy" >&2
    echo "$YT_NETWORK_ROUTE" > "$NETWORK_READY_FILE"
    return 0
  fi

  print_proxy_port_guidance "$fallback_proxy"
  return 1
}

echo "pipeline_stage=network_preflight" >&2
if ! ensure_youtube_network_ready; then
  exit 1
fi

print_bot_guidance() {
  echo "检测到可能的 YouTube bot/风控拦截。" >&2
  echo "请按本 Skill 的 YouTube 授权指引查看终态诊断并继续原视频。" >&2
  if [[ ${#YT_CLIENT_TRIED[@]} -gt 1 ]]; then
    printf "client_tried=%s\n" "${YT_CLIENT_TRIED[*]}" >&2
  fi
}

# 可选回调：yt_common_run 在失败时会调用该函数。
yt_common_on_error() {
  local err_file="$1"
  shift

  if [[ "${AGENT_VIDEO_CONTENT_EXTRACTION:-0}" == 1 ]]; then
    YT_ACCESS_FAILURE="$(yt_common_youtube_access_error "$err_file")"
    if [[ -n "$YT_ACCESS_FAILURE" ]]; then return 1; fi
  fi

  if [[ "$AUTH_SOURCE" != "none" ]] && [[ "$YT_AUTH_RETRY_NOAUTH" -eq 0 ]]; then
    if grep -Eqi "Requested format is not available|Only images are available|n challenge solving failed|Sign in to confirm|confirm you're not a bot|HTTP Error 429|403 Forbidden" "$err_file"; then
      YT_AUTH_RETRY_NOAUTH=1
      echo "检测到带认证请求失败，回退无认证重试..." >&2
      apply_youtube_auth_mode none
      if yt_common_run_cmd "$err_file" "$@"; then
        return 0
      fi
      if is_challenge_error "$err_file" && retry_with_current_auth_tuned "$err_file" "$@"; then
        return 0
      fi
    fi
  fi

  if [[ "$AUTH_SOURCE" == "none" ]] && [[ "$YT_AUTH_RETRY_WITH_AUTH" -eq 0 ]]; then
    if [[ -n "$AGENT_YOUTUBE_COOKIE_FILE" || -n "$AGENT_CHROME_PROFILE" ]]; then
      if grep -Eqi "Sign in to confirm|confirm you're not a bot|HTTP Error 429|403 Forbidden|Subtitles are only available when logged in" "$err_file"; then
        YT_AUTH_RETRY_WITH_AUTH=1
        echo "检测到可能需要登录态，尝试带认证重试..." >&2
        apply_youtube_auth_mode "$(preferred_youtube_auth_mode)"
        if yt_common_run_cmd "$err_file" "$@"; then
          return 0
        fi
        if is_challenge_error "$err_file" && retry_with_current_auth_tuned "$err_file" "$@"; then
          return 0
        fi
      fi
    fi
  fi

  # YouTube JS challenge 失败时，使用远程组件与提取器参数重试一次。
  if is_challenge_error "$err_file"; then
    if retry_with_current_auth_tuned "$err_file" "$@"; then
      return 0
    fi
  fi

  # 认证降级 + tuned 重试都失败后，若属于可重试下载错误，遍历剩余 client 尝试。
  # 仅 whisper 模式（需要真实下载音频）才触发 client fallback；
  # subtitle 模式下字幕缺失不应触发 client 遍历，避免无效重试增加耗时。
  if [[ "$MODE" == "whisper" ]] && is_retryable_youtube_download_error "$err_file"; then
    if run_with_client_fallbacks "$err_file" "$@"; then
      return 0
    fi
  fi

  if grep -Eqi "confirm you're not a bot|Sign in to confirm|403 Forbidden|HTTP Error 429" "$err_file"; then
    YT_BOT_HIT=1
    print_bot_guidance
  fi
  YT_ACCESS_FAILURE="$(yt_common_youtube_access_error "$err_file")"
  if [[ -n "$YT_ACCESS_FAILURE" ]]; then
    echo "diagnostic_code=$YT_ACCESS_FAILURE" >&2
  fi

  return 1
}

run_subtitle_mode() {
  echo "pipeline_stage=subtitle_download" >&2
  local marker subtitle_file text_file subtitle_languages="zh.*,en.*"
  if [[ "${AGENT_VIDEO_LANGUAGE:-}" == en ]]; then subtitle_languages="en.*"; fi

  marker="$(mktemp "$OUT_DIR/.subtitle-marker.XXXXXX")"

  # 一次请求同时覆盖中英字幕，减少多次网络探测耗时。
  yt_common_try \
    --skip-download \
    --write-subs \
    --write-auto-subs \
    --convert-subs vtt \
    --sub-langs "$subtitle_languages" \
    --sub-format "vtt/srt" \
    "$URL" || true

  subtitle_file="$(yt_common_find_new_subtitle_file "$OUT_DIR" "$marker")"
  if [[ -z "$subtitle_file" && -z "$YT_ACCESS_FAILURE" ]]; then
    # 兜底：拉取全部语言，防止站点语言标签不规范。
    yt_common_try \
      --skip-download \
      --write-subs \
      --write-auto-subs \
      --convert-subs vtt \
      --sub-langs "all" \
      --sub-format "vtt/srt" \
      "$URL" || true
    subtitle_file="$(yt_common_find_new_subtitle_file "$OUT_DIR" "$marker")"
  fi
  rm -f "$marker"

  if [[ -n "$YT_ACCESS_FAILURE" && -z "$subtitle_file" ]]; then return 1; fi
  if [[ -z "$subtitle_file" ]]; then
    if [[ "$YT_BOT_HIT" -eq 1 ]]; then
      print_bot_guidance
      echo "subtitle 模式失败：网络或认证问题（非无字幕）。" >&2
    else
      echo "subtitle 模式失败：该视频无匹配字幕（已尝试 $subtitle_languages 和全量语言列表）。" >&2
    fi
    return 1
  fi

  text_file="${subtitle_file%.*}.txt"
  yt_common_subtitle_to_text "$subtitle_file" "$text_file" || return 1
  echo "完成: mode=subtitle, subtitle=$subtitle_file, text=$text_file"
}

run_whisper_mode() {
  local whisper_log used_device used_model audio_file text_file language="${AGENT_VIDEO_LANGUAGE:-zh}"

  whisper_log="$(mktemp "$OUT_DIR/.whisper-mode.XXXXXX")"
  if ! yt_common_run_whisper_mode_from_url "$URL" "$OUT_DIR" "$language" >"$whisper_log" 2>&1; then
    # 标准路径失败，检查是否是格式/下载错误
    if [[ "$(yt_common_last_stage "$whisper_log")" == "media_download" ]] \
      && [[ "${AGENT_VIDEO_CONTENT_EXTRACTION:-0}" != 1 || -z "$(yt_common_youtube_access_error "$whisper_log")" ]] \
      && grep -Eqi "403|HTTP Error|Requested format is not available|Only images" "$whisper_log"; then
      echo "whisper 标准音频下载失败，尝试 format fallback..." >&2
      yt_common_print_diagnostic "$whisper_log" >&2
      rm -f "$whisper_log"
      whisper_log="$(mktemp "$OUT_DIR/.whisper-mode.XXXXXX")"
      if ! yt_common_run_whisper_mode_from_url "$URL" "$OUT_DIR" "$language" yt_common_mode_whisper_audio_with_format_fallback >"$whisper_log" 2>&1; then
        cat "$whisper_log"
        rm -f "$whisper_log"
        return 1
      fi
    else
      cat "$whisper_log"
      rm -f "$whisper_log"
      return 1
    fi
  fi

  cat "$whisper_log"
  used_device="$(LC_ALL=C sed -n 's/^device=//p' "$whisper_log" | tail -n1)"
  used_model="$(LC_ALL=C sed -n 's/^model=//p' "$whisper_log" | tail -n1)"
  audio_file="$(LC_ALL=C sed -n 's/^audio_file=//p' "$whisper_log" | tail -n1)"
  text_file="$(LC_ALL=C sed -n 's/^text_file=//p' "$whisper_log" | tail -n1)"
  rm -f "$whisper_log"

  if [[ -z "$used_device" ]]; then
    used_device="unknown"
  fi
  if [[ -z "$used_model" ]]; then
    used_model="unknown"
  fi

  echo "完成: mode=whisper, engine=omlx, model=$used_model, device=$used_device, audio=$audio_file, text=$text_file"
}

case "$MODE" in
  dryrun)
    yt_common_mode_dryrun "$URL"
    ;;
  audio)
    yt_common_mode_audio "$URL"
    ;;
  video)
    yt_common_mode_video "$URL"
    ;;
  subtitle)
    run_subtitle_mode
    ;;
  whisper)
    run_whisper_mode
    ;;
  *)
    echo "不支持的 mode: $MODE (可选: video|audio|dryrun|subtitle|whisper)" >&2
    exit 1
    ;;
esac

echo "network_route=$YT_NETWORK_ROUTE"
if [[ -n "$ACTIVE_PROXY_URL" ]]; then
  echo "proxy_url=$ACTIVE_PROXY_URL"
fi
echo "auth_source=$AUTH_SOURCE"
echo "完成: mode=$MODE, output_dir=$OUT_DIR"
