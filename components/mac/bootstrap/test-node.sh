#!/usr/bin/env bash
# 离线验证 NVM 懒加载，不加载真实 .zshrc，不执行下载安装。
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/dotfiles-node.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT
mkdir -p "$TEST_ROOT/.nvm/bin" "$TEST_ROOT/system"

# 替身只定义 nvm 函数和 Node 的 PATH，以检测占位函数是否误删真正的 nvm。
cat >"$TEST_ROOT/.nvm/nvm.sh" <<'EOF'
export PATH="$NVM_DIR/bin:$PATH"
nvm() { print -r -- "nvm $*"; }
EOF
for node_command in node npm npx; do
  # 测试可执行文件输出自己的名称，不访问网络或安装目录。
  cat >"$TEST_ROOT/.nvm/bin/$node_command" <<'EOF'
#!/bin/sh
printf '%s\n' "${0##*/} $*"
EOF
  chmod +x "$TEST_ROOT/.nvm/bin/$node_command"
  cp "$TEST_ROOT/.nvm/bin/$node_command" "$TEST_ROOT/system/$node_command"
done

mkdir -p "$TEST_ROOT/.nvm/alias" "$TEST_ROOT/.nvm/versions/node/v20.1.0"
ln -s "$TEST_ROOT/.nvm/bin" "$TEST_ROOT/.nvm/versions/node/v20.1.0/bin"
printf 'v20.1.0\n' >"$TEST_ROOT/.nvm/alias/default"
for first_command in nvm node npm npx; do
  HOME="$TEST_ROOT" PATH="/usr/bin:/bin" NVM_DIR="$TEST_ROOT/.nvm" \
    zsh -f -c '
      source "$1/../zsh/.zshenv"
      [[ "$("$2" --version)" == "$2 --version" ]] || exit 1
      # 首次命令在子 shell 中验证后，再在当前 shell 真正触发懒加载。
      "$2" --version >/dev/null || exit 1
      (( $+functions[nvm] )) || exit 1
      [[ "$(nvm current)" == "nvm current" ]] || exit 1
      [[ "$(node --version)" == "node --version" ]] || exit 1
    ' -- "$REPO_ROOT" "$first_command"
  echo "通过：首次调用 ${first_command} 后仍可使用 nvm 与 node。"
done

# 新机原生 nvm 会把 default 写成 24.22.3；新终端应直接找到全局 CLI，
# 不需要先执行 node 来触发懒加载。也保留带 v 的旧配置和多级 LTS 别名。
mkdir -p "$TEST_ROOT/.nvm/alias/lts" "$TEST_ROOT/.nvm/versions/node/v24.22.3/bin"
cp "$TEST_ROOT/system/node" "$TEST_ROOT/.nvm/versions/node/v24.22.3/bin/openclaw"
cp "$TEST_ROOT/system/node" "$TEST_ROOT/.nvm/versions/node/v24.22.3/bin/node"
printf 'lts/krypton\n' >"$TEST_ROOT/.nvm/alias/lts/*"
printf '24.22.3\n' >"$TEST_ROOT/.nvm/alias/lts/krypton"
for default_alias in 24.22.3 v24.22.3 'lts/*'; do
  printf '%s\n' "$default_alias" >"$TEST_ROOT/.nvm/alias/default"
  HOME="$TEST_ROOT" PATH="/usr/bin:/bin" NVM_DIR="$TEST_ROOT/.nvm" zsh -f -c '
    source "$1/../zsh/.zshenv"
    [[ "$(command -v openclaw)" == "$NVM_DIR/versions/node/v24.22.3/bin/openclaw" ]] || exit 1
    [[ "$(openclaw --version)" == "openclaw --version" ]] || exit 1
    [[ "$NVM_BIN" == "$NVM_DIR/versions/node/v24.22.3/bin" ]] || exit 1
  ' -- "$REPO_ROOT"
done
echo "通过：新终端直接使用带 v、不带 v 和多级别名的 nvm 默认全局 CLI。"

