#!/usr/bin/env bash
# nvm 默认环境跟踪最新 LTS。保留各项目单独选择的版本及外部系统 Node。
set -euo pipefail

MODE="${1:-install}"
if [[ "$MODE" != install && "$MODE" != upgrade ]]; then
  echo "用法：bash bootstrap/node.sh [install|upgrade]" >&2
  exit 2
fi
export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
nvm_url=https://github.com/nvm-sh/nvm.git
latest_nvm_tag() {
  git ls-remote --tags --refs --sort=-version:refname "$nvm_url" |
    awk -F/ '$3 ~ /^v[0-9]+[.][0-9]+[.][0-9]+$/ && !found { print $3; found=1 } END { if (!found) exit 1 }'
}
if [[ ! -s "$NVM_DIR/nvm.sh" ]] && ! command -v node >/dev/null 2>&1; then
  # 从官方标签解析最新稳定版；直接克隆不运行会修改启动文件的安装器。
  if [[ -e "$NVM_DIR" || -L "$NVM_DIR" ]]; then
    echo "nvm 目录存在但缺少 nvm.sh，请人工检查：$NVM_DIR" >&2
    exit 1
  fi
  mkdir -p "$(dirname "$NVM_DIR")"
  tag="$(latest_nvm_tag)"
  git clone --depth=1 --branch "$tag" "$nvm_url" "$NVM_DIR"
elif [[ -d "$NVM_DIR/.git" && "$(git -C "$NVM_DIR" config --get remote.origin.url)" == "$nvm_url" ]]; then
  # 官方安装器检出独立标签。保留本地开发分支和工作区改动。
  current_tag="$(git -C "$NVM_DIR" describe --tags --exact-match 2>/dev/null || true)"
  changes="$(git -C "$NVM_DIR" status --porcelain)"
  if git -C "$NVM_DIR" symbolic-ref -q HEAD >/dev/null || [[ -z "$current_tag" || -n "$changes" ]]; then
    echo "保留本地开发中的 nvm，请在当前仓库自行更新。"
  else
    tag="$(latest_nvm_tag)"
    if [[ "$current_tag" != "$tag" ]]; then
      git -C "$NVM_DIR" fetch --depth=1 origin "refs/tags/$tag:refs/tags/$tag"
      git -C "$NVM_DIR" checkout --detach "refs/tags/$tag"
    fi
  fi
elif [[ -s "$NVM_DIR/nvm.sh" ]]; then
  echo "保留外部来源的 nvm，请通过原安装渠道更新 nvm。"
fi

# 新 LTS 由本脚本和 agents 阶段分别准备受管工具。OpenClaw 仅复用旧环境的业务版本。
carry_openclaw() {
  local previous="$NVM_DIR/versions/node/$1/lib/node_modules/openclaw" prefix version
  [[ -f "$previous/package.json" && ! -L "$previous" ]] || return 0
  prefix="$(npm prefix -g)"
  if [[ -e "$prefix/bin/openclaw" || -L "$prefix/bin/openclaw" || -e "$prefix/lib/node_modules/openclaw" ]]; then
    echo "保留新 Node 环境已有的 OpenClaw。"
    return
  fi
  version="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["version"])' "$previous/package.json")"
  if [[ ! "$version" =~ ^[0-9]+[.][0-9]+[.][0-9]+([-+][a-zA-Z0-9.+-]+)?$ ]]; then
    echo "无法确定原有 OpenClaw 版本，保留原 Node 默认环境。" >&2
    exit 1
  fi
  npm install -g "openclaw@$version"
}
if [[ -s "$NVM_DIR/nvm.sh" ]]; then
  # 只加载函数，不自动选版本；nvm 外部代码不使用本脚本的 nounset 检查。
  set +u
  # shellcheck source=/dev/null
  source "$NVM_DIR/nvm.sh" --no-use
  current="$(nvm version default || true)"
  if [[ -z "$current" || ("$current" == N/A && (-d "$NVM_DIR/versions/node" || -e "$NVM_DIR/alias/default" || -L "$NVM_DIR/alias/default")) ]]; then
    echo "nvm default 不可用，请先用 nvm alias default <已安装版本> 修复。" >&2
    exit 1
  fi
  if [[ "$current" != system ]]; then
    # 由 nvm 解析渠道和系列。仅把本次命中的完整版本写进 default，供新终端快速定位。
    series=$(cat "$(dirname "${BASH_SOURCE[0]}")/../config/node-version")
    case "$series" in
    'lts/*') target=$(nvm version-remote --lts) ;;
    node) target=$(nvm version-remote node) ;;
    *)
      series=${series%.x}
      if [[ ! "$series" =~ ^[0-9]+([.][0-9]+){0,2}$ ]]; then
        echo "不支持的 Node 版本范围：$series" >&2
        exit 1
      fi
      target=$(nvm version-remote "$series")
      [[ "$target." == "v$series."* ]] || {
        echo "Node 版本超出范围：$target" >&2; exit 1
      }
      ;;
    esac
    if [[ ! "$target" =~ ^v[0-9]+[.][0-9]+[.][0-9]+$ ]]; then
      echo "无法解析 Node 版本：$series" >&2
      exit 1
    fi
    if [[ "$current" != "$target" ]]; then
      nvm install "$target"
      if [[ "$current" != N/A ]]; then carry_openclaw "$current"; fi
      nvm alias default "$target"
    fi
  fi
  nvm use --silent default
  set -u
else
  current=system
fi
if [[ "$current" == system ]]; then
  echo "保留系统 Node，请通过原安装渠道检查与更新 Node。"
fi
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "Node/npm 不完整；请修复现有 Node 安装后重试。" >&2
  exit 1
fi

# npm 包按当前 Node 的全局目录检查，不能用其他版本 PATH 中的同名命令代替。
NPM_ROOT="$(npm root -g)"
NPM_PREFIX="$(npm prefix -g)"
for package_name in prettier @fsouza/prettierd yarn; do
  package_command="${package_name##*/}"
  # 旧机可能通过 Homebrew 安装同名工具；不让 npm 覆盖其全局 bin 链接。
  # 只检查所选 Node 的安装前缀，不把 PATH 中其他 Node 版本的工具当作已安装。
  if [[ ! -f "$NPM_ROOT/$package_name/package.json" &&
    (-e "$NPM_PREFIX/bin/$package_command" || -L "$NPM_PREFIX/bin/$package_command") ]]; then
    echo "保留非 npm 管理的工具：$NPM_PREFIX/bin/${package_command}（请通过所属安装方式升级）"
    continue
  fi
  npm install -g "$package_name"
done
echo "Node 与 npm 工具准备完成；新装 nvm 后请新开终端。"
