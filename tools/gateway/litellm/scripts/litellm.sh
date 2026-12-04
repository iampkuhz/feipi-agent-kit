#!/bin/bash
# LiteLLM 启动/停止脚本
# 用法：./scripts/litellm.sh {up|down|restart|recreate|logs|status|check-dashboard-auth|print-client-env|check-client-env}

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_DIR="$(dirname "$SCRIPT_DIR")"
COMPOSE_FILE="$COMPOSE_DIR/compose/docker-compose.yml"
# shellcheck source=../../../lib/podman.sh
source "$COMPOSE_DIR/../../lib/podman.sh"

cd "$COMPOSE_DIR"

load_home_env() {
  local env_name
  # ~/.env 是唯一配置来源；删除文件中的变量后，不能继续使用父进程残留值。
  for env_name in "${!BAILIAN_@}" "${!OMLX_@}" "${!LITELLM_@}" POSTGRES_PASSWORD AGENT_SERVICE_DATA_DIR; do
    # 保留测试用的 Compose 命令替身，不属于服务配置。
    [[ "$env_name" == LITELLM_COMPOSE_COMMAND ]] && continue
    unset "$env_name"
  done
  if [[ -f "$HOME/.env" ]]; then
    # 用户自己的 Shell 赋值文件，支持 VAR=value、export 和 ${OTHER_VAR} 引用。
    set -a
    # shellcheck source=/dev/null
    source "$HOME/.env"
    set +a
  fi
}

load_home_env

apply_defaults() {
  LITELLM_PORT="4000"
  # 默认跟随当前用户；只提供一个可选数据根目录，子目录由服务自行推导。
  agent_service_data_root
  POSTGRES_DATA_DIR="$AGENT_SERVICE_DATA_DIR/postgres"
  # 容器的模型、密钥与代理默认值统一由 Compose 解析。
}

print_client_env() {
  cat <<'EOF'
# ~/.env
# 客户端访问 LiteLLM 的 private key，来自 Dashboard -> Virtual Keys 手工创建。
# 百炼 OpenAI 兼容客户端使用：
export LITELLM_API_KEY_OPENAI=<替换为 key-for-openai 的 secret key>

# Anthropic / Claude-code / Anthropic-compatible 客户端使用：
export LITELLM_API_KEY_ANTHROPIC=<替换为 key-for-claude-code 的 secret key>

# 本地语音和文本客户端使用，Virtual Key 只允许 local_asr、local_llm。
export LITELLM_LOCAL_API_KEY=<替换为本地模型 Virtual Key>
EOF
}

env_is_set() {
  printenv "$1" >/dev/null 2>&1
}

env_value() {
  printenv "$1" 2>/dev/null || true
}

check_client_env() {
  local mode="${1:-all}"
  local failed=0
  local keys=()
  local key

  case "$mode" in
    openai)
      keys=(LITELLM_API_KEY_OPENAI)
      ;;
    anthropic)
      keys=(LITELLM_API_KEY_ANTHROPIC)
      ;;
    all)
      keys=(LITELLM_API_KEY_OPENAI LITELLM_API_KEY_ANTHROPIC)
      ;;
    *)
      echo "用法：$0 check-client-env [openai|anthropic|all]"
      exit 1
      ;;
  esac

  for key in "${keys[@]}"; do
    if ! env_is_set "$key"; then
      echo "❌ 缺少客户端 private key 环境变量：$key"
      failed=1
    fi
  done

  if env_is_set LITELLM_MASTER_KEY; then
    for key in "${keys[@]}"; do
      if env_is_set "$key" && [[ "$(env_value "$key")" == "$(env_value LITELLM_MASTER_KEY)" ]]; then
        echo "⚠️  $key 当前与 LITELLM_MASTER_KEY 相同。建议客户端使用 Dashboard -> Virtual Keys 创建的 private key，不要直接使用 master key。"
      fi
    done
  fi

  if [[ "$failed" -ne 0 ]]; then
    echo
    echo "请把下面配置放到 ~/.env 后重试；脚本会自动重新加载："
    print_client_env
    exit 1
  fi

  echo "✅ 客户端 private key 环境变量已就绪 ($mode)"
}

prepare_dirs() {
  mkdir -p "$POSTGRES_DATA_DIR"
}

prepare_runtime() {
  apply_defaults
  prepare_dirs
}

compose() {
  # ~/.env 已加载并导出；禁用 Compose 的额外 dotenv 加载。
  if [[ -n "${LITELLM_COMPOSE_COMMAND:-}" ]]; then
    # shellcheck disable=SC2086
    $LITELLM_COMPOSE_COMMAND --env-file /dev/null -f "$COMPOSE_FILE" "$@"
  else
    podman_compose --env-file /dev/null -f "$COMPOSE_FILE" "$@"
  fi
}

