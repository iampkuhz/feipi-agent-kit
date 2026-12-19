#!/bin/bash
# 工具与用户安装的语言版本独立于 dotfiles，复装不重置已有版本目录。
set -euo pipefail
umask 077
mode="${1:-check}"
bin="$HOME/.local/bin"
root="$HOME/.local/share/feipi-workbench/linux"
export PATH="$bin:$PATH"
export PYENV_ROOT="${PYENV_ROOT:-$HOME/.pyenv}"
export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
export SDKMAN_DIR="${SDKMAN_DIR:-$HOME/.sdkman}"

fail() { echo "$*" >&2; exit 1; }
require_new() {
  [[ "$mode" == install ]] || fail "缺少 $1，请运行 ./workbench install linux。"
  [[ "$1" == /* && ! -e "$1" && ! -L "$1" ]] || fail "保留已有或不完整的安装，请检查 $1。"
  mkdir -p "$(dirname "$1")"
}
download() {
  echo "下载 $1"
  curl -fL --retry 2 --connect-timeout 15 --max-time 150 --progress-bar -o "$stage/$1" "$2"
  (cd "$stage" && echo "$3  $1" | sha256sum -c -)
}

arch=$(uname -m)
case "$arch" in
  aarch64)
    platform=linuxarm64
    nvim_arch=arm64
    nvim_sha=d716a3c6758dab49b729b4b78e13ebb6ed9d742b4d65459742a60d4e4ec025d2
    zip_sha=aeca54cdca8e9d75e47f1b9d6b478091e8d3598c8fa3fa15539db597a5fba182
    unzip_sha=73b20afb09a48bb4dee0fbcffd6e9d361f4cb9589a1b211d44592150e00cd289 ;;
  x86_64)
    platform=linuxx64
    nvim_arch=x86_64
    nvim_sha=5d6e30297dfa0743af165c2487039cc620836b6f25975ea30547e0defcbb2e76
    zip_sha=ddd7728fb9fda8430b736c420526e42f3e7b50f5b7b9afee4ff0ead2077bb15e
    unzip_sha=cf2cbee88a5c5ef81fcdba8a2787616ca25df39c6aaae6073fa9ba69bf61d734 ;;
  *) fail "当前架构 $arch 缺少适配的 Neovim 和 SDKMAN! 发行包。" ;;
esac
for tool in curl tar gzip sha256sum; do
  command -v "$tool" >/dev/null || fail "缺少 $tool，请先安装该命令。"
done
if [[ "$mode" == install ]]; then
  [[ ! -L "$bin" ]] || fail "保留外部链接：$bin"
  mkdir -p "$bin" "$root"
  stage=$(mktemp -d "$root/.tools.XXXXXXXX")
  trap 'rm -rf "$stage"' EXIT
fi

# 阿里云极简终端没有 sudo，SDKMAN! 解压 SDK 需要 zip 和 unzip。
archive_tool() {
  local cmd="$1" rpm="$2.$arch.rpm"
  command -v "$cmd" >/dev/null && return 0
  require_new "$bin/$cmd"
  # shellcheck source=/dev/null
  . /etc/os-release
  if [[ "$ID" != alinux ]] || ! command -v rpm2archive >/dev/null; then
    fail "请先安装 $cmd。"
  fi
  download "$rpm" "https://mirrors.aliyun.com/alinux/3/os/$arch/Packages/$rpm" "$3"
  (cd "$stage" && rpm2archive "$rpm" && tar -xzf "$rpm.tgz" "./usr/bin/$cmd")
  "$stage/usr/bin/$cmd" -v >/dev/null
  mv -nT "$stage/usr/bin/$cmd" "$bin/$cmd"
}
archive_tool zip zip-3.0-23.2.al8 "$zip_sha"
archive_tool unzip unzip-6.0-43.1.al8 "$unzip_sha"

# neovim-releases 提供兼容旧 glibc 的官方构建，常规构建在阿里云 Linux 3 上无法启动。
if ! command -v nvim >/dev/null; then
  require_new "$bin/nvim"
  editor="$root/nvim-0.13.0"
  if [[ ! -e "$editor" && ! -L "$editor" ]]; then
    download nvim.tar.gz "https://github.com/neovim/neovim-releases/releases/download/v0.13.0/nvim-linux-$nvim_arch.tar.gz" "$nvim_sha"
    tar -xzf "$stage/nvim.tar.gz" -C "$stage"
    "$stage/nvim-linux-$nvim_arch/bin/nvim" --version >/dev/null
    mv -T "$stage/nvim-linux-$nvim_arch" "$editor"
  fi
  [[ ! -L "$editor" && -x "$editor/bin/nvim" ]] || fail "请检查 $editor。"
  ln -sT "$editor/bin/nvim" "$bin/nvim"
fi
nvim --version >/dev/null || fail "Neovim 无法运行。"

install_manager() {
  local name="$1" target="$2" repo="$3" version="$4"
  require_new "$target"
  download "$name.tar.gz" "https://codeload.github.com/$repo/tar.gz/refs/tags/$version" "$5"
  mkdir "$stage/$name"
  tar -xzf "$stage/$name.tar.gz" -C "$stage/$name" --strip-components=1
  mv -T "$stage/$name" "$target"
}

if [[ ! -x "$PYENV_ROOT/bin/pyenv" ]] && ! command -v pyenv >/dev/null; then
  install_manager pyenv "$PYENV_ROOT" pyenv/pyenv v2.9.1 aaf864123fb94b64913a71cf79e9e0e3a9cdd26a349ab1cbb5b6b0c4e5716e15
fi
PATH="$PYENV_ROOT/bin:$PATH" pyenv --version >/dev/null || fail "pyenv 无法运行，请检查 $PYENV_ROOT。"
if [[ ! -s "$NVM_DIR/nvm.sh" ]]; then
  install_manager nvm "$NVM_DIR" nvm-sh/nvm v0.42.0 aa3cfce7e2e7f408da315c25b4558be540b1f7372e3894f342be853a1f7e3b4d
fi
bash -n "$NVM_DIR/nvm.sh"
if [[ ! -s "$SDKMAN_DIR/bin/sdkman-init.sh" ]]; then
  require_new "$SDKMAN_DIR"
  download sdkman.zip https://github.com/sdkman/sdkman-cli/releases/download/5.24.1/sdkman-cli-5.24.1.zip \
    4f81e288a7fa11708546253a8f551a4612b4444816360e7494831b7d370ac18c
  unzip -q "$stage/sdkman.zip" -d "$stage"
  sdk="$stage/sdkman-5.24.1"
  mkdir -p "$sdk"/{tmp,ext,etc,var,candidates}
  echo 5.24.1 >"$sdk/var/version"
  echo "$platform" >"$sdk/var/platform"
  echo "下载 SDKMAN! 工具列表"
  curl -fL --retry 2 --connect-timeout 15 --max-time 45 --progress-bar \
    https://api.sdkman.io/2/candidates/all -o "$sdk/var/candidates"
  grep -Eq '^[a-zA-Z0-9._-]+(,[a-zA-Z0-9._-]+)+$' "$sdk/var/candidates" || fail "SDKMAN! 工具列表无效。"
  # 原生二进制需要 glibc 2.34，使用同一发行包内的 Shell 命令。
  cat >"$sdk/etc/config" <<'CONFIG'
sdkman_native_enable=false
sdkman_selfupdate_feature=false
sdkman_healthcheck_enable=false
sdkman_checksum_enable=true
sdkman_auto_env=false
sdkman_auto_complete=true
sdkman_insecure_ssl=false
CONFIG
  mv -T "$sdk" "$SDKMAN_DIR"
fi
[[ -s "$SDKMAN_DIR/var/candidates" && -s "$SDKMAN_DIR/var/platform" && -s "$SDKMAN_DIR/src/sdkman-main.sh" ]] ||
  fail "SDKMAN! 安装不完整，请检查 $SDKMAN_DIR。"
bash -n "$SDKMAN_DIR/bin/sdkman-init.sh"
echo "Neovim、pyenv、nvm 和 SDKMAN! 已就绪。"
