# 只在管理版本时初始化。普通 node/npm/npx 用真实命令，不触发默认版本切换。
if [[ -s "$NVM_DIR/nvm.sh" ]] && (( ! ${+functions[nvm]} )); then
  nvm() {
    unfunction nvm
    source "$NVM_DIR/nvm.sh" --no-use || return
    nvm "$@"
  }
fi
