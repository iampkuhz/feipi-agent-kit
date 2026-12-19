#!/bin/bash
# 只在刚刚验签、解包后的独立目录内生成入口。
set -euo pipefail
if [[ ! -x usr/bin/zsh || ! -d usr/lib64/zsh || ! -d usr/share/zsh ]]; then
  echo "需要在解包后的 Zsh RPM 目录生成入口。" >&2
  exit 1
fi
set -C

# RPM 默认从 /usr 读取模块。只为这次启动指定模块目录，之后恢复用户启动文件。
cat >.zshenv <<'ZSH'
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
cat >zsh <<'SH'
#!/bin/bash
launcher=$(realpath "$0") || exit 1
unset _FEIPI_CALLER_ZDOTDIR
if [[ -v ZDOTDIR ]]; then export _FEIPI_CALLER_ZDOTDIR="$ZDOTDIR"; fi
export ZDOTDIR="${launcher%/*}"
exec "$ZDOTDIR/usr/bin/zsh" "$@"
SH
chmod 700 zsh
usr/bin/zsh --version
