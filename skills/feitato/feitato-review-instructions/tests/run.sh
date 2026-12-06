#!/usr/bin/env bash
set -euo pipefail

skill_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
skill_id="${skill_root##*/}"

grep -Fxq "name: $skill_id" "$skill_root/SKILL.md"
grep -Fxq 'disable-model-invocation: true' "$skill_root/SKILL.md"
grep -Fxq 'install-scope: project' "$skill_root/SKILL.md"
grep -Fxq '  allow_implicit_invocation: false' "$skill_root/agents/openai.yaml"
grep -Fxq 'Copyright (c) 2026 Lauren Tan' "$skill_root/LICENSE-UPSTREAM"
