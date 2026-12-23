# 只在交互终端加载编辑器、补全和主题。受管模块来自本次发布的运行副本。
[[ -o interactive ]] || return 0
_feipi_root="${ZDOTDIR:-$HOME}/.zshrc"
_feipi_root=${_feipi_root:A:h}
source "$_feipi_root/.shared_zsh_config/read-settings.zsh" interactive
for _feipi_part in "$_feipi_root/.interactive_zsh_config"/[0-9][0-9]-*.zsh(N); do
  source "$_feipi_part"
done
# 兼容原目录中自行维护的扩展，不把这些脚本交给非交互 Zsh。
for _feipi_part in "$HOME"/.zsh_config/*.zsh(N); do
  source "$_feipi_part"
done
unset _feipi_part _feipi_root
