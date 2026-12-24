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
echo 'POSTGRES_PASSWORD=fixture' >"$HOME/.env"
echo 'KIT_PROBE=ok' >"$HOME/.env.interactive"
echo 'KIT_DEV=ok' >"$HOME/.env.shared"
export LC_ALL=C
export NVM_DIR="$HOME/managed/node/nvm" SDKMAN_DIR="$HOME/managed/sdk/home"
for option in -h --h --help; do
  ./workbench install linux "$option" | grep -- '--backup-and-replace'
done
[[ ! -e "$HOME/.local/state/feipi-workbench/linux.json" ]]
./workbench install linux
./workbench doctor linux
# 拦截复装时的下载，保留已选版本、原始备份、回执和环境文件。
receipt="$HOME/.local/state/feipi-workbench/linux.json"
before=$(sha256sum "$receipt")
mkdir -p "$NVM_DIR/alias"
echo system >"$NVM_DIR/alias/default"
echo system >"$HOME/.pyenv/version"
printf '#!/bin/bash\nexit 1\n' >"$HOME/.local/bin/curl"
chmod 700 "$HOME/.local/bin/curl"
GIT_ALLOW_PROTOCOL='file' ./workbench install linux
grep -qx system "$HOME/.pyenv/version"
grep -qx system "$NVM_DIR/alias/default"
[[ "$(sha256sum "$receipt")" == "$before" ]]
grep -qx '# 原配置' "$HOME"/.local/state/feipi-workbench/linux-backup-*/.zshrc
# 通过用户入口修改运行副本。脚本模式不能吃掉管道输入或把内容写进日志。
echo '# local-only-probe' >>"$HOME/.zshrc"
if echo y | ./workbench install linux >"$HOME/conflict.log" 2>&1; then exit 1; fi
grep -q 'git diff --no-index -- components/linux/zsh/.zshrc' "$HOME/conflict.log"
grep -q './workbench install linux --backup-and-replace' "$HOME/conflict.log"
if grep -q 'local-only-probe' "$HOME/conflict.log"; then exit 1; fi
grep -qx '# local-only-probe' "$HOME/.zshrc"
[[ "$(sha256sum "$receipt")" == "$before" ]]
GIT_ALLOW_PROTOCOL='file' ./workbench install linux --backup-and-replace
rm "$HOME/.local/bin/curl"
grep -qx '# local-only-probe' "$HOME"/.local/state/feipi-workbench/linux-backup-*/.zshrc
git diff --no-index -- "$(readlink -f "$HOME/.zshrc")" components/linux/zsh/.zshrc
./workbench doctor linux
grep -qx 'POSTGRES_PASSWORD=fixture' "$HOME/.env"
PATH="$HOME/.local/bin:$PATH" zsh -c '[[ $KIT_DEV == ok && -z $KIT_PROBE && -z $POSTGRES_PASSWORD ]] && (( $+functions[nvm] && $+functions[sdk] ))'
if [[ -L "$HOME/.local/bin/zsh" ]]; then
  # 切换配置目录不能加载原账号的 .env，切换 HOME 也不应丢失解释器。
  mkdir "$HOME/isolated"
  echo 'export KIT_CONFIG=isolated' >"$HOME/isolated/.zshenv"
  ZDOTDIR="$HOME/isolated" "$HOME/.local/bin/zsh" -ic "[[ \$KIT_CONFIG == isolated && -z \$KIT_PROBE ]]"
  env HOME="$HOME/isolated" "$HOME/.local/bin/zsh" -c "[[ \$KIT_CONFIG == isolated ]]"
  binary="$(dirname "$(readlink "$HOME/.local/bin/zsh")")/usr/bin/zsh"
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
  [[ $EDITOR == nvim && $aliases[vi] == nvim && $aliases[vim] == nvim ]] || exit 1
  [[ $(pyenv --version) == "pyenv "* && $(pyenv version-name) == system ]] || exit 1
  pyenv install --list >/dev/null || exit 1
  [[ $(nvm --version) == <->.<->.<-> && $(sdk version) == *"SDKMAN "* ]] || exit 1
  [[ ! -e "$SDKMAN_DIR/candidates/java" && ! -e "$NVM_DIR/versions/node" ]] || exit 1
  # 用临时版本目录实测两个管理器的切换逻辑，不下载语言运行时。
  mkdir -p "$PYENV_ROOT/versions/probe/bin" "$NVM_DIR/versions/node/v22.0.0/bin"
  ln -s /bin/true "$PYENV_ROOT/versions/probe/bin/python"
  ln -s /bin/true "$NVM_DIR/versions/node/v22.0.0/bin/node"
  pyenv shell probe && [[ $(pyenv version-name) == probe ]] || exit 1
  nvm use --silent v22.0.0 && [[ $(command -v node) == "$NVM_DIR/versions/node/v22.0.0/bin/node" ]] || exit 1
  bindkey "^I"
' 2>&1) || {
  echo "$result" >&2; exit 1
}
[[ "$result" == '"^I" expand-or-complete-prefix' ]] || {
  echo "$result" >&2; exit 1
}
nvim --headless -i NONE \
  '+lua if vim.v.errmsg ~= "" or not vim.o.relativenumber or vim.o.shiftwidth ~= 2 or vim.fn.maparg(" ww", "n") == "" then vim.cmd("cquit") end' \
  '+qa!'
echo KIT_LINUX_OK