podman_exec_postgres() {
  podman exec litellm-db-podman "$@"
}

container_is_running() {
  [[ "$(podman inspect -f '{{.State.Running}}' litellm-proxy-podman 2>/dev/null || true)" == "true" ]]
}

db_container_is_running() {
  [[ "$(podman inspect -f '{{.State.Running}}' litellm-db-podman 2>/dev/null || true)" == "true" ]]
}

check_dashboard_auth() {
  local token_hash="${1:-}"

  if ! container_is_running; then
    echo "❌ litellm-proxy-podman 未运行。请先执行：./scripts/litellm.sh up"
    exit 1
  fi

  if ! db_container_is_running; then
    echo "❌ litellm-db-podman 未运行。请先执行：./scripts/litellm.sh up"
    exit 1
  fi

  echo "Dashboard 鉴权诊断："
  local token_count
  token_count="$(podman_exec_postgres psql -U litellm -d litellm -tAc 'select count(*) from "LiteLLM_VerificationToken";' 2>/dev/null || true)"
  echo "  LiteLLM_VerificationToken 记录数：${token_count:-<unknown>}"

  if [[ -n "$token_hash" ]]; then
    if [[ ! "$token_hash" =~ ^[0-9a-fA-F]{64}$ ]]; then
      echo "❌ token hash 格式不正确，应为 64 位十六进制字符串"
      exit 1
    fi

    local match_count
    match_count="$(podman_exec_postgres psql -U litellm -d litellm -tAc "select count(*) from \"LiteLLM_VerificationToken\" where token='${token_hash}';" 2>/dev/null || true)"
    echo "  指定 token hash 匹配数：${match_count:-<unknown>}"
  fi

  echo
  echo "如果 Dashboard 控制台报 Invalid proxy server token / token not found in db："
  echo "1. 关闭 http://localhost:${LITELLM_PORT:-4000}/ui 页面。"
  echo "2. 在该站点 DevTools Console 执行下面片段，清掉旧登录态："
  cat <<'EOF'
localStorage.clear();
sessionStorage.clear();
["/", "/ui"].forEach((path) => {
  document.cookie.split(";").forEach((cookie) => {
    document.cookie = cookie
      .replace(/^ +/, "")
      .replace(/=.*/, `=;expires=${new Date(0).toUTCString()};path=${path}`);
  });
});
location.href = "/ui";
EOF
  echo "3. 用当前 LITELLM_MASTER_KEY 重新登录 Dashboard。"
  echo "4. 若刚改过 LITELLM_MASTER_KEY，先执行 ./scripts/litellm.sh restart 再重新登录。"
}

# 所有 Compose 操作先核对同一个本地引擎；只读和停止命令也不能落到远端。
# 放在目录创建之前，检查失败时不产生本机数据。
case "${1:-up}" in
  up|down|restart|recreate|logs|status)
    podman_require_runtime
    agent_service_data_root
    ;;
esac

case "${1:-up}" in
  print-client-env)
    print_client_env
    ;;

  check-client-env)
    check_client_env "${2:-all}"
    ;;

  check-dashboard-auth)
    check_dashboard_auth "${2:-}"
    ;;

  up)
    prepare_runtime

    echo "🚀 启动 LiteLLM..."
    echo "📁 PostgreSQL 数据目录：$POSTGRES_DATA_DIR"
    compose up -d
    echo "✅ LiteLLM 已启动"
    echo "📌 访问地址：http://localhost:${LITELLM_PORT}"
    echo "📌 就绪检查：curl http://localhost:${LITELLM_PORT}/health/readiness"
    ;;

  down)
    echo "🛑 停止 LiteLLM..."
    compose down
    echo "✅ LiteLLM 已停止"
    ;;

  restart)
    prepare_runtime
    echo "🔄 仅重新创建 LiteLLM（保留 PostgreSQL 容器）..."
    compose up -d --no-deps --force-recreate litellm
    echo "✅ LiteLLM 已重新创建"
    ;;

  recreate)
    prepare_runtime
    echo "🔄 重新创建 LiteLLM 和 PostgreSQL..."
    compose up -d --force-recreate
    echo "✅ LiteLLM 栈已重新创建"
    ;;

  logs)
    # 查看特定服务日志，默认查看 litellm 服务
    # 用法：./litellm.sh logs [litellm|postgres|all]
    case "${2:-litellm}" in
      litellm)
        compose logs -f litellm
        ;;
      postgres)
        compose logs -f postgres
        ;;
      all)
        compose logs -f
        ;;
      *)
        echo "用法：$0 logs [litellm|postgres|all]"
        exit 1
        ;;
    esac
    ;;

  status)
    compose ps
    ;;

  *)
    echo "用法：$0 {up|down|restart|recreate|logs|status|check-dashboard-auth|print-client-env|check-client-env}"
    exit 1
    ;;
esac
