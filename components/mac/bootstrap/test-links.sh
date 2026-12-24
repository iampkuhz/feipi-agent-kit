#!/usr/bin/env bash
# 在隔离 HOME 中通过工作台实际运行 Stow，不下载安装软件或加载自启。
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORKBENCH_DIR="$REPO_ROOT/../../scripts/workbench"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/dotfiles-links.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT

test_home="$TEST_ROOT/runtime home"
runtime_root="$test_home/.local/share/feipi-workbench/mac"
mkdir -p "$runtime_root/zsh" "$runtime_root/neovim/.config/nvim" "$test_home/.config" "$test_home/.qwen" "$test_home/bin"
printf '# Previous standalone .zshrc\n' >"$runtime_root/zsh/.zshrc"
cp "$runtime_root/zsh/.zshrc" "$test_home/.zshrc"
ln -s "$runtime_root/neovim/.config/nvim" "$test_home/.config/nvim"
printf 'FEIPI_TEST_ENV=local\n' >"$test_home/.env.interactive"
printf 'POSTGRES_PASSWORD=hidden\n' >"$test_home/.env"
printf 'export LOCAL_LOGIN=yes\n' >"$test_home/.zprofile"
printf 'export LOCAL_SHARED=yes\n' >"$test_home/.zshenv"
mkdir -p "$test_home/.zsh_config"
printf 'keep Qwen settings\n' >"$test_home/.qwen/settings.json"
printf 'keep personal bin\n' >"$test_home/bin/user-tool"
printf '%s\n' '--adopt' >"$test_home/.stowrc"

run_install() {
  HOME="$test_home" PYTHONDONTWRITEBYTECODE=1 python3 - "$WORKBENCH_DIR" <<'PY'
import sys
import os

sys.path.insert(0, sys.argv[1])
import main

run = main.run


def run_local_stow(args, **kwargs):
    if args[0] == 'stow':
        return run(args, **kwargs)
    if args[1].name == 'env-history.py' and os.getenv('FAIL_ENV_INSTALL'):
        raise SystemExit(9)
    if args[1].name == 'env-history.py':
        return
    raise AssertionError(f'Unexpected installation command: {args}')


main.run = run_local_stow
main.install('mac')
PY
}

run_verify() {
  HOME="$1" bash "$REPO_ROOT/bootstrap/verify-config.sh" >"$TEST_ROOT/output.log" 2>&1
}

# 模拟多用户 Mac 上不可读的系统 Git 配置。首次安装要能枚举源码、记录 HEAD 并核对链接。
(
  export GIT_CONFIG_SYSTEM="$TEST_ROOT/system gitconfig" GIT_CONFIG_NOSYSTEM=0
  : >"$GIT_CONFIG_SYSTEM"
  chmod 000 "$GIT_CONFIG_SYSTEM"
  run_install
  run_verify "$test_home"
)
run_install
run_verify "$test_home" || {
  cat "$TEST_ROOT/output.log" >&2
  exit 1
}
for target in .zshrc .zprofile .zshenv .shared_zsh_config/20-nvm-node-path.zsh .interactive_zsh_config/10-oh-my-zsh-plugins.zsh .config/nvim/init.vim .qwen/output-language.md \
  .config/karabiner/karabiner.json 'Library/Application Support/iTerm2/DynamicProfiles/dotfiles.json'; do
  [[ -L "$test_home/$target" && "$test_home/$target" -ef "$runtime_root/dotfiles/$target" ]]
done
[[ ! -L "$test_home/.env" && "$(cat "$test_home/.env")" == 'POSTGRES_PASSWORD=hidden' ]]
[[ "$(cat "$test_home/.qwen/settings.json")" == 'keep Qwen settings' ]]
[[ "$(cat "$test_home/bin/user-tool")" == 'keep personal bin' ]]
printf 'FEIPI_LOCAL_MODULE=loaded\n' >"$test_home/.zsh_config/98-local.zsh"
# shellcheck disable=SC2016
HOME="$test_home" ZDOTDIR="$test_home" zsh -ic '
  [[ "$FEIPI_TEST_ENV" == local && "$EDITOR" == nvim && "$FEIPI_LOCAL_MODULE" == loaded ]] &&
    [[ $LOCAL_SHARED == yes && -z $POSTGRES_PASSWORD ]]
'

HOME="$test_home" ZDOTDIR="$test_home" zsh -lc '
  [[ $LOCAL_SHARED == yes && $LOCAL_LOGIN == yes && -z $FEIPI_TEST_ENV && -z $FEIPI_LOCAL_MODULE ]]
'

printf '\n-- stale runtime\n' >>"$runtime_root/dotfiles/.config/nvim/lua/basic.lua"
if run_verify "$test_home"; then exit 1; fi
grep -q 'basic.lua' "$TEST_ROOT/output.log"
run_install
run_verify "$test_home"
[[ -f "$test_home/.zsh_config/98-local.zsh" ]]

