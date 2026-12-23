# PATH 与 path 绑定。保留调用方前置的 Agent 和项目目录，再补默认工具，最后回退系统。
typeset -U path PATH
typeset -a _feipi_selected _feipi_defaults
_feipi_selected=()
# 旧版存储工具曾把整个私有 venv 加进全局 PATH，仅保留用户主动激活的环境。
if [[ ${VIRTUAL_ENV:-} != "$HOME/.local/share/feipi-storage-env" && -x "$HOME/.local/bin/feipi-storage" ]]; then
  path=("${(@)path:#$HOME/.local/share/feipi-storage-env/bin}")
fi
_feipi_defaults=()
for _feipi_dir in "${path[@]}"; do
  case $_feipi_dir in
    /usr/bin|/bin|/usr/sbin|/sbin|/usr/local/bin|/usr/local/sbin|/opt/homebrew/bin|/opt/homebrew/sbin|"$HOME/.pyenv/shims"|"$HOME/.rbenv/shims"|"$HOME/.local/bin"|"$HOME/.cargo/bin"|"$HOME/.omlx/bin"|"$HOME/.qoder/entry") break ;;
  esac
  _feipi_selected+=("$_feipi_dir")
done

# 只处理真实目录，缺少可选工具时保持成功退出。
_feipi_add_bins() {
  local dir
  for dir in "$@"; do
    if [[ $dir == /* && -d $dir ]]; then
      _feipi_defaults+=("$dir")
    fi
  done
}
