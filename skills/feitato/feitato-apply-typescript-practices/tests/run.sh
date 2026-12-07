#!/usr/bin/env bash
set -euo pipefail

skill_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
skill_id="${skill_root##*/}"

grep -Fxq "name: $skill_id" "$skill_root/SKILL.md"
grep -Fxq 'install-scope: project' "$skill_root/SKILL.md"
grep -Fxq 'disable-model-invocation: false' "$skill_root/SKILL.md"
grep -Fxq 'user-invocable: false' "$skill_root/SKILL.md"
grep -Fxq '  allow_implicit_invocation: true' "$skill_root/agents/openai.yaml"
grep -Fxq 'MIT License' "$skill_root/../../../LICENSE"
test -s "$skill_root/references/patterns.md"
grep -Fq 'references/patterns.md' "$skill_root/SKILL.md"