# 模拟旧工具直接追加到运行副本的 PATH 行。失败必须保留原文件，成功只暴露独立命令。
storage_bin="$test_home/.local/share/feipi-storage-env/bin"
mkdir -p "$storage_bin"
printf '#!/bin/sh\necho storage-ok\n' >"$storage_bin/feipi-storage"
chmod +x "$storage_bin/feipi-storage"
# shellcheck disable=SC2016
printf '%s\n' 'export PATH="$HOME/.local/share/feipi-storage-env/bin:$PATH"' >>"$test_home/.zshrc"
if FAIL_ENV_INSTALL=1 run_install; then exit 1; fi
grep -q 'feipi-storage-env' "$test_home/.zshrc"
[[ ! -L "$test_home/.local/bin/feipi-storage" ]]
run_install
[[ "$test_home/.local/bin/feipi-storage" -ef "$storage_bin/feipi-storage" ]]
# shellcheck disable=SC2016
env -i HOME="$test_home" PATH="$storage_bin:/usr/bin:/bin" zsh -c '
  [[ $(feipi-storage) == storage-ok && $PATH != *feipi-storage-env* ]]
'
printf 'local_edit=keep\n' >>"$test_home/.zshrc"
if run_install >"$TEST_ROOT/output.log" 2>&1; then exit 1; fi
grep -q 'local_edit=keep' "$test_home/.zshrc"
cp "$REPO_ROOT/zsh/.zshrc" "$test_home/.zshrc"
rm "$test_home/.zshrc"
printf 'keep custom zshrc\n' >"$test_home/.zshrc"
if run_install >"$TEST_ROOT/output.log" 2>&1; then exit 1; fi
grep -q '配置文件已存在' "$TEST_ROOT/output.log"
[[ ! -L "$test_home/.zshrc" && "$(cat "$test_home/.zshrc")" == 'keep custom zshrc' ]]
if run_verify "$TEST_ROOT/missing"; then exit 1; fi
[[ ! -e "$TEST_ROOT/missing" ]]
echo "通过：Stow 发布与重复安装、真实 Zsh 加载、用户配置冲突及漂移检查。"

# 独立 dotfiles 的 Stow 直接指向旧仓库。升级不能执行旧模块或改写其来源。
test_home="$TEST_ROOT/old mac"
old="$test_home/Documents/old dotfiles"
mkdir -p "$old/zsh/.zsh_config" "$old/zsh/bin" "$old/neovim/.config/nvim" "$old/bootstrap"
printf '# iampkuhz dotfiles\n' >"$old/README.md"
touch "$old/bootstrap/macosinit.sh" "$old/zsh/bin/doctor-zsh-config"
printf 'return 23\n' >"$old/zsh/.zshrc"
printf 'OLD_CONFIG=loaded\n' >"$old/zsh/.zsh_config/00-core.zsh"
printf 'old nvim\n' >"$old/neovim/.config/nvim/init.vim"
HOME="$test_home" stow --dir="$old" --target="$test_home" --no-folding zsh neovim
printf 'LOCAL_CONFIG=loaded\n' >"$test_home/.zsh_config/98-local.zsh"
original="$(readlink "$test_home/.zshrc")"
if FAIL_ENV_INSTALL=1 run_install >"$TEST_ROOT/output.log" 2>&1; then exit 1; fi
grep -q '正在还原' "$TEST_ROOT/output.log"
[[ "$(readlink "$test_home/.zshrc")" == "$original" ]]
[[ "$test_home/.zsh_config/00-core.zsh" -ef "$old/zsh/.zsh_config/00-core.zsh" ]]
[[ "$test_home/.config/nvim/init.vim" -ef "$old/neovim/.config/nvim/init.vim" ]]
run_install
run_install
run_verify "$test_home"
grep -Fq "$original" "$test_home"/.local/state/feipi-workbench/mac-links-*/links.json
[[ ! -L "$test_home/.zsh_config/00-core.zsh" && ! -L "$test_home/bin/doctor-zsh-config" ]]
[[ "$(cat "$old/zsh/.zshrc")" == 'return 23' && "$(cat "$old/neovim/.config/nvim/init.vim")" == 'old nvim' ]]
# shellcheck disable=SC2016
HOME="$test_home" ZDOTDIR="$test_home" zsh -ic '[[ -z $OLD_CONFIG && $LOCAL_CONFIG == loaded ]]'

