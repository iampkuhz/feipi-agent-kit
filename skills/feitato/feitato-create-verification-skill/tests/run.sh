#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
example="$root/references/feature-map-example"
for page in README.md create-note.md search.md; do
  test -s "$example/$page"
done
for page in create-note.md search.md; do
  grep -F "](./$page)" "$example/README.md" >/dev/null
  grep -Fx '## Sub-features' "$example/$page" >/dev/null
  grep -Fx '## How to get to it (user POV)' "$example/$page" >/dev/null
  grep -Fx '## Driving it with control-notes' "$example/$page" >/dev/null
  grep -Fx '## Gotchas' "$example/$page" >/dev/null
done
