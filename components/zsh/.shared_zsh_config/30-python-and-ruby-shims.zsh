# 虚拟环境优先于版本管理器，项目版本由 shims 在运行时决定。
export PYENV_ROOT="${PYENV_ROOT:-$HOME/.pyenv}"
export RBENV_ROOT="${RBENV_ROOT:-$HOME/.rbenv}"
for _feipi_dir in "${VIRTUAL_ENV:-}" "${CONDA_PREFIX:-}"; do
  if [[ -n $_feipi_dir && -d $_feipi_dir/bin ]]; then
    _feipi_selected+=("$_feipi_dir/bin")
  fi
done
_feipi_add_bins "$PYENV_ROOT/shims" "$PYENV_ROOT/bin" "$RBENV_ROOT/shims" "$RBENV_ROOT/bin"
