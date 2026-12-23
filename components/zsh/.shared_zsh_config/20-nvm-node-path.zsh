# 已选择的 nvm 版本优先。新 Shell 直接解析本地 default 与 LTS 别名，不运行 nvm.sh。
export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
() {
  emulate -L zsh
  local ref=default candidate
  if [[ -n ${NVM_BIN:-} && -x $NVM_BIN/node ]]; then
    _feipi_selected+=("$NVM_BIN")
    return 0
  fi
  # 跟随有限长度的别名链，拒绝循环和越过 alias 目录的路径。
  repeat 10; do
    [[ $ref != /* && $ref != *..* && -f "$NVM_DIR/alias/$ref" && -r "$NVM_DIR/alias/$ref" ]] || return 0
    ref="$(<"$NVM_DIR/alias/$ref")"
    ref=${${ref%%$'\n'*}%$'\r'}
    case $ref in
      <->.<->.<->|v<->.<->.<->) candidate=v${ref#v} ;;
      <->|<->.<->|v<->|v<->.<->|node|stable)
        # 系列别名仅从已安装的版本中按数字顺序选择。
        local prefix="v${ref#v}."
        [[ $ref == node || $ref == stable ]] && prefix=v
        local -a versions=("$NVM_DIR/versions/node"/"${prefix}"*(N/nOn))
        (( $#versions )) || return 0
        candidate=$versions[1]:t ;;
      *) continue ;;
    esac
    if [[ -x "$NVM_DIR/versions/node/$candidate/bin/node" ]]; then
      export NVM_BIN="$NVM_DIR/versions/node/$candidate/bin"
      _feipi_selected+=("$NVM_BIN")
    fi
    return 0
  done
}
