#!/usr/bin/env bash
set -euo pipefail

skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repo_root="$(git -C "$skill_dir" rev-parse --show-toplevel)"
governance_scripts="$repo_root/skills/agent/skills/feipi-skill-govern/scripts"

python3 -B "$skill_dir/tests/check_runtime_routes.py" "$governance_scripts"
