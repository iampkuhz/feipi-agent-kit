#!/bin/bash
# 仓库地址、提交和安装位置固定。检查和重复安装无需连接 GitHub。
set -euo pipefail
mode="${1:-check}"
root="$HOME/.local/share/feipi-workbench/linux"
# doctor 仅读取依赖状态，不刷新 Git 索引。
export GIT_OPTIONAL_LOCKS=0

dependency() {
  local repo="$1" sha="$2" dir="$root/$3" entry="$4"
  local url="https://github.com/$repo.git"
  echo "检查 $repo"
  if [[ -L "$dir" || -L "$dir/.git" ]]; then
    echo "保留外部链接：$dir" >&2
    exit 1
  fi
  if [[ ! -e "$dir" && "$mode" == install ]]; then
    git init -q "$dir"
    git -C "$dir" remote add origin "$url"
  fi
  if [[ ! -d "$dir/.git" || "$(git -C "$dir" config --get remote.origin.url)" != "$url" ]]; then
    echo "依赖缺失或来源不符：$dir" >&2
    exit 1
  fi
  # 允许插件生成本机缓存。若修改了受版本控制的文件，保留现场。
  if ! git -C "$dir" diff --quiet || ! git -C "$dir" diff --cached --quiet; then
    echo "依赖存在本机修改：$dir" >&2
    exit 1
  fi
  if [[ "$(git -C "$dir" rev-parse --verify -q HEAD || true)" != "$sha" ]]; then
    if [[ "$mode" != install ]]; then
      echo "依赖版本不符：$repo" >&2
      exit 1
    fi
    git -C "$dir" fetch --progress --depth=1 origin "$sha"
    git -C "$dir" checkout -q --detach "$sha"
  fi
  if [[ ! -r "$dir/$entry" ]]; then
    echo "缺少启动文件：$dir/$entry" >&2
    exit 1
  fi
}

# 与用户自己的 ~/.oh-my-zsh 分开，主题通过相对路径直接加载。
dependency ohmyzsh/ohmyzsh 00c141115932577ef6b619e18e9238bf3ffdb283 oh-my-zsh oh-my-zsh.sh
dependency spaceship-prompt/spaceship-prompt ef7f71da63075ac5f842babfe11d9d8a5184feb4 custom/themes/spaceship-prompt spaceship.zsh-theme
dependency zsh-users/zsh-autosuggestions 85919cd1ffa7d2d5412f6d3fe437ebdbeeec4fc5 custom/plugins/zsh-autosuggestions zsh-autosuggestions.plugin.zsh
dependency zdharma-continuum/fast-syntax-highlighting 4672ad5dd9ad68a7effc1476d65afb7c584ce2b3 custom/plugins/fast-syntax-highlighting fast-syntax-highlighting.plugin.zsh
