# 只导出子进程需要的结果。保留原来的系统与调用方路径，并清理构建路径时的临时状态。
path=("${_feipi_selected[@]}" "${_feipi_defaults[@]}" "${path[@]}")
export PATH
unfunction _feipi_add_bins
unset _feipi_dir _feipi_selected _feipi_defaults
