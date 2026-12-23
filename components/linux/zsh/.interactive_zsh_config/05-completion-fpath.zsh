# 在 Oh My Zsh 初始化补全前找到本机安装的补全函数。
typeset -U fpath
if [[ -d "$HOME/.local/share/zsh/site-functions" ]]; then
  fpath=("$HOME/.local/share/zsh/site-functions" $fpath)
fi
