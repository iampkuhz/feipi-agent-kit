# 本机原有的登录设置（例如 brew shellenv）先完成，再恢复工具优先级。
if [[ ${ZDOTDIR:-$HOME} == "$HOME" && -r "$HOME/.zprofile.local" && -f "$HOME/.zprofile.local" ]]; then
  source "$HOME/.zprofile.local"
fi
if (( ${+_feipi_login_path} )); then
  # path 已设为唯一数组，保留系统和登录配置额外添加的目录。
  path=("${_feipi_login_path[@]}" "${path[@]}")
  unset _feipi_login_path
fi
