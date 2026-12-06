#!/bin/bash
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/feipi-bootstrap-test.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT
mkdir -p "$TEST_ROOT/source/skill" "$TEST_ROOT/consumer/scripts" "$TEST_ROOT/consumer/skill-list"
cp "$REPO_DIR/scripts/bootstrap.sh" "$TEST_ROOT/consumer/scripts/bootstrap.sh"
cat >"$TEST_ROOT/source/skill/SKILL.md" <<'EOF'
---
name: bootstrap-commit-fixture
description: Fixed commit installation regression fixture.
---
EOF
mkdir -p "$TEST_ROOT/source/skill/scripts"
printf 'runtime\n' >"$TEST_ROOT/source/skill/scripts/keep.txt"
for development_dir in maintenance tests evals node_modules nested/maintenance nested/tests nested/evals nested/node_modules; do
  mkdir -p "$TEST_ROOT/source/skill/$development_dir"
  printf 'development-only\n' >"$TEST_ROOT/source/skill/$development_dir/sentinel"
done
git -C "$TEST_ROOT/source" init --quiet
git -C "$TEST_ROOT/source" symbolic-ref HEAD refs/heads/main
git -C "$TEST_ROOT/source" add -f skill
git -C "$TEST_ROOT/source" -c user.name=Test -c user.email=test@example.invalid commit --quiet -m fixture
fixture_commit="$(git -C "$TEST_ROOT/source" rev-parse HEAD)"
# A later HEAD proves that the requested object, not the current branch, is used.
echo later >"$TEST_ROOT/source/later.txt"
git -C "$TEST_ROOT/source" add later.txt
git -C "$TEST_ROOT/source" -c user.name=Test -c user.email=test@example.invalid commit --quiet -m later
jq -n --arg repository "../source" --arg ref "$fixture_commit" \
  '{version:1,name:"bootstrap-commit-fixture",source:{type:"git-subdirectory",repository:$repository,ref:$ref,path:"skill"}}' \
  >"$TEST_ROOT/consumer/skill-list/fixture.json"
output="$(bash "$TEST_ROOT/consumer/scripts/bootstrap.sh" --dry-run)"
[[ "$output" == *"commit $fixture_commit ->"* ]]
# 当前 HOME 含空格且不同于开发者 HOME，真实本地 Git 工作树仍应可发现。
fixture_home="$TEST_ROOT/isolated home"
mkdir -p "$fixture_home"
cp -R "$TEST_ROOT/source" "$fixture_home/local source"
fixture_branch="$(git -C "$TEST_ROOT/source" symbolic-ref --short HEAD)"
# 保留字面 ~/，验证安装器自行解析；此处故意不让 Shell 展开。
# shellcheck disable=SC2088
jq -n --arg repository '~/local source' --arg ref "$fixture_branch" \
  '{version:1,name:"bootstrap-commit-fixture",source:{type:"git-subdirectory",repository:$repository,ref:$ref,path:"skill"},setup:{useLocalWorkingTree:true}}' \
  >"$TEST_ROOT/consumer/skill-list/fixture.json"
output="$(HOME="$fixture_home" bash "$TEST_ROOT/consumer/scripts/bootstrap.sh" --dry-run)"
[[ "$output" == *"local working tree $fixture_home/local source"* ]]
# 原生安装命令用最小替身保留接收到的真实分发内容；不模拟过滤规则。
mkdir -p "$TEST_ROOT/bin"
cat >"$TEST_ROOT/bin/openclaw" <<'SH'
#!/bin/bash
set -euo pipefail
[[ "$1 $2" == 'skills install' && "$5" == '--as' ]]
target="$OPENCLAW_STATE_DIR/skills/$6"
mkdir -p "$target"
cp -R "$3/." "$target/"
SH
chmod +x "$TEST_ROOT/bin/openclaw"
HOME="$fixture_home" PATH="$TEST_ROOT/bin:$PATH" bash "$TEST_ROOT/consumer/scripts/bootstrap.sh" --yes >/dev/null
installed="$fixture_home/.openclaw/skills/bootstrap-commit-fixture"
[[ -f "$installed/scripts/keep.txt" ]]
for development_dir in maintenance tests evals node_modules nested/maintenance nested/tests nested/evals nested/node_modules; do
  [[ ! -e "$installed/$development_dir" ]]
done

# 按仓库选择时，安装同一工作树的两个声明，跳过其他仓库。
mkdir -p "$fixture_home/local source/second"
sed 's/bootstrap-commit-fixture/bootstrap-local-second/' "$fixture_home/local source/skill/SKILL.md" \
  >"$fixture_home/local source/second/SKILL.md"
jq '.name = "bootstrap-local-second" | .source.path = "second"' \
  "$TEST_ROOT/consumer/skill-list/fixture.json" >"$TEST_ROOT/consumer/skill-list/second.json"
