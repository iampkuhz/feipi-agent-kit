# 兼容自定义 Cargo 目录和 Go 的多目录工作区，不在启动时运行 go env。
_feipi_add_bins "${CARGO_HOME:-$HOME/.cargo}/bin"
if [[ -n ${GOBIN:-} ]]; then
  _feipi_add_bins "$GOBIN"
else
  _feipi_go_path=${GOPATH:-$HOME/go}
  for _feipi_dir in "${(@s.:.)_feipi_go_path}"; do
    [[ -z $_feipi_dir ]] || _feipi_add_bins "$_feipi_dir/bin"
  done
  unset _feipi_go_path
fi
