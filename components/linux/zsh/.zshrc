# 只从运行副本加载交互选项，保留本机其他 Zsh 配置目录。
[[ -o interactive ]] || return 0
_feipi_root="${ZDOTDIR:-$HOME}/.zshrc"
_feipi_root=${_feipi_root:A:h}
source "$_feipi_root/.shared_zsh_config/read-settings.zsh" interactive
for _feipi_part in "$_feipi_root/.interactive_zsh_config"/[0-9][0-9]-*.zsh(N); do
  source "$_feipi_part"
done
unset _feipi_part _feipi_root
