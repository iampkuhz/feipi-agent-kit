#!/usr/bin/env bash
set -euo pipefail

if ! command -v node >/dev/null 2>&1; then
  echo 'Statechart 夹具测试需要 Node 22.18 至 22.x 或 23.6 及以上。' >&2
  exit 127
fi
if ! node -e 'const [major, minor] = process.versions.node.split(".").map(Number); process.exit(major === 22 && minor >= 18 || major === 23 && minor >= 6 || major >= 24 ? 0 : 1)'; then
  echo '当前 Node 版本不受支持，夹具测试需要 Node 22.18 至 22.x 或 23.6 及以上。' >&2
  exit 2
fi

for tool in ps mkfifo; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    printf 'Statechart 进程清理测试需要 %s。请安装提供该命令的系统工具后重试。\n' "$tool" >&2
    exit 127
  fi
done

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/feiteto-statechart-tests.XXXXXXXX")"
trap 'rm -rf -- "$scratch"' EXIT
cp -R "$repo_dir/scripts" "$scratch/scripts"
cp -R "$repo_dir/references" "$scratch/references"
cp -R "$repo_dir/tests/upstream" "$scratch/scripts/test"
mkdir "$scratch/tmp"
export TMPDIR="$scratch/tmp"
cd "$scratch/scripts"
unset TLA2TOOLS JAVA
node --disable-warning=ExperimentalWarning --test \
  test/chart.test.ts \
  test/cli.test.ts \
  test/messages.test.ts \
  test/pipeline.test.ts \
  test/plain-tlc.test.ts
