# 只加载工作台维护的框架、主题和插件。更新由安装命令负责。
export ZSH="$HOME/.local/share/feipi-workbench/linux/oh-my-zsh"
ZSH_CUSTOM="$ZSH:h/custom"
ZSH_CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/feipi-workbench/oh-my-zsh"
ZSH_COMPDUMP="$ZSH_CACHE_DIR/.zcompdump-$ZSH_VERSION"
mkdir -p "$ZSH_CACHE_DIR/completions"
zstyle ':omz:update' mode disabled

# 保留 Mac 的日期、粘贴和纠错习惯，主题路径相对 custom/themes。
HIST_STAMPS="yyyy-mm-dd"
DISABLE_MAGIC_FUNCTIONS=true
ENABLE_CORRECTION=false
ZSH_THEME="spaceship-prompt/spaceship"
plugins=(git zsh-autosuggestions fast-syntax-highlighting)
if [[ -r "$ZSH/oh-my-zsh.sh" ]]; then
  source "$ZSH/oh-my-zsh.sh"
else
  # 框架缺失时保留基本补全，避免影响远程终端使用。
  autoload -Uz compinit
  compinit -i -d "$ZSH_COMPDUMP"
fi
