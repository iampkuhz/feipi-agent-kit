#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
grep -Fx "name: feitato-create-formal-verification-skill" "$root/SKILL.md" >/dev/null
grep -Fx "install-scope: project" "$root/SKILL.md" >/dev/null
grep -Fx "disable-model-invocation: true" "$root/SKILL.md" >/dev/null
