#!/usr/bin/env bash
set -euo pipefail

skill_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
skill_id="${skill_root##*/}"

grep -Fxq "name: $skill_id" "$skill_root/SKILL.md"
grep -Fxq 'disable-model-invocation: false' "$skill_root/SKILL.md"
grep -Fxq 'user-invocable: false' "$skill_root/SKILL.md"
grep -Fxq '  allow_implicit_invocation: true' "$skill_root/agents/openai.yaml"
grep -Fxq 'MIT License' "$skill_root/../../../LICENSE"
grep -Fq '`$feitato-verify-benchmarks`' "$skill_root/SKILL.md"
printf '%s：入口身份、调用策略与许可证检查通过。\n' "$skill_id"
