# 终端使用 UTF-8 与 Neovim 作为缺省值，尊重调用方选择的语言和编辑器。
export LANG="${LANG:-en_US.UTF-8}"
export EDITOR="${EDITOR:-nvim}"
export VISUAL="${VISUAL:-$EDITOR}"

# 限制主题函数异常递归的深度。
FUNCNEST=50
