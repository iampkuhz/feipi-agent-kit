# 普通 Zsh 的公共入口。通过运行副本定位同批模块，避免误加载本机的同名文件。
# C 区域下提示符展开会转义中文路径，启动和显式 source 分别取实际入口。
_feipi_entry="${ZDOTDIR:-$HOME}/.zshenv"
[[ $0 != */.zshenv ]] || _feipi_entry=$0
for _feipi_part in "${_feipi_entry:A:h}/.shared_zsh_config"/[0-9][0-9]-*.zsh(N); do
  source "$_feipi_part"
done
unset _feipi_part _feipi_entry

# Ubuntu 在用户交互配置之前启动全局补全。无终端的 -ic 无法回答目录权限提示，
# 在系统读取开关前跳过该步骤。普通 -c 不设置该选项。
if [[ $OSTYPE == linux* && -o interactive && ! -t 0 ]]; then
  : "${skip_global_compinit=1}"
fi

# macOS 的系统 zprofile 会重排 PATH。只在本次登录内记住已经解析好的顺序。
if [[ -o login ]]; then
  _feipi_login_path=("${path[@]}")
fi
