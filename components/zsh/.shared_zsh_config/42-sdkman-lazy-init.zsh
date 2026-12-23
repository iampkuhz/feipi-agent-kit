# 命令行构建只依赖上面的 PATH 和 HOME 变量。调用 sdk 时才加载管理器。
if [[ -n ${SDKMAN_DIR:-} && -s "$SDKMAN_DIR/bin/sdkman-init.sh" ]] && (( ! ${+functions[sdk]} )); then
  sdk() {
    unfunction sdk
    source "$SDKMAN_DIR/bin/sdkman-init.sh" || return
    sdk "$@"
  }
fi
