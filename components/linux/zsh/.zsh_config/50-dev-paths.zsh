# 用户安装的命令优先，旧的 ~/bin 放在系统命令之后。
if [[ -d "$HOME/.local/bin" ]]; then
  path=("$HOME/.local/bin" $path)
fi
if [[ -d "$HOME/bin" ]]; then
  path+=("$HOME/bin")
fi