# 旧版 Stow 折叠的目录使用相对链接。失败时原样恢复，不沿目录链接写入旧仓库。
test_home="$TEST_ROOT/folded links"
mkdir -p "$test_home/.config" "$test_home/Documents/tools"
old="$test_home/Documents/tools/dotfiles"
cp -R "$TEST_ROOT/old mac/Documents/old dotfiles" "$old"
ln -s Documents/tools/dotfiles/zsh/.zshrc "$test_home/.zshrc"
ln -s Documents/tools/dotfiles/zsh/.zsh_config "$test_home/.zsh_config"
ln -s ../Documents/tools/dotfiles/neovim/.config/nvim "$test_home/.config/nvim"
printf 'export OLD_SHARED=kept\n' >"$test_home/.zshenv"
# 已使用的桌面应用有自己的配置。用硬链接检查安装和回滚均未替换原文件。
keyboard="$test_home/.config/karabiner/karabiner.json"
terminal="$test_home/Library/Application Support/iTerm2/DynamicProfiles/dotfiles.json"
mkdir -p "$(dirname "$keyboard")" "$(dirname "$terminal")"
printf '{"profiles":[{"name":"local HHKB"}]}\n' >"$keyboard"
printf '{"Profiles":[{"Name":"personal"}]}\n' >"$terminal"
ln "$keyboard" "$TEST_ROOT/original-keyboard"
ln "$terminal" "$TEST_ROOT/original-terminal"
check_desktop() {
  [[ ! -L "$keyboard" && "$keyboard" -ef "$TEST_ROOT/original-keyboard" ]]
  [[ ! -L "$terminal" && "$terminal" -ef "$TEST_ROOT/original-terminal" ]]
  grep -Fqx '{"profiles":[{"name":"local HHKB"}]}' "$keyboard"
  grep -Fqx '{"Profiles":[{"Name":"personal"}]}' "$terminal"
}
if FAIL_ENV_INSTALL=1 run_install >"$TEST_ROOT/output.log" 2>&1; then exit 1; fi
grep -q '正在还原' "$TEST_ROOT/output.log"
check_desktop
[[ "$(readlink "$test_home/.zshrc")" == Documents/tools/dotfiles/zsh/.zshrc ]]
[[ "$(readlink "$test_home/.zsh_config")" == Documents/tools/dotfiles/zsh/.zsh_config ]]
[[ "$(readlink "$test_home/.config/nvim")" == ../Documents/tools/dotfiles/neovim/.config/nvim ]]
[[ ! -L "$test_home/.zprofile" && ! -e "$test_home/.zshenv.local" ]]
grep -qx 'export OLD_SHARED=kept' "$test_home/.zshenv"
run_install
run_install
run_verify "$test_home"
check_desktop
grep -Fq 'karabiner.json' "$TEST_ROOT/output.log"
grep -Fq 'dotfiles.json' "$TEST_ROOT/output.log"
# 文件缺失仍需报告。再次安装只补入缺失的模板，另一份个人配置不受影响。
mv "$terminal" "$TEST_ROOT/saved-terminal"
if run_verify "$test_home"; then exit 1; fi
grep -Fq 'desktop/iterm2/profile.json' "$TEST_ROOT/output.log"
run_install
run_verify "$test_home"
[[ -L "$terminal" && "$keyboard" -ef "$TEST_ROOT/original-keyboard" ]]
cmp "$terminal" "$REPO_ROOT/desktop/iterm2/profile.json"
# 应用沿着受管链接写入时，重新安装也要保留改动。
printf '{"Profiles":[{"Name":"updated"}]}\n' >"$terminal"
if run_verify "$test_home"; then exit 1; fi
if FAIL_ENV_INSTALL=1 run_install >"$TEST_ROOT/output.log" 2>&1; then exit 1; fi
[[ -L "$terminal" ]]
grep -q 'updated' "$terminal"
run_install
run_verify "$test_home"
[[ ! -L "$terminal" && -f "$terminal" ]]
grep -Fqx '{"Profiles":[{"Name":"updated"}]}' "$terminal"
[[ ! -L "$test_home/.zsh_config" && ! -L "$test_home/.config/nvim" ]]
[[ -f "$old/zsh/.zsh_config/00-core.zsh" && ! -e "$old/neovim/.config/nvim/lua" ]]
mv "$old" "$TEST_ROOT/moved"
# shellcheck disable=SC2016
HOME="$test_home" ZDOTDIR="$test_home" zsh -lic '[[ $OLD_SHARED == kept && -z $OLD_CONFIG ]]'

# 本机文件改为外部链接后，旧回执不能屏蔽新的冲突。
mv "$keyboard" "$TEST_ROOT/saved-keyboard"
ln -s "$TEST_ROOT/saved-keyboard" "$keyboard"
if run_verify "$test_home"; then exit 1; fi
if run_install >"$TEST_ROOT/output.log" 2>&1; then exit 1; fi
grep -Fq 'karabiner.json ->' "$TEST_ROOT/output.log"
[[ "$(readlink "$keyboard")" == "$TEST_ROOT/saved-keyboard" ]]
echo "通过：桌面个人设置原位保留、缺失补装、改动保护和外部链接检查。"

# 外部同名目录和断链均不能只凭路径后缀被接管。
test_home="$TEST_ROOT/personal"
mkdir -p "$test_home/dotfiles/zsh"
ln -s dotfiles/zsh/.zshrc "$test_home/.zshrc"
for mode in missing existing; do
  if [[ "$mode" == existing ]]; then cp "$REPO_ROOT/zsh/.zshrc" "$test_home/dotfiles/zsh/.zshrc"; fi
  if run_install >"$TEST_ROOT/output.log" 2>&1; then exit 1; fi
  grep -Fq '.zshrc -> dotfiles/zsh/.zshrc' "$TEST_ROOT/output.log"
  [[ "$(readlink "$test_home/.zshrc")" == dotfiles/zsh/.zshrc && ! -L "$test_home/.zshenv" ]]
done
echo "通过：旧仓库链接迁移、失败回滚、个人扩展和未知链接保护。"