jq '.name = "bootstrap-other" | .source.repository = "~/missing source"' \
  "$TEST_ROOT/consumer/skill-list/fixture.json" >"$TEST_ROOT/consumer/skill-list/other.json"

bootstrap="$TEST_ROOT/consumer/scripts/bootstrap.sh"
local_source="$fixture_home/local source"
second_target="$fixture_home/.openclaw/skills/bootstrap-local-second"
output="$(HOME="$fixture_home" bash "$bootstrap" --local-repo "$local_source" --dry-run)"
[[ "$output" == *"检测到本地 Git 工作树"* && "$output" == *"bootstrap-local-second"* ]]
[[ "$output" != *"bootstrap-other"* && ! -e "$second_target" ]]
HOME="$fixture_home" PATH="$TEST_ROOT/bin:$PATH" bash "$bootstrap" --local-repo "$local_source" --yes >/dev/null
jq -e '.subdirectory == "second" and .git.workingTreeSource' "$second_target/.openclaw/source-origin.json" >/dev/null

if output="$(HOME="$fixture_home" bash "$bootstrap" --local-repo "$fixture_home/missing source" --dry-run 2>&1)"; then
  exit 1
fi
[[ "$output" == *"本地仓库目录不可访问"* ]]
if output="$(HOME="$fixture_home" bash "$bootstrap" --local-repo "$local_source/skill" --dry-run 2>&1)"; then
  exit 1
fi
[[ "$output" == *"请提供本地 Git 工作树的根目录"* ]]
if output="$(HOME="$fixture_home" bash "$bootstrap" --local-repo "$TEST_ROOT/source" --dry-run 2>&1)"; then
  exit 1
fi
[[ "$output" == *"没有声明来自该仓库的 skill"* ]]
git -C "$local_source" checkout -qb wrong-branch
if output="$(HOME="$fixture_home" bash "$bootstrap" --local-repo "$local_source" --dry-run 2>&1)"; then
  exit 1
fi
[[ "$output" == *"当前为 wrong-branch"* && "$output" == *"要求 $fixture_branch"* ]]

# 正式安装只读取主干提交，开发分支及其工作区可继续修改。
rm "$TEST_ROOT/consumer/skill-list/second.json"
jq 'del(.setup)' "$TEST_ROOT/consumer/skill-list/fixture.json" >"$TEST_ROOT/trunk.json"
cp "$TEST_ROOT/trunk.json" "$TEST_ROOT/consumer/skill-list/fixture.json"
printf 'development commit\n' >"$local_source/skill/scripts/keep.txt"
git -C "$local_source" add skill/scripts/keep.txt
git -C "$local_source" -c user.name=Test -c user.email=test@example.invalid commit --quiet -m development
printf 'working tree\n' >"$local_source/skill/scripts/keep.txt"
trunk_commit="$(git -C "$local_source" rev-parse refs/heads/main)"
HOME="$fixture_home" PATH="$TEST_ROOT/bin:$PATH" bash "$bootstrap" --local-repo "$local_source" --yes >/dev/null
[[ "$(cat "$installed/scripts/keep.txt")" == runtime ]]
[[ "$(git -C "$local_source" symbolic-ref --short HEAD)" == wrong-branch ]]
[[ "$(cat "$local_source/skill/scripts/keep.txt")" == "working tree" ]]
jq -e --arg commit "$trunk_commit" '.git.ref == "main" and .git.commit == $commit and (.git.workingTreeSource | not)' \
  "$installed/.openclaw/source-origin.json" >/dev/null

git -C "$local_source" branch master "$trunk_commit"
jq '.source.ref = "master"' "$TEST_ROOT/trunk.json" >"$TEST_ROOT/consumer/skill-list/fixture.json"
output="$(HOME="$fixture_home" bash "$bootstrap" --local-repo "$local_source" --dry-run)"
[[ "$output" == *"@ master"* && "$output" == *"$trunk_commit"* ]]
git -C "$local_source" branch -D master >/dev/null
git -C "$local_source" tag master "$trunk_commit"
if output="$(HOME="$fixture_home" bash "$bootstrap" --local-repo "$local_source" --dry-run 2>&1)"; then
  exit 1
fi
[[ "$output" == *"无法检出 Git 主干分支"* ]]

jq '.source.ref = "wrong-branch"' "$TEST_ROOT/trunk.json" >"$TEST_ROOT/consumer/skill-list/fixture.json"
if output="$(HOME="$fixture_home" bash "$bootstrap" --local-repo "$local_source" --dry-run 2>&1)"; then
  exit 1
fi
[[ "$output" == *"Git ref 必须为 main、master 或固定 commit SHA"* ]]
echo "bootstrap 固定 commit、主干安装、本地仓库选择与递归分发回归通过。"
