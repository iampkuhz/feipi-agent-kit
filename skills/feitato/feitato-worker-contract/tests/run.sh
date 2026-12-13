#!/usr/bin/env bash
set -euo pipefail

skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repo_root="$(git -C "$skill_dir" rev-parse --show-toplevel)"
python3 -m unittest discover -s "$repo_root/components/multica/tests" \
  -k test_role_playbooks_cover_the_parent_routes_and_worker_contract
