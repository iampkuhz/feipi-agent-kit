# 在决定工具位置之前应用本机选项，服务原有变量只按用途读取。
source "${${(%):-%N}:A:h}/read-settings.zsh" shared

# 保留安装前已有的个人 Zsh 逻辑，放在解析版本和构建 PATH 之前。
if [[ ${ZDOTDIR:-$HOME} == "$HOME" && -r "$HOME/.zshenv.local" && -f "$HOME/.zshenv.local" ]]; then
  source "$HOME/.zshenv.local"
fi