# 没有 nvm 时，node/npm/npx 仍应落到系统版本；nvm 自身要明确报缺失。
HOME="$TEST_ROOT" NVM_DIR="$TEST_ROOT/missing-nvm" PATH="$TEST_ROOT/system:$PATH" \
  zsh -f -c '
    source "$1/../zsh/.zshenv"
    path=("$HOME/system" $path)
    [[ "$(node --version)" == "node --version" ]] || exit 1
    [[ "$(npm --version)" == "npm --version" ]] || exit 1
    [[ "$(npx --version)" == "npx --version" ]] || exit 1
  ' -- "$REPO_ROOT"
echo "通过：无 nvm 时复用系统 Node/npm/npx。"

# nvm 缺失应返回明确的 127，而不是加载后把函数误删导致命令失踪。
HOME="$TEST_ROOT" NVM_DIR="$TEST_ROOT/missing-nvm" \
  zsh -f -c '
    source "$1/../zsh/.zshenv"
    nvm --version >/dev/null 2>&1
    [[ $? -eq 127 ]]
  ' -- "$REPO_ROOT"
echo "通过：无 nvm 时明确返回未安装。"

# 模拟旧机 Homebrew 在所选 Node 前缀中提供的同名命令，npm 不应抢占链接。
mkdir -p "$TEST_ROOT/npm-prefix/bin" "$TEST_ROOT/npm-prefix/lib/node_modules" "$TEST_ROOT/npm-driver"
cp "$TEST_ROOT/system/node" "$TEST_ROOT/npm-driver/node"
for tool_command in prettier prettierd yarn; do
  cp "$TEST_ROOT/system/node" "$TEST_ROOT/npm-prefix/bin/$tool_command"
done
cat >"$TEST_ROOT/npm-driver/npm" <<'EOF'
#!/bin/sh
case "$1" in
  root) printf '%s\n' "$TEST_NPM_PREFIX/lib/node_modules" ;;
  prefix) printf '%s\n' "$TEST_NPM_PREFIX" ;;
  install) test "$3" = openclaw@2026.8.1 || test -f "$TEST_NPM_PREFIX/lib/node_modules/$3/package.json" || exit 99
    echo "$*" >>"$TEST_NPM_PREFIX/updates" ;;
  *) echo "不应接管已有工具：$*" >&2; exit 99 ;;
esac
EOF
chmod +x "$TEST_ROOT/npm-driver/npm"
for node_mode in install upgrade; do
  HOME="$TEST_ROOT" NVM_DIR="$TEST_ROOT/missing-nvm" \
    TEST_NPM_PREFIX="$TEST_ROOT/npm-prefix" PATH="$TEST_ROOT/npm-driver:$PATH" \
    bash "$REPO_ROOT/bootstrap/node.sh" "$node_mode"
done
echo "通过：安装与升级均不接管所选 Node 前缀中的非 npm 工具。"

# 模拟 LTS 跨代，验证首次安装、默认版本迁移与重复执行。
mkdir -p "$TEST_ROOT/fresh-nvm" "$TEST_ROOT/runtime/bin"
cp "$TEST_ROOT/system/node" "$TEST_ROOT/runtime/bin/node"
cp "$TEST_ROOT/npm-driver/npm" "$TEST_ROOT/runtime/bin/npm"
for tool_package in prettier @fsouza/prettierd yarn; do
  mkdir -p "$TEST_ROOT/npm-prefix/lib/node_modules/$tool_package"
  touch "$TEST_ROOT/npm-prefix/lib/node_modules/$tool_package/package.json"
