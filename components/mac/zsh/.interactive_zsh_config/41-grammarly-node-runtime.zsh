# Grammarly LSP 在 Node v24 下偶发 wasm 路径解析报错。
# 启动加速：这里不调用 `nvm which`，直接按目录优先探测 v20，再探测 v22。
if [[ -z "${GRAMMARLY_NODE_PATH:-}" ]]; then
  _grammarly_node_path=""

  for _node_candidate in "$NVM_DIR"/versions/node/v20*/bin/node(N) "$NVM_DIR"/versions/node/v22*/bin/node(N); do
    if [[ -x "$_node_candidate" ]]; then
      _grammarly_node_path="$_node_candidate"
      break
    fi
  done

  if [[ -n "$_grammarly_node_path" ]]; then
    export GRAMMARLY_NODE_PATH="$_grammarly_node_path"
  fi

  unset _grammarly_node_path _node_candidate
fi
