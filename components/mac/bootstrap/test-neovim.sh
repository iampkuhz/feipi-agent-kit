#!/usr/bin/env bash
# 模拟 Lazy 的更新结果，在真实 Neovim 进程核对运行锁和本地 Git 提交。
set -euo pipefail
if ! command -v nvim >/dev/null 2>&1; then
  echo '跳过 Neovim 离线用例，未安装 nvim。'
  exit 0
fi
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
temp="$(mktemp -d "${TMPDIR:-/tmp}/kit-neovim.XXXXXX")"
trap 'rm -rf "$temp"' EXIT
export HOME="$temp" XDG_DATA_HOME="$temp/data" XDG_STATE_HOME="$temp/state" XDG_CACHE_HOME="$temp/cache"
export XDG_CONFIG_HOME="$temp/config" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_ALLOW_PROTOCOL=file
export FEIPI_NVIM_BOOTSTRAP="$root/bootstrap/neovim.lua" TEST_LAZY_CONFIG="$root/neovim/.config/nvim/lua/config/lazy.lua"
mkdir -p "$temp/data/nvim/lazy/lazy.nvim" "$temp/config/nvim" "$temp/state/nvim"
echo baseline >"$temp/config/nvim/lazy-lock.json"
git init -q "$temp/plugin"
git -C "$temp/plugin" -c user.name=Test -c user.email=test@example.invalid commit -qm initial --allow-empty
export TEST_COMMIT
TEST_COMMIT="$(git -C "$temp/plugin" rev-parse HEAD)"
cat >"$temp/mock.lua" <<'LUA'
local plugin = { url = "fixture", dir = vim.env.HOME .. "/plugin", _ = {} }
local config = { plugins = { example = plugin } }
package.loaded["lazy.core.config"] = config
package.loaded["lazy.manage.git"] = {
  get_origin = function() return vim.env.TEST_ORIGIN or plugin.url end,
  get_target = function() return { commit = vim.env.TEST_COMMIT } end,
}
package.loaded.lazy = {
  setup = function(opts) config.options = opts end,
  update = function(opts)
    assert(opts.wait and not opts.lockfile and not config.options.local_spec)
    vim.fn.writefile({vim.json.encode({example = {commit = vim.env.TEST_COMMIT}})}, config.options.lockfile)
  end,
  load = function() error("reached-load") end,
}
dofile(vim.env.TEST_LAZY_CONFIG)
dofile(vim.env.FEIPI_NVIM_BOOTSTRAP)
LUA
run_fixture() {
  FEIPI_NVIM_PHASE="$1" nvim --headless -i NONE -u NONE --cmd 'lua dofile(vim.env.HOME .. "/mock.lua")' >"$temp/result" 2>&1
}
run_fixture update || {
  cat "$temp/result"; exit 1
}
grep -q "$TEST_COMMIT" "$temp/state/nvim/lazy-lock.json"
grep -qx baseline "$temp/config/nvim/lazy-lock.json"
if TEST_ORIGIN=external run_fixture update; then exit 1; fi
grep -q '来源不符' "$temp/result"
if run_fixture prepare; then exit 1; fi
grep -q 'reached-load' "$temp/result"
echo '{"example":{"commit":"stale"}}' >"$temp/state/nvim/lazy-lock.json"
if run_fixture prepare; then exit 1; fi
grep -q '插件版本不符' "$temp/result"
echo '通过：Lazy 更新只写运行锁，来源冲突与版本漂移均停止。'
