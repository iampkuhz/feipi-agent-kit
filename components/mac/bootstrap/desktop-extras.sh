#!/bin/bash
# 补齐没有纳入共享 Homebrew 清单的原生发布包；只使用 macOS 自带工具，可先安装代理。
set -euo pipefail
bootstrap_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mode="${1:-check}"
selection="${2:-all}"
if [[ $# -gt 2 || ("${mode}" != plan && "${mode}" != check && "${mode}" != install) ]]; then
  echo '用法：bash bootstrap/desktop-extras.sh plan|check|install [all|flclash|omlx]' >&2
  exit 2
fi
case "${selection}" in all | flclash | omlx) ;; *)
  echo '未知应用。' >&2
  exit 2
  ;;
esac
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 || "$(id -u)" == 0 ]]; then
  echo '这些发布包仅供 Apple Silicon macOS 普通用户安装。' >&2
  exit 1
fi
os_major="$(sw_vers -productVersion | cut -d. -f1)"
case "${os_major}" in 15 | 26 | 27) ;; *)
  echo '当前 oMLX 包只覆盖 macOS 15、26、27。' >&2
  exit 1
  ;;
esac
cache_dir="${XDG_CACHE_HOME:-${HOME}/Library/Caches}/feipi-workbench/downloads"
temp_dir=""
mount_dir=""
cleanup() {
  if [[ -n "${mount_dir}" ]]; then hdiutil detach -quiet "${mount_dir}" || true; fi
  if [[ -n "$temp_dir" ]]; then
    if [[ -e "$temp_dir/previous.app" ]]; then
      echo "保留原应用备份：$temp_dir/previous.app" >&2
    else
      rm -rf "$temp_dir"
    fi
  fi
}
trap cleanup EXIT

digest_matches() {
  [[ -f "$1" ]] && [[ "$(shasum -a 256 "$1" | awk '{print $1}')" == "$2" ]]
}

app_version() {
  /usr/libexec/PlistBuddy -c Print:CFBundleShortVersionString "$1/Contents/Info.plist"
}

check_app() {
  local app="$1" expected_id="$2" actual_id
  # 身份不符或损坏的目录明确失败，不能把同名目录当作安装完成。
  actual_id="$(/usr/libexec/PlistBuddy -c Print:CFBundleIdentifier "${app}/Contents/Info.plist")" || return 1
  [[ "${actual_id}" == "${expected_id}" ]] || {
    echo "应用身份不符：${app}" >&2
    return 1
  }
  # 函数在命令替换中执行，不能依赖 Bash 的隐式 errexit 传播检查失败。
  codesign --verify --deep --strict "${app}" || return 1
  app_version "${app}"
}

