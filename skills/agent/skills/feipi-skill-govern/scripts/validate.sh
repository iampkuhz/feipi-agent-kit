#!/usr/bin/env bash
set -euo pipefail

# feipi-skill-govern 的本地校验封装（标准入口）。
# 目标：使用当前 skill 本地脚本校验目标 skill 目录，不依赖仓库级共享实现。

usage() {
  cat <<'USAGE'
用法:
  bash scripts/validate.sh <skill-dir> [--require-maintenance]

新增或本次治理的 Skill 使用 --require-maintenance，要求非空的源码维护入口。旧 Skill 暂可缺维护目录。术语表按需维护，已有文件须非空。

示例:
  bash scripts/validate.sh skills/agent/skills/feipi-skill-govern
  bash scripts/validate.sh ../skills/agent/skills/feipi-skill-govern
USAGE
}

if [[ $# -gt 2 || ( $# -eq 2 && "$2" != "--require-maintenance" ) ]]; then
  usage
  exit 1
fi

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$SCRIPT_DIR/skill_identity.sh"
REPO_ROOT="$(skill_repo_root "$SKILL_DIR")"
VALIDATE_INTERNAL="$SCRIPT_DIR/quick_validate_internal.sh"

if [[ ! -x "$VALIDATE_INTERNAL" ]]; then
  echo "缺少内部校验脚本：$VALIDATE_INTERNAL" >&2
  exit 1
fi

SKILL_INPUT="${1:-.}"
DIR="$SKILL_INPUT"

if [[ ! -d "$DIR" && -d "$REPO_ROOT/$SKILL_INPUT" ]]; then
  DIR="$REPO_ROOT/$SKILL_INPUT"
fi

if [[ ! -d "$DIR" ]]; then
  echo "错误：目录不存在：$SKILL_INPUT" >&2
  exit 1
fi

TARGET_DIR="$(cd "$DIR" && pwd)"
TEST_SCRIPT="$TARGET_DIR/tests/run.sh"

echo "=== 校验 skill 目录：$TARGET_DIR ==="

bash "$VALIDATE_INTERNAL" "$TARGET_DIR"
echo "[PASS] 结构与规则校验通过"

if [[ ! -x "$TEST_SCRIPT" ]]; then
  echo "[FAIL] 缺少可执行测试脚本：$TEST_SCRIPT" >&2
  exit 1
fi
echo "[PASS] tests/run.sh 可执行"

placeholders=()
for placeholder_name in \
  SKILL_NAME \
  SKILL_DESCRIPTION \
  TITLE \
  DISPLAY_NAME \
  SHORT_DESCRIPTION \
  DISABLE_MODEL_INVOCATION \
  ALLOW_IMPLICIT_INVOCATION \
  DEFAULT_PROMPT
do
  placeholders+=("$(printf '%s%s%s' '{{' "$placeholder_name" '}}')")
done

for placeholder in "${placeholders[@]}"; do
  for file in "$TARGET_DIR/SKILL.md" "$TARGET_DIR/agents/openai.yaml" "$TARGET_DIR/tests/run.sh"; do
    if [[ -f "$file" ]] && grep -Fq "$placeholder" "$file"; then
      echo "[FAIL] 检测到未替换模板占位符：$placeholder (文件：$file)" >&2
      grep -Fn "$placeholder" "$file" >&2 || true
      exit 1
    fi
  done
done
echo "[PASS] 无未替换模板占位符"

if [[ "$(basename "$TARGET_DIR")" != "feipi-skill-govern" ]] \
  && grep -En '(^|[^A-Za-z])(tests|evals)/|scripts/test\.sh' "$TARGET_DIR/SKILL.md"; then
  echo "[FAIL] 普通 skill 的 SKILL.md 不得引用 tests/evals；仅 Skill Creator 在治理时加载开发目录" >&2
  exit 1
fi
echo "[PASS] 运行入口未引入开发目录"

python3 "$SCRIPT_DIR/validate_resources.py" "$TARGET_DIR" "${@:2}"

echo "校验通过：$TARGET_DIR"
