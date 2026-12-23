# oMLX 和 Qoder 首次启动时才创建原生入口，优先于通用安装器的兼容命令。
if [[ $OSTYPE == darwin* ]]; then
  _feipi_defaults+=("$HOME/.qoder/entry" "$HOME/.omlx/bin")
fi
_feipi_add_bins "$HOME/.local/bin"
if [[ -d "$HOME/bin" ]]; then
  path+=("$HOME/bin")
fi
