#!/usr/bin/env bash
set -euo pipefail
tests="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v python3 >/dev/null; then
  echo "需要安装 Python 3.11 或更高版本" >&2
  exit 1
fi
exec python3 -IB -m unittest discover -s "$tests" -p 'test_*.py'
