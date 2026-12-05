#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
log="$scratch/decisions.tsv"
"$root/scripts/log.sh" "$log" prepare 'choose' 'bounded' '@evidence' 'open'
"$root/scripts/log.sh" "$log" validate 'correct' 'proof' 'artifact' 'passed'
head -n 1 "$log" | cmp - "$root/references/decision-log-template.tsv"
awk -F '\t' 'NF!=6{exit 1} END{if(NR!=3)exit 1}' "$log"
