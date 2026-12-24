#!/usr/bin/env bash
# 用替身验证唯一安装顺序与失败传播。
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/dotfiles-bootstrap.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT
mkdir -p "$TEST_ROOT/repo/bootstrap" "$TEST_ROOT/bin" "$TEST_ROOT/home/.nvm/test-bin" "$TEST_ROOT/home/.cargo/bin"
cp "$REPO_ROOT/bootstrap/run.sh" "$REPO_ROOT/bootstrap/environment.sh" "$TEST_ROOT/repo/bootstrap/"
for stage in brew node rust agents ohmyzsh apps desktop-extras; do
  cat >"$TEST_ROOT/repo/bootstrap/$stage.sh" <<'STUB'
#!/bin/bash
set -eu
stage="${0##*/}"
stage="${stage%.sh}"
[[ "$1" == install ]]
printf '%s\n' "$stage" >>"$TEST_CALLS"
if [[ "$stage" == agents || "$stage" == ohmyzsh ]]; then
  [[ "$(node --version)" == TEST_NODE_READY ]]
  [[ "$(rustup --version)" == TEST_RUST_READY ]]
fi
if [[ "$stage" == "${TEST_FAIL_STAGE:-}" ]]; then exit 42; fi
STUB
done
printf '#!/bin/sh\necho Darwin\n' >"$TEST_ROOT/bin/uname"
# shellcheck disable=SC2016
printf '#!/bin/sh\necho "${TEST_UID:-501}"\n' >"$TEST_ROOT/bin/id"
printf '#!/bin/sh\necho TEST_NODE_READY\n' >"$TEST_ROOT/home/.nvm/test-bin/node"
printf '#!/bin/sh\necho TEST_RUST_READY\n' >"$TEST_ROOT/home/.cargo/bin/rustup"
chmod +x "$TEST_ROOT/bin/"* "$TEST_ROOT/home/.nvm/test-bin/node" "$TEST_ROOT/home/.cargo/bin/rustup"
cat >"$TEST_ROOT/home/.nvm/nvm.sh" <<'NVM'
nvm() { export PATH="$HOME/.nvm/test-bin:$PATH"; }
NVM

run_entry() {
  : >"$TEST_ROOT/calls"
  env -i HOME="$TEST_ROOT/home" PATH="$TEST_ROOT/bin:/usr/bin:/bin" \
    LANG="${TEST_LOCALE:-C}" LC_ALL="${TEST_LOCALE:-C}" \
    TEST_CALLS="$TEST_ROOT/calls" TEST_FAIL_STAGE="${fail_stage:-}" TEST_UID="${test_uid:-501}" \
    /bin/bash "$TEST_ROOT/repo/bootstrap/run.sh" "$@"
}
status=0
test_uid=0
run_entry || status=$?
[[ "$status" == 2 && ! -s "$TEST_ROOT/calls" ]]
test_uid=501
run_entry
printf '%s\n' brew node rust agents ohmyzsh apps desktop-extras >"$TEST_ROOT/expected"
cmp "$TEST_ROOT/expected" "$TEST_ROOT/calls"
run_entry brew
printf '%s\n' brew >"$TEST_ROOT/expected"
cmp "$TEST_ROOT/expected" "$TEST_ROOT/calls"
run_entry tools
printf '%s\n' node rust agents ohmyzsh >"$TEST_ROOT/expected"
cmp "$TEST_ROOT/expected" "$TEST_ROOT/calls"
run_entry apps
printf '%s\n' apps desktop-extras >"$TEST_ROOT/expected"
cmp "$TEST_ROOT/expected" "$TEST_ROOT/calls"
status=0
run_entry unknown || status=$?
[[ "$status" == 2 && ! -s "$TEST_ROOT/calls" ]]
for fail_stage in brew node rust agents ohmyzsh apps desktop-extras; do
  status=0
  run_entry || status=$?
  [[ "$status" == 42 && "$(tail -n 1 "$TEST_ROOT/calls")" == "$fail_stage" ]]
done
echo "通过：固定安装顺序，Agent CLI 和补全继承运行环境，失败立即停止。"

