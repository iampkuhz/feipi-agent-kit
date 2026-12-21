#!/usr/bin/env bash
set -euo pipefail

skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repo_root="$(git -C "$skill_dir" rev-parse --show-toplevel)"
cd "$repo_root/components/multica/tests"
python3 -B -m unittest test_commands.MulticaCase.test_local_mount_list_without_platform_writes