done
cat >"$TEST_ROOT/fresh-nvm/nvm.sh" <<'EOF'
nvm() {
  printf '%s\n' "$*" >> "$TEST_NVM_CALLS"
  case "$*" in
    'version default')
      if [[ -f "$TEST_NVM_STATE" ]]; then cat "$TEST_NVM_STATE"; else echo N/A; fi ;;
    'version-remote --lts') echo v28.1.2 ;;
    'version-remote 28' | 'version-remote 28.1' | 'version-remote node' | 'version-remote 2') echo v28.1.2 ;;
    'install v28.1.2')
      echo v28.1.2 > "$TEST_NVM_STATE"
      export PATH="$TEST_RUNTIME_BIN:$PATH" ;;
    current) cat "$TEST_NVM_STATE" ;;
    'alias default v28.1.2') : ;;
    'use --silent default')
      [[ -f "$TEST_NVM_STATE" ]] || return 3
      export PATH="$TEST_RUNTIME_BIN:$PATH" ;;
    *) echo "不应调用 nvm $*" >&2; return 99 ;;
  esac
}
EOF
HOME="$TEST_ROOT" NVM_DIR="$TEST_ROOT/fresh-nvm" \
  TEST_NVM_CALLS="$TEST_ROOT/nvm-calls" TEST_NVM_STATE="$TEST_ROOT/nvm-state" \
  TEST_RUNTIME_BIN="$TEST_ROOT/runtime/bin" TEST_NPM_PREFIX="$TEST_ROOT/npm-prefix" \
  bash -c '
    set -euo pipefail
    source "$1/bootstrap/environment.sh"
    [[ "$-" == *u* ]]
    bash "$1/bootstrap/node.sh" install
  ' -- "$REPO_ROOT"
[[ "$(wc -l <"$TEST_ROOT/npm-prefix/updates")" -eq 3 ]]
grep -qx 'install v28.1.2' "$TEST_ROOT/nvm-calls"
grep -qx 'alias default v28.1.2' "$TEST_ROOT/nvm-calls"
echo "通过：nvm 下载后中断仍可激活环境并继续安装最新 Node LTS，保留 nounset。"

# 已有 default 损坏时仍须停止，不能把用户选择当成全新安装悄悄替换。
mv "$TEST_ROOT/nvm-state" "$TEST_ROOT/nvm-state.saved"
mkdir -p "$TEST_ROOT/fresh-nvm/alias"
echo v0.missing >"$TEST_ROOT/fresh-nvm/alias/default"
status=0
HOME="$TEST_ROOT" NVM_DIR="$TEST_ROOT/fresh-nvm" \
  TEST_NVM_CALLS="$TEST_ROOT/nvm-calls" TEST_NVM_STATE="$TEST_ROOT/nvm-state" \
  TEST_RUNTIME_BIN="$TEST_ROOT/runtime/bin" \
  bash -c 'set -euo pipefail; source "$1/bootstrap/environment.sh"' -- "$REPO_ROOT" || status=$?
[[ "$status" == 3 && "$(cat "$TEST_ROOT/fresh-nvm/alias/default")" == v0.missing ]]
rm "$TEST_ROOT/fresh-nvm/alias/default"
mv "$TEST_ROOT/nvm-state.saved" "$TEST_ROOT/nvm-state"
echo "通过：已有无效 default 仍然失败并保留原配置。"

: >"$TEST_ROOT/nvm-calls"
# 官方 URL 只允许重定向至本次临时仓库；候选版本不能抢占稳定标签。
export GIT_ALLOW_PROTOCOL=file GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL="$TEST_ROOT/gitconfig"
origin="$TEST_ROOT/nvm-origin"
git init -q "$origin"
cp "$TEST_ROOT/fresh-nvm/nvm.sh" "$origin/"
echo versions/ >"$origin/.gitignore"
git -C "$origin" add nvm.sh .gitignore
git -C "$origin" -c user.name=Test -c user.email=test@example.invalid commit -qm initial
git -C "$origin" tag v0.1.0
git config --file "$GIT_CONFIG_GLOBAL" "url.file://$origin.insteadOf" https://github.com/nvm-sh/nvm.git
git -c advice.detachedHead=false clone -q --depth=1 --branch v0.1.0 https://github.com/nvm-sh/nvm.git "$TEST_ROOT/official"
printf '\n# updated\n' >>"$origin/nvm.sh"
git -C "$origin" -c user.name=Test -c user.email=test@example.invalid commit -qam stable
git -C "$origin" tag v0.2.0
git -C "$origin" tag v0.3.0-rc.1

