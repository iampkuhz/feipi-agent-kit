# 只在交互式终端加载。~/.env 是本机可信的 Shell 代码，沿用调用前的导出选项。
[[ -o interactive ]] || return 0
if [[ -f "$HOME/.env" && -r "$HOME/.env" ]]; then
  if [[ -o allexport ]]; then
    source "$HOME/.env"
  else
    setopt allexport
    source "$HOME/.env"
    unsetopt allexport
  fi
fi

# :A 解析入口软链接，只读取同一运行副本的编号模块，不混入已有 ~/.zsh_config。
for _feipi_module in "${${(%):-%N}:A:h}/.zsh_config"/[0-9][0-9]-*.zsh(N); do
  source "$_feipi_module"
done
unset _feipi_module
