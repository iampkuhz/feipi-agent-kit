#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
test -s "$root/../../../LICENSE"
test -s "$root/SKILL.md"
