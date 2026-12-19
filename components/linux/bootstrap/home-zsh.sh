#!/bin/bash
# 阿里云无 sudo 终端只取发行版提供的 Zsh，固定两个架构的官方 RPM 内容。
set -euo pipefail
umask 077
arch=$(uname -m)
case "$arch" in
x86_64) sha=4421314c4db108cc73a433a7efd91a8f36d11591af168503e33cbde01d86c1cc ;;
aarch64) sha=bca96859624e3ea4d8d6e5fb0f9be54d43f5f6c9181929a3b4dc36309b58b320 ;;
*)
  echo "当前架构 $arch 需要预装 Zsh。" >&2
  exit 1
  ;;
esac
for cmd in curl sha256sum rpm2archive tar realpath; do
  if ! command -v "$cmd" >/dev/null; then
    echo "缺少 $cmd，无法在 HOME 安装 Zsh。请先安装 $cmd 或使用已安装的 Zsh。" >&2
    exit 1
  fi
done
bin="$HOME/.local/bin"
root="$HOME/.local/share/feipi-workbench"
target="$root/zsh-5.5.1"
for dir in "$HOME/.local" "$bin" "$HOME/.local/share" "$root" "$target"; do
  if [[ -L "$dir" || (-e "$dir" && ! -d "$dir") ]]; then
    echo "用户目录存在冲突：$dir" >&2
    exit 1
  fi
done
if [[ -e "$bin/zsh" || -L "$bin/zsh" || (-d "$target" && ! -x "$target/zsh") ]]; then
  echo "已有 Zsh 入口或不完整的安装，保留原文件，请核对 $bin/zsh 和 $target。" >&2
  exit 1
fi
mkdir -p "$root" "$bin"
if [[ ! -e "$target" ]]; then
  stage=$(mktemp -d "$root/.zsh.XXXXXXXX")
  trap 'rm -rf "$stage"' EXIT
  (
    cd "$stage"
    echo "安装用户目录 Zsh 到 $target"
    curl -fL --retry 2 --connect-timeout 15 --max-time 150 --progress-bar -o zsh.rpm \
      "https://mirrors.aliyun.com/alinux/3/os/$arch/Packages/zsh-5.5.1-6.3.al8.2.$arch.rpm"
    echo "$sha  zsh.rpm" | sha256sum -c -
    rpm2archive zsh.rpm
    mkdir release
    tar -xzf zsh.rpm.tgz -C release ./usr/bin/zsh ./usr/lib64/zsh ./usr/share/zsh
    # RPM 默认从 /usr 读取模块。只为这次启动指定模块目录，之后恢复用户启动文件。
    cat >release/.zshenv <<'ZSH'
module_path=("$ZDOTDIR/usr/lib64/zsh/$ZSH_VERSION" $module_path)
fpath=("$ZDOTDIR/usr/share/zsh/$ZSH_VERSION/functions" $fpath)
if (( ${+_FEIPI_CALLER_ZDOTDIR} )); then
  export ZDOTDIR="$_FEIPI_CALLER_ZDOTDIR"
  unset _FEIPI_CALLER_ZDOTDIR
else
  unset ZDOTDIR
fi
if [[ -r "${ZDOTDIR-$HOME}/.zshenv" && ! "${ZDOTDIR-$HOME}/.zshenv" -ef "${(%):-%N}" ]]; then
  source "${ZDOTDIR-$HOME}/.zshenv"
fi
ZSH
    cat >release/zsh <<'SH'
#!/bin/bash
launcher=$(realpath "$0") || exit 1
unset _FEIPI_CALLER_ZDOTDIR
if [[ -v ZDOTDIR ]]; then export _FEIPI_CALLER_ZDOTDIR="$ZDOTDIR"; fi
export ZDOTDIR="${launcher%/*}"
exec "$ZDOTDIR/usr/bin/zsh" "$@"
SH
    chmod 700 release/zsh
    release/usr/bin/zsh --version
    mv -T release "$target"
  )
fi
ln -sT "$target/zsh" "$bin/zsh"
echo "当前终端可用 $bin/zsh -l 启动。"
