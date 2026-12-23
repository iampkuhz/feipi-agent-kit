# 接受有效的外部目录。macOS 兼容两种 Homebrew 安装，其他机器沿用用户目录。
() {
  local dir
  local -a roots=("${SDKMAN_DIR:-}")
  if [[ $OSTYPE == darwin* ]]; then
    roots+=(/opt/homebrew/opt/sdkman-cli/libexec /usr/local/opt/sdkman-cli/libexec)
  fi
  for dir in "${roots[@]}" "$HOME/.sdkman"; do
    if [[ -n $dir && ( -s $dir/bin/sdkman-init.sh || -d $dir/candidates ) ]]; then
      export SDKMAN_DIR="$dir"
      return 0
    fi
  done
}
