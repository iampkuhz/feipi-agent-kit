#!/usr/bin/env bash
set -euo pipefail

# 按仓库规则校验单个 skill 目录：
# - 命名规范 v2（feipi-<domain>-<action>-<object...>）
# - 源码领域与可选子领域
# - frontmatter 约束
# - 中文内容约束
# - 基础结构与元数据完整性

usage() {
  cat <<'USAGE'
用法:
  bash scripts/quick_validate_internal.sh <path-to-skill-folder>

示例:
  bash scripts/quick_validate_internal.sh skills/agent/skills/feipi-skill-govern
USAGE
}

if [[ $# -ne 1 ]]; then
  usage
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$SCRIPT_DIR/skill_identity.sh"
REPO_ROOT="$(skill_repo_root "$SKILL_DIR")"
DIR_INPUT="$1"
DIR="$DIR_INPUT"
if [[ ! -d "$DIR" && -d "$REPO_ROOT/$DIR_INPUT" ]]; then
  DIR="$REPO_ROOT/$DIR_INPUT"
fi

if [[ ! -d "$DIR" ]]; then
  echo "不是目录：$DIR" >&2
  exit 1
fi

TARGET_DIR="$(cd "$DIR" && pwd)"
BASE="$(basename "$TARGET_DIR")"

validate_skill_name "$BASE"
if [[ "$TARGET_DIR" == "$REPO_ROOT/skills/"* ]]; then
  relative="${TARGET_DIR#$REPO_ROOT/skills/}"
  segments=()
  IFS='/' read -r -a segments <<< "$relative"
  case "${#segments[@]}" in
    2) validate_skill_classification "${segments[0]}" ;;
    3) validate_skill_classification "${segments[0]}" "${segments[1]}" ;;
    *) echo "源码路径须为 skills/<领域>/[<子领域>/]<Skill ID>/：$relative" >&2; exit 1 ;;
  esac
fi

SKILL_FILE="$TARGET_DIR/SKILL.md"
if [[ ! -f "$SKILL_FILE" ]]; then
  echo "缺少文件：$SKILL_FILE" >&2
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "缺少依赖：python3（用于入口、可移植路径与平台检查）" >&2
  exit 1
fi

python3 - "$SKILL_FILE" "$BASE" <<'PYTHON'
from pathlib import Path
import re
import sys

entry = Path(sys.argv[1])
name = sys.argv[2]
lines = entry.read_text(encoding="utf-8").splitlines()
if not lines or lines[0] != "---" or "---" not in lines[1:]:
    sys.exit("Frontmatter 必须以 --- 开始并以 --- 结束")
end = lines.index("---", 1)
fields = {}
for line in lines[1:end]:
    key, _, value = line.partition(":")
    if key not in {"name", "description"}:
        continue
    if key in fields:
        sys.exit(f"Frontmatter 字段重复：{key}")
    value = value.strip()
    if len(value) > 1 and value[0] in ("'", '"') and value[0] == value[-1]:
        value = value[1:-1]
    fields[key] = value
if not fields.get("name") or not fields.get("description"):
    sys.exit("Frontmatter 必须包含非空的 name 与 description")
if fields["name"] != name:
    sys.exit(f"name 字段必须与目录名一致：name={fields['name']}, dir={name}")
description = fields["description"]
if re.search(r"<[^>]+>", description):
    sys.exit("description 不能包含 XML 标签")
if len(description) > 1024:
    sys.exit("description 长度不能超过 1024 字符")
if re.search(r"(我 | 我们 | 你 | 您)", description):
    sys.exit("description 建议使用第三人称，避免“我/我们/你/您”")

body = lines[end + 1:]
if len(body) > 500:
    sys.exit(f"SKILL.md 正文建议 <= 500 行，当前：{len(body)}")
