#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
grep -Fx "name: feitato-build-bot-ui" "$root/SKILL.md" >/dev/null
grep -Fx "install-scope: project" "$root/SKILL.md" >/dev/null
grep -Fx "disable-model-invocation: true" "$root/SKILL.md" >/dev/null