old_modules="$TEST_ROOT/official/versions/node/v26.13.1/lib/node_modules"
mkdir -p "$old_modules/openclaw" "$old_modules/other-cli"
echo '{"name":"openclaw","version":"2026.8.1"}' >"$old_modules/openclaw/package.json"
echo v26.13.1 >"$TEST_ROOT/nvm-state"
HOME="$TEST_ROOT" NVM_DIR="$TEST_ROOT/official" \
  TEST_NVM_CALLS="$TEST_ROOT/nvm-calls" TEST_NVM_STATE="$TEST_ROOT/nvm-state" \
  TEST_RUNTIME_BIN="$TEST_ROOT/runtime/bin" TEST_NPM_PREFIX="$TEST_ROOT/npm-prefix" \
  bash "$REPO_ROOT/bootstrap/node.sh" install
[[ "$(git -C "$TEST_ROOT/official" describe --tags --exact-match)" == v0.2.0 ]]
[[ "$(cat "$TEST_ROOT/nvm-state")" == v28.1.2 ]]
grep -qx 'install -g openclaw@2026.8.1' "$TEST_ROOT/npm-prefix/updates"
[[ -d "$old_modules/other-cli" ]]
grep -qx 'install v28.1.2' "$TEST_ROOT/nvm-calls"
grep -qx 'alias default v28.1.2' "$TEST_ROOT/nvm-calls"
: >"$TEST_ROOT/nvm-calls"
HOME="$TEST_ROOT" NVM_DIR="$TEST_ROOT/official" \
  TEST_NVM_CALLS="$TEST_ROOT/nvm-calls" TEST_NVM_STATE="$TEST_ROOT/nvm-state" \
  TEST_RUNTIME_BIN="$TEST_ROOT/runtime/bin" TEST_NPM_PREFIX="$TEST_ROOT/npm-prefix" \
  bash "$REPO_ROOT/bootstrap/node.sh" upgrade
grep -qx 'version-remote --lts' "$TEST_ROOT/nvm-calls"
if grep -Eq '^(install|alias)' "$TEST_ROOT/nvm-calls"; then
  echo "不应重复安装相同版本。" >&2
  exit 1
fi
[[ "$(grep -cx 'install -g yarn' "$TEST_ROOT/npm-prefix/updates")" -eq 3 ]]
echo "通过：已有 nvm default 更新至最新 LTS，保留 OpenClaw 版本并重复检查工具。"

mkdir -p "$TEST_ROOT/kit/bootstrap" "$TEST_ROOT/kit/config"
cp "$REPO_ROOT/bootstrap/node.sh" "$TEST_ROOT/kit/bootstrap/"
check_series() {
  echo "$1" >"$TEST_ROOT/kit/config/node-version"
  : >"$TEST_ROOT/nvm-calls"
  HOME="$TEST_ROOT" NVM_DIR="$TEST_ROOT/fresh-nvm" \
    TEST_NVM_CALLS="$TEST_ROOT/nvm-calls" TEST_NVM_STATE="$TEST_ROOT/nvm-state" \
    TEST_RUNTIME_BIN="$TEST_ROOT/runtime/bin" TEST_NPM_PREFIX="$TEST_ROOT/npm-prefix" \
    bash "$TEST_ROOT/kit/bootstrap/node.sh" install
}
for series in node 28 28.x 28.1.x; do
  check_series "$series"
  grep -Fxq "version-remote ${series%.x}" "$TEST_ROOT/nvm-calls"
done
if check_series 2.x; then exit 1; fi
if grep -Eq '^(install|alias)' "$TEST_ROOT/nvm-calls"; then exit 1; fi
echo "通过：Node 可选最新、主版本和次版本，2.x 不匹配 28.x。"
