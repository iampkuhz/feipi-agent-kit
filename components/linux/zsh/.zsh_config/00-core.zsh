# 保留 SSH 和本机传入的语言设置，精简系统没有指定语言时使用 UTF-8。
export LANG="${LANG:-C.UTF-8}"

# path 与 PATH 是关联的数组和字符串，设为唯一值后重新加载也不会重复。
typeset -U path PATH
# 编辑器可能只安装在用户目录，探测前先补齐路径。
if [[ -d "$HOME/.local/bin" ]]; then
  path=("$HOME/.local/bin" $path)
fi
if [[ -d "$HOME/bin" ]]; then
  path+=("$HOME/bin")
fi

# 编辑器以本机设置为先，缺少 Neovim 时保留系统可用的编辑器。
if [[ -z "$EDITOR" ]]; then
  for _feipi_editor in nvim vim vi editor; do
    if (( $+commands[$_feipi_editor] )); then
      export EDITOR="$_feipi_editor"
      break
    fi
  done
  unset _feipi_editor
fi
[[ -z "$EDITOR" ]] || export VISUAL="${VISUAL:-$EDITOR}"