# Literal activation syntax is different from a filename, a link, or a bare ID.
activation = re.compile(rf"(?<![A-Za-z0-9_./$\\-])[$/]{re.escape(name)}(?![A-Za-z0-9_./-])")
for number, line in enumerate(body, end + 2):
    if activation.search(line):
        sys.exit(f"{entry}:{number}：SKILL.md 正文出现本 Skill 的调用命令；入口示例应放在实际宿主配置或面向用户的文档")
if not any("\u3400" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff" for char in "\n".join(lines)):
    sys.exit("SKILL.md 必须包含中文内容（检测不到中文字符）")
PYTHON

if [[ -f "$TARGET_DIR/references/.env.example" ]]; then
  echo "禁止在 skill 目录下维护 references/.env.example，请统一维护到仓库根目录 .env.example" >&2
  exit 1
fi

if [[ "$BASE" == "feipi-skill-govern" ]]; then
  if [[ -d "$TARGET_DIR/assets/governance" ]]; then
    echo "feipi-skill-govern 禁止在 skill 内部提交临时治理产物目录 assets/governance/" >&2
    exit 1
  fi

  if find "$TARGET_DIR" -type f \
    \( \
      -name 'step-1-audit.template.md' -o \
      -name 'step-1-5-rename-review.template.md' -o \
      -name 'step-2-execution-checklist.template.md' -o \
      -name 'rename-plan.template.md' -o \
      -name 'governance-report.template.md' -o \
      -name 'anti-pattern.template.md' \
    \) | grep -q .
  then
    echo "feipi-skill-govern 检测到误提交的临时治理文档模板，请移到 tmp/ 或系统临时目录" >&2
    exit 1
  fi
fi

if grep -Eq '[A-Za-z]:\\|\\[A-Za-z0-9._-]+' "$SKILL_FILE"; then
  echo "SKILL.md 检测到 Windows 风格路径，请统一使用正斜杠" >&2
  exit 1
fi

if [[ "$BASE" != "feipi-skill-govern" ]]; then
  if grep -En 'make[[:space:]]+(new|test|validate)|bash[[:space:]]+scripts/(init_skill|validate|test)\.sh|^##[[:space:]]*维护与回归' "$SKILL_FILE" >&2; then
    echo "非 feipi-skill-govern 的 SKILL.md 禁止包含 repo 维护命令或“维护与回归”章节" >&2
    exit 1
  fi
fi

python3 "$SCRIPT_DIR/check_portability.py" "$TARGET_DIR"

while IFS= read -r script_path; do
  [[ -z "$script_path" ]] && continue
  bash -n "$script_path"
done < <(find "$TARGET_DIR" \( -type d -name node_modules -prune \) -o \( -type f -name '*.sh' -print \) | sort)
echo "[PASS] 全部 Bash 脚本语法检查通过"

python3 - "$TARGET_DIR" <<'PY'
import os
import sys
from pathlib import Path

root = Path(sys.argv[1])
skip = {"node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build"}
for current, directories, files in os.walk(root):
    directories[:] = [name for name in directories if name not in skip]
    for name in files:
        if name.endswith(".py"):
            path = Path(current) / name
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
PY
echo "[PASS] 全部 Python 脚本语法检查通过"

NODE_FILES="$(find "$TARGET_DIR" \( -type d -name node_modules -prune \) -o \
  \( -type f \( -name '*.js' -o -name '*.mjs' -o -name '*.cjs' \) -print \) | sort)"
if [[ -n "$NODE_FILES" ]]; then
  if ! command -v node >/dev/null 2>&1; then
    echo "[SKIP] 未安装 node，无法执行 JavaScript 语法检查"
  else
    while IFS= read -r script_path; do
      [[ -z "$script_path" ]] && continue
      node --check "$script_path"
    done <<< "$NODE_FILES"
    echo "[PASS] 全部 JavaScript 脚本语法检查通过"
  fi
fi

echo "[PASS] 路径与 macOS/Linux 兼容静态检查通过"
