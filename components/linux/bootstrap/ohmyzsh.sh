#!/bin/bash
# 检查离线运行。安装时查看同一上游的默认分支。
set -euo pipefail
mode="${1:-check}"
root="$HOME/.local/share/feipi-workbench/linux"
# doctor 仅读取依赖状态，不刷新 Git 索引。
export GIT_OPTIONAL_LOCKS=0

dependency() {
  local repo="$1" dir="$root/$2" entry="$3" current previous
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
  current=$(git -C "$dir" rev-parse --verify -q HEAD || true)
  previous=$(git -C "$dir" rev-parse --verify -q refs/kit/installed || true)
  if [[ -n "$previous" && "$previous" != "$current" ]]; then
    echo "保留本机切换的提交：$dir" >&2
    exit 1
  fi
  if [[ "$mode" == install ]]; then
    if git -C "$dir" fetch --depth=1 --progress origin HEAD; then
      if ! git -C "$dir" cat-file -e "FETCH_HEAD:$entry"; then
        echo "上游缺少启动文件，未切换：$entry" >&2
        exit 1
      fi
      if [[ "$current" != "$(git -C "$dir" rev-parse FETCH_HEAD)" ]]; then
        git -C "$dir" checkout --no-overwrite-ignore -q --detach FETCH_HEAD
      fi
      git -C "$dir" update-ref refs/kit/installed HEAD
    elif [[ -n "$current" ]]; then
      echo "暂时无法查询 ${repo}，沿用本机版本。" >&2
    else
      exit 1
    fi
  elif [[ -z "$current" ]]; then
    echo "依赖尚未安装：$repo" >&2
    exit 1
  fi
  if [[ ! -r "$dir/$entry" ]]; then
    echo "缺少启动文件：$dir/$entry" >&2
    exit 1
  fi
}

# 与用户自己的 ~/.oh-my-zsh 分开，主题通过相对路径直接加载。
dependency ohmyzsh/ohmyzsh oh-my-zsh oh-my-zsh.sh
dependency spaceship-prompt/spaceship-prompt custom/themes/spaceship-prompt spaceship.zsh-theme
dependency zsh-users/zsh-autosuggestions custom/plugins/zsh-autosuggestions zsh-autosuggestions.plugin.zsh
dependency zdharma-continuum/fast-syntax-highlighting custom/plugins/fast-syntax-highlighting fast-syntax-highlighting.plugin.zsh
