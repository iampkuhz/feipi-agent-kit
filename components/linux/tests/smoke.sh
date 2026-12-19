#!/bin/bash
# 仅在验证镜像的空账号内执行。
set -euo pipefail
trap 'echo "容器验证在 smoke.sh 第 $LINENO 行失败" >&2' ERR
[[ -f /run/.containerenv && "$HOME" == /home/admin && "$EUID" != 0 ]]
[[ ! -e "$HOME/.zshrc" && ! -e "$HOME/.env" && ! -L "$HOME/.zshrc" && ! -L "$HOME/.env" ]]
git init -q
git add -f .
git -c user.name=Kit -c user.email=kit@example.org commit -qm 'Linux 验证副本'
echo '# 原配置' >"$HOME/.zshrc"
echo 'KIT_PROBE=ok' >"$HOME/.env"
export LC_ALL=C
./workbench install linux
./workbench doctor linux
# 复装时禁止 Git 联网，核对原始备份、回执和环境文件。
receipt="$HOME/.local/state/feipi-workbench/linux.json"
before=$(sha256sum "$receipt")
GIT_ALLOW_PROTOCOL='file' ./workbench install linux
[[ "$(sha256sum "$receipt")" == "$before" ]]
grep -qx '# 原配置' "$HOME"/.local/state/feipi-workbench/linux-backup-*/.zshrc
grep -qx 'KIT_PROBE=ok' "$HOME/.env"
if [[ -L "$HOME/.local/bin/zsh" ]]; then
  # 切换配置目录不能加载原账号的 .env，切换 HOME 也不应丢失解释器。
  mkdir "$HOME/isolated"
  echo 'export KIT_CONFIG=isolated' >"$HOME/isolated/.zshenv"
  ZDOTDIR="$HOME/isolated" "$HOME/.local/bin/zsh" -ic "[[ \$KIT_CONFIG == isolated && -z \$KIT_PROBE ]]"
  env HOME="$HOME/isolated" "$HOME/.local/bin/zsh" -c "[[ \$KIT_CONFIG == isolated ]]"
  binary="$HOME/.local/share/feipi-workbench/zsh-5.5.1/usr/bin/zsh"
  mv "$binary" "$binary.saved"
  if ./workbench doctor linux; then
    echo "未识别损坏的 Zsh 安装" >&2
    exit 1
  fi
  mv "$binary.saved" "$binary"
fi
export PATH="$HOME/.local/bin:$PATH" TERM=xterm-256color LC_ALL=C.UTF-8
# 使用实际安装的主题和插件。任何多余的启动错误都会使输出比对失败。
result=$(zsh -lic '
  [[ $KIT_PROBE == ok && $aliases[gst] == "git status" ]] || exit 1
  (( $+functions[spaceship::prompt] && $+functions[_zsh_autosuggest_start] && $+functions[-fast-highlight-process] )) || exit 1
  bindkey "^I"
' 2>&1) || {
  echo "$result" >&2; exit 1
}
[[ "$result" == '"^I" expand-or-complete-prefix' ]] || {
  echo "$result" >&2; exit 1
}
echo KIT_LINUX_OK
