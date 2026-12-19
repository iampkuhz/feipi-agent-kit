# 未安装 Neovim 时保留原有 vi 和 vim。
if (( $+commands[nvim] )); then
  alias vi=nvim vim=nvim
fi
