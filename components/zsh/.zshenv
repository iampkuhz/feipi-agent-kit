# 普通 Zsh 的公共入口。通过运行副本定位同批模块，避免误加载本机的同名文件。
if [[ -r "$HOME/.zshenv.local" && -f "$HOME/.zshenv.local" ]]; then
  source "$HOME/.zshenv.local"
fi
for _feipi_part in "${${(%):-%N}:A:h}/.shared_zsh_config"/[0-9][0-9]-*.zsh(N); do
  source "$_feipi_part"
done
unset _feipi_part

# macOS 的系统 zprofile 会重排 PATH。只在本次登录内记住已经解析好的顺序。
if [[ -o login ]]; then
  _feipi_login_path=("${path[@]}")
fi