# 在临时仓库运行真实命令入口和 Stow。软件和自启均使用记录调用的替身。
if [[ "$(uname -s)" == Darwin ]]; then
  kit="$TEST_ROOT/kit"
  mac="$kit/components/mac"
  mkdir -p "$kit/scripts/"{bootstrap,harness,workbench} "$kit/tools/runtime" "$mac/"{zsh,neovim,qwen} "$kit/components/zsh"
  cp "$REPO_ROOT/../../workbench" "$kit/"
  cp "$REPO_ROOT"/../../scripts/workbench/*.py "$kit/scripts/workbench/"
  cp "$REPO_ROOT/../../scripts/harness/validate_registry.py" "$kit/scripts/harness/"
  cp "$REPO_ROOT/../../tools/runtime/service_health.py" "$kit/tools/runtime/"
  cp -R "$TEST_ROOT/repo/bootstrap" "$mac/"
  cp -R "$REPO_ROOT/desktop" "$mac/"
  touch "$mac/zsh/.zshrc" "$kit/components/zsh/.zshenv" "$kit/components/zsh/.zprofile"
  cat >"$kit/scripts/bootstrap/prerequisites.sh" <<'PRE'
echo "prerequisites $1" >>"$TEST_CALLS"
[[ "$1" == install ]]
PRE
  cat >"$mac/bootstrap/env-history.py" <<'PY'
import os
with open(os.environ['TEST_CALLS'], 'a') as log:
    print('env-history', file=log)
PY
  git -C "$kit" init -q
  git -C "$kit" add -f .
  git -C "$kit" -c user.name=Test -c user.email=test@example.invalid commit -qm fixture
  workbench_test() {
    : >"$TEST_ROOT/calls"
    HOME="$TEST_ROOT/home" NVM_DIR="$TEST_ROOT/home/.nvm" CARGO_HOME="$TEST_ROOT/home/.cargo" \
      TEST_CALLS="$TEST_ROOT/calls" "$kit/workbench" "$@"
  }
  workbench_test install mac
  [[ "$(cat "$TEST_ROOT/calls")" == env-history && -L "$TEST_ROOT/home/.zshrc" ]]
  workbench_test upgrade mac brew
  [[ "$(cat "$TEST_ROOT/calls")" == brew ]]
  workbench_test install mac --help >/dev/null
  [[ ! -s "$TEST_ROOT/calls" ]]
  if workbench_test install mac --full --unknown 2>/dev/null; then exit 1; fi
  [[ ! -s "$TEST_ROOT/calls" ]]
  workbench_test install mac --full
  printf '%s\n' 'prerequisites check' 'prerequisites install' brew node rust agents ohmyzsh apps desktop-extras env-history >"$TEST_ROOT/expected"
  cmp "$TEST_ROOT/expected" "$TEST_ROOT/calls"
  echo "通过：配置发布跳过前置和升级，单组升级不发布，完整装机保持原顺序。"
fi

# 首次打开应用会新建 ~/.omlx/bin；激活时目录尚不存在也必须预留其 PATH 优先级。
# 只有通用入口时可调用，原生入口出现后必须自动使用它，不依赖手工追加 PATH。
cli_home="$TEST_ROOT/cli-home"
mkdir -p "$cli_home/.local/bin"
printf '#!/bin/sh\necho COMPAT_CLI\n' >"$cli_home/.local/bin/omlx"
chmod +x "$cli_home/.local/bin/omlx"
# 测试脚本里的变量由子进程展开，不能在父进程提前替换 HOME。
# shellcheck disable=SC2016
env -i HOME="$cli_home" PATH="$TEST_ROOT/bin:/usr/bin:/bin" \
  ENVIRONMENT_SCRIPT="$REPO_ROOT/bootstrap/environment.sh" /bin/bash -c '
  set -eu
  source "$ENVIRONMENT_SCRIPT"
  [[ "$(omlx)" == COMPAT_CLI ]]
  mkdir -p "$HOME/.omlx/bin"
  printf "#!/bin/sh\\necho NATIVE_CLI\\n" >"$HOME/.omlx/bin/omlx"
  chmod +x "$HOME/.omlx/bin/omlx"
  [[ "$(omlx)" == NATIVE_CLI ]]
'
cli_home="$TEST_ROOT/zsh-cli-home"
mkdir -p "$cli_home/.local/bin"
printf '#!/bin/sh\necho COMPAT_CLI\n' >"$cli_home/.local/bin/omlx"
chmod +x "$cli_home/.local/bin/omlx"
# 测试脚本里的变量由子进程展开，不能在父进程提前替换 HOME。
# shellcheck disable=SC2016
env -i HOME="$cli_home" PATH="/usr/bin:/bin" ZSH_RC="$REPO_ROOT/../zsh/.zshenv" \
  zsh -fc '
  source "$ZSH_RC"
  [[ "$(omlx)" == COMPAT_CLI ]] || exit 1
  mkdir -p "$HOME/.omlx/bin"
  printf "#!/bin/sh\\necho NATIVE_CLI\\n" >"$HOME/.omlx/bin/omlx"
  chmod +x "$HOME/.omlx/bin/omlx"
  [[ "$(omlx)" == NATIVE_CLI ]] || exit 1
'
echo "通过：Bash/Zsh 无需手工改 PATH，首次创建后优先使用 oMLX 原生入口。"

# 自定义目录含空格，Bash 必须复用同一套解析结果，且不能运行用户启动脚本或导出服务密钥。
isolated="$TEST_ROOT/shared home"
mkdir -p "$isolated/custom NVM/alias" "$isolated/custom NVM/versions/node/v22.1.0/bin" "$isolated/JDK/bin"
cp "$TEST_ROOT/home/.nvm/test-bin/node" "$isolated/custom NVM/versions/node/v22.1.0/bin/node"
cp "$TEST_ROOT/home/.nvm/test-bin/node" "$isolated/JDK/bin/java"
echo v22.1.0 >"$isolated/custom NVM/alias/default"
cat >"$isolated/.env.shared" <<'SETTINGS'
NVM_DIR="$HOME/custom NVM"
JAVA_HOME="$HOME/JDK"
SETTINGS
echo 'exit 35' >"$isolated/.zshenv.local"
echo 'LITELLM_MASTER_KEY=hidden' >"$isolated/.env"
# shellcheck disable=SC2016
env -i HOME="$isolated" PATH=/usr/bin:/bin /bin/bash -euc '
  source "$1"
  [[ "$NVM_DIR" == "$HOME/custom NVM" && "$(node)" == TEST_NODE_READY &&
    "$(command -v java)" == "$HOME/JDK/bin/java" && -z "${LITELLM_MASTER_KEY:-}" ]]
' check "$REPO_ROOT/bootstrap/environment.sh"
