#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
test -s "$root/SKILL.md"
test -s "$root/agents/openai.yaml"
test -s "$root/../../../THIRD-PARTY-NOTICES"