resolve_release() {
  local release="$temp_dir/release.json" tag count i asset digest
  curl -fsSL --retry 2 --connect-timeout 15 --max-time 90 \
    "https://api.github.com/repos/$repo/releases/latest" -o "$release"
  tag="$(plutil -extract tag_name raw -o - "$release")"
  [[ "$tag" =~ ^v[0-9]+[.][0-9]+[.][0-9]+$ ]] || {
    echo "无法解析 $repo 的稳定版本。" >&2
    exit 1
  }
  version="${tag#v}"
  count="$(plutil -extract assets raw -o - "$release")"
  for ((i = 0; i < count; i++)); do
    asset="$(plutil -extract "assets.$i.name" raw -o - "$release")"
    case "$name/$os_major/$asset" in
    flclash/*/flclash-macos-arm64.dmg | omlx/15/oMLX-"$version"-macos15.dmg | omlx/15/oMLX-"$version"-macos15-sequoia.dmg | omlx/2[67]/oMLX-"$version"-macos26-27.dmg) ;;
    *) continue ;;
    esac
    digest="$(plutil -extract "assets.$i.digest" raw -o - "$release")"
    [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || break
    sha="${digest#sha256:}"
    url="https://github.com/$repo/releases/download/$tag/$asset"
    return
  done
  echo "$repo 未找到匹配系统且带 SHA-256 的 DMG。" >&2
  exit 1
}

check_notarization() {
  if ! xcode-select -p >/dev/null 2>&1 || ! xcrun --find stapler >/dev/null 2>&1; then
    echo 'oMLX 公证票据检查需要 CLT；先运行 scripts/bootstrap/prerequisites.sh install。' >&2
    exit 1
  fi
  if ! xcrun stapler validate "$1" >/dev/null 2>&1; then
    if [[ "$2" != install ]]; then
      echo 'oMLX 缺少有效公证票据。' >&2
      exit 1
    fi
    xcrun stapler staple "$1"
    xcrun stapler validate "$1"
  fi
  [[ -x "$1/Contents/MacOS/omlx-cli" ]]
}

install_release() {
  temp_dir="$(mktemp -d "${TMPDIR:-/tmp}/feipi-desktop-extra.XXXXXX")"
  resolve_release
  if [[ -n "$installed_version" ]] && ! awk -v old="$installed_version" -v new="$version" 'BEGIN {
    split(old, a, "[.]"); split(new, b, "[.]")
    for (i=1; i<=3; i++) if (a[i]+0 != b[i]+0) exit !(a[i]+0 < b[i]+0)
    exit 1
  }'; then
    echo "$name 已是 ${installed_version}，无需升级。"
    return
  fi
  if [[ ! -w /Applications ]]; then
    echo "当前用户无法写入 /Applications，请单独处理 $name 的安装。" >&2
    exit 1
  fi
  mkdir -p "$cache_dir"
  local archive="$cache_dir/$name-$version.dmg"
  if ! digest_matches "$archive" "$sha"; then
    curl -fL --retry 2 --connect-timeout 15 --max-time 1800 "$url" -o "$temp_dir/download.dmg"
    digest_matches "$temp_dir/download.dmg" "$sha" || {
      echo "摘要不符：$name" >&2
      exit 1
    }
    mv "$temp_dir/download.dmg" "$archive"
  fi
  mount_dir="$temp_dir/mount"
  mkdir "$mount_dir"
  hdiutil attach -quiet -nobrowse -readonly -mountpoint "$mount_dir" "$archive"
  [[ "$(check_app "$mount_dir/$payload" "$bundle_id")" == "$version" ]] || {
    echo "发布包版本不符：$name" >&2
    exit 1
  }
  local staged="$temp_dir/$payload"
  ditto "$mount_dir/$payload" "$staged"
  hdiutil detach -quiet "$mount_dir"
  mount_dir=""
  if [[ "$name" == omlx ]]; then check_notarization "$staged" install; fi
  # 只更新本入口写入来源标识且版本仍匹配的实例。旧机手工安装的同名应用保持原样。
  xattr -w com.feipi.workbench.source "$repo@$version" "$staged"
  [[ "$(check_app "$staged" "$bundle_id")" == "$version" ]]
  if [[ -n "$installed_version" ]]; then mv "$target" "$temp_dir/previous.app"; fi
  if ! mv "$staged" "$target"; then
    if [[ -d "$temp_dir/previous.app" && ! -e "$target" ]]; then mv "$temp_dir/previous.app" "$target"; fi
    exit 1
  fi
  rm -rf "$temp_dir/previous.app"
  echo "$name 已安装 ${version}（SHA-256 已校验）。"
}

while IFS=$'\t' read -r name payload bundle_id repo; do
  [[ -n "$name" && "$name" != \#* ]] || continue
  [[ "$selection" == all || "$selection" == "$name" ]] || continue
  target="/Applications/$payload"
  if [[ "$mode" == plan ]]; then
    echo "$name 从 $repo 更新至最新稳定版 → ${target}；保留外部安装。"
    continue
  fi
  installed_version=""
  action="$mode"
  if [[ -e "$target" || -L "$target" ]]; then
    installed_version="$(check_app "$target" "$bundle_id")"
    [[ -n "$installed_version" ]] || {
      echo "无法读取应用版本：$target" >&2
      exit 1
    }
    if [[ -L "$target" || "$(xattr -p com.feipi.workbench.source "$target" 2>/dev/null || true)" != "$repo@$installed_version" ]]; then
      echo "$name 保留外部版本 ${installed_version}。"
      action=check
    fi
  elif [[ "$mode" == check ]]; then
    echo "缺少 ${name}：$target" >&2
    exit 1
  fi
  if [[ "$action" == install ]]; then
    install_release
    rm -rf "$temp_dir"
    temp_dir=""
  fi
  if [[ "$name" == omlx ]]; then
    check_notarization "$target" "$action"
    launcher="${HOME}/.local/bin/omlx"
    executable="${target}/Contents/MacOS/omlx-cli"
    [[ -x "${executable}" ]]
    expected="$(printf '#!/bin/bash\nexec %q "$@"\n' "${executable}")"
    if [[ "${mode}" == install ]]; then
      mkdir -p "$(dirname "${launcher}")"
      if [[ -e "${launcher}" || -L "${launcher}" ]]; then
        [[ -f "${launcher}" && ! -L "${launcher}" && "$(cat "${launcher}")" == "${expected}" ]] || {
          echo "保留已有入口，请先审查冲突：${launcher}" >&2
          exit 1
        }
      else
        printf '%s\n' "${expected}" >"${launcher}"
        chmod 755 "${launcher}"
      fi
    fi
    [[ -x "${launcher}" && -f "${launcher}" && ! -L "${launcher}" && "$(cat "${launcher}")" == "${expected}" ]] || {
      echo "缺少或冲突的入口：${launcher}" >&2
      exit 1
    }
  fi
done <"${bootstrap_dir}/../config/desktop-extras.tsv"
