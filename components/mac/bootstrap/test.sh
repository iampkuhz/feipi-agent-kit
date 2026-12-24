#!/usr/bin/env bash
# 开发验证入口：不运行真实 HOME 初始化，不自动补装测试依赖。
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ $# -gt 0 ]]; then
  echo "用法：bash bootstrap/test.sh" >&2
  exit 2
fi
for required in bash zsh git python3 stow shellcheck shfmt; do
  command -v "$required" >/dev/null 2>&1 || {
    echo "缺少测试工具：${required}；未自动安装。" >&2
    exit 2
  }
done
for script_file in "$REPO_ROOT"/bootstrap/*.sh; do bash -n "$script_file"; done
# 固定到仓库目录，让 ShellCheck 的 source 注释在任意调用目录下都能解析。
cd "$REPO_ROOT"
shellcheck bootstrap/*.sh
shfmt -i 2 -d bootstrap/*.sh
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/dotfiles-tests.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT
mkdir -p "$TEST_ROOT/home" "$TEST_ROOT/tmp"
if [[ "$(uname -s)" == Darwin ]]; then
  # 每轮只抽查一个已装小工具。直接读安装回执并核对命令输出，不启动 Homebrew。
  brew_path="$(command -v brew || true)"
  prefix="${brew_path%/bin/brew}"
  if [[ -z "$brew_path" || ! -f "$prefix/opt/tree/INSTALL_RECEIPT.json" ||
    ! "$prefix/bin/tree" -ef "$prefix/opt/tree/bin/tree" ]]; then
    echo "缺少 Homebrew 的 tree，请在宿主机执行 brew install tree 后重试。" >&2
    exit 1
  fi
  mkdir "$TEST_ROOT/sample"
  touch "$TEST_ROOT/sample/ok"
  "$prefix/bin/tree" -i --noreport "$TEST_ROOT/sample" | grep -x 'ok' >/dev/null
  echo "通过：Homebrew 的 tree 安装回执、命令链接和目录输出正常。"

  # 后续离线测试若误调 brew，即使调用方忽略退出码，整轮检查也必须失败。
  mkdir "$TEST_ROOT/guard"
  cat >"$TEST_ROOT/guard/brew" <<'GUARD'
#!/bin/sh
touch "${0%/*}/called"
echo "离线测试不得执行 brew。" >&2
exit 1
GUARD
  chmod +x "$TEST_ROOT/guard/brew"
  export PATH="$TEST_ROOT/guard:$PATH"
fi
# C 与实际可用的 UTF-8 都要覆盖；系统 Bash 3.2 的变量解析会受语言环境影响。
utf8_locale="$(locale -a | grep -Ei '^(en_US[.]utf-?8|C[.]utf-?8)$' | sed -n '1p')"
if [[ -z "$utf8_locale" ]]; then
  echo "缺少 UTF-8 locale，无法验证实际终端条件。" >&2
  exit 2
fi
for test_locale in C "$utf8_locale"; do
  for suite in test-links test-node test-bootstrap test-completion-cache test-neovim; do
    echo "验证：${suite}（${test_locale}）"
    # 只给测试子进程传入隔离目录；清除凭据、代理、BASH_ENV 与 Git 用户钩子配置。
    env -i HOME="$TEST_ROOT/home" TMPDIR="$TEST_ROOT/tmp" PATH="$PATH" \
      LANG="$test_locale" LC_ALL="$test_locale" TEST_LOCALE="$test_locale" \
      NVM_DIR="$TEST_ROOT/home/.nvm" CARGO_HOME="$TEST_ROOT/home/.cargo" \
      RUSTUP_HOME="$TEST_ROOT/home/.rustup" ZSH="$TEST_ROOT/home/.oh-my-zsh" \
      XDG_CONFIG_HOME="$TEST_ROOT/home/.config" XDG_CACHE_HOME="$TEST_ROOT/home/.cache" \
      GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
      bash "$REPO_ROOT/bootstrap/$suite.sh"
  done
done
if [[ -e "$TEST_ROOT/guard/called" ]]; then
  echo "离线测试调用了 brew。" >&2
  exit 1
fi
echo "离线验证通过；真实下载、终端启动与 GUI/业务功能仍需在新机验收。"
