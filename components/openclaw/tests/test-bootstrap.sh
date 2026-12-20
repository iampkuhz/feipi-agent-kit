#!/bin/bash
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/feipi-bootstrap-test.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT
mkdir -p "$TEST_ROOT/source/skill" "$TEST_ROOT/kit/components/openclaw/scripts" "$TEST_ROOT/kit/components/openclaw/skill-list"
cp "$REPO_DIR/scripts/bootstrap.sh" "$TEST_ROOT/kit/components/openclaw/scripts/bootstrap.sh"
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
jq -n --arg repository "../../../source" --arg ref "$fixture_commit" \
  '{version:1,name:"bootstrap-commit-fixture",source:{type:"git-subdirectory",repository:$repository,ref:$ref,path:"skill"}}' \
  >"$TEST_ROOT/kit/components/openclaw/skill-list/fixture.json"
output="$(bash "$TEST_ROOT/kit/components/openclaw/scripts/bootstrap.sh" --dry-run)"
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
  >"$TEST_ROOT/kit/components/openclaw/skill-list/fixture.json"
output="$(HOME="$fixture_home" bash "$TEST_ROOT/kit/components/openclaw/scripts/bootstrap.sh" --dry-run)"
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
HOME="$fixture_home" PATH="$TEST_ROOT/bin:$PATH" bash "$TEST_ROOT/kit/components/openclaw/scripts/bootstrap.sh" --yes >/dev/null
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
  "$TEST_ROOT/kit/components/openclaw/skill-list/fixture.json" >"$TEST_ROOT/kit/components/openclaw/skill-list/second.json"
jq '.name = "bootstrap-other" | .source.repository = "~/missing source"' \
  "$TEST_ROOT/kit/components/openclaw/skill-list/fixture.json" >"$TEST_ROOT/kit/components/openclaw/skill-list/other.json"

bootstrap="$TEST_ROOT/kit/components/openclaw/scripts/bootstrap.sh"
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
rm "$TEST_ROOT/kit/components/openclaw/skill-list/second.json"
jq 'del(.setup)' "$TEST_ROOT/kit/components/openclaw/skill-list/fixture.json" >"$TEST_ROOT/trunk.json"
cp "$TEST_ROOT/trunk.json" "$TEST_ROOT/kit/components/openclaw/skill-list/fixture.json"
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
jq '.source.ref = "master"' "$TEST_ROOT/trunk.json" >"$TEST_ROOT/kit/components/openclaw/skill-list/fixture.json"
output="$(HOME="$fixture_home" bash "$bootstrap" --local-repo "$local_source" --dry-run)"
[[ "$output" == *"@ master"* && "$output" == *"$trunk_commit"* ]]
git -C "$local_source" branch -D master >/dev/null
git -C "$local_source" tag master "$trunk_commit"
if output="$(HOME="$fixture_home" bash "$bootstrap" --local-repo "$local_source" --dry-run 2>&1)"; then
  exit 1
fi
[[ "$output" == *"无法检出 Git 主干分支"* ]]

jq '.source.ref = "wrong-branch"' "$TEST_ROOT/trunk.json" >"$TEST_ROOT/kit/components/openclaw/skill-list/fixture.json"
if output="$(HOME="$fixture_home" bash "$bootstrap" --local-repo "$local_source" --dry-run 2>&1)"; then
  exit 1
fi
[[ "$output" == *"Git ref 必须为 main、master 或固定 commit SHA"* ]]
echo "bootstrap 固定 commit、主干安装、本地仓库选择与递归分发回归通过。"

# Governed releases are evaluated against real Git and the Kit governance entry.
kit_root="$(cd "$REPO_DIR/../.." && pwd -P)"
govern="$kit_root/skills/agent/skills/feipi-skill-govern"
govern_parent="$TEST_ROOT/kit/skills/agent/skills"
mkdir -p "$govern_parent"
ln -s "$govern" "$govern_parent/feipi-skill-govern"
release_name=feipi-agent-check-release
source_repo="$TEST_ROOT/source"
release_path=".agents/skills/$release_name"
release_source="$source_repo/$release_path"
mkdir -p "$source_repo/.agents/skills"
bash "$govern/scripts/init_skill.sh" "$release_name" --target "$source_repo/.agents/skills" >/dev/null
manifest="$TEST_ROOT/kit/components/openclaw/skill-list/release.json"
jq -n --arg name "$release_name" --arg url "file://$source_repo" --arg path "$release_path" \
  '{version:1,name:$name,source:{type:"git-subdirectory",repository:$url,ref:"main",path:$path},setup:{requireReleaseCheck:true}}' >"$manifest"
release_target="$fixture_home/.openclaw/skills/$release_name"
release_bootstrap() {
  HOME="$fixture_home" PATH="$TEST_ROOT/bin:$PATH" bash "$bootstrap" --manifest "$manifest" --yes "$@"
}
source_commit() {
  git -C "$source_repo" add -f "$release_path" CHANGELOG.md
  git -C "$source_repo" -c user.name=Test -c user.email=test@example.invalid commit --quiet -m fixture-release
}
cat > "$source_repo/CHANGELOG.md" <<EOF_CHANGELOG
# 变更记录

## 2026-12-13

- $release_name v1：首次发布。
EOF_CHANGELOG

# The installed candidate must satisfy the shared metadata and maintenance checks.
metadata="$TEST_ROOT/release-skill.md"
cp "$release_source/SKILL.md" "$metadata"
sed '/^icon:/d' "$metadata" > "$release_source/SKILL.md"
source_commit
if output="$(release_bootstrap 2>&1)"; then
  exit 1
fi
[[ "$output" == *"icon"* && ! -e "$release_target" ]]
cp "$metadata" "$release_source/SKILL.md"
source_commit
approved_commit="$(git -C "$source_repo" rev-parse HEAD)"
release_bootstrap >/dev/null
origin="$release_target/.openclaw/source-origin.json"
jq -e --arg commit "$approved_commit" '.git.commit == $commit and (.git.workingTreeSource | not)
  and .release.version == 1 and (.release.runtimeSha256 | length == 64)' "$origin" >/dev/null

# A local edit is neither the selected release nor an excuse to bypass it.
mkdir -p "$release_source/scripts"
printf 'candidate\n' > "$release_source/scripts/update.txt"
release_bootstrap --dry-run >/dev/null
[[ ! -e "$release_target/scripts/update.txt" ]]
source_commit
if output="$(release_bootstrap 2>&1)"; then
  exit 1
fi
[[ "$output" == *"运行内容已变化"* && ! -e "$release_target/scripts/update.txt" ]]
jq -e --arg commit "$approved_commit" '.git.commit == $commit' "$origin" >/dev/null

# A same-day amendment must be visible in the release record.
printf '\n## 历史说明\n\n资料保留。\n' >> "$source_repo/CHANGELOG.md"
sed 's/首次发布。/更新收件预览。/' "$source_repo/CHANGELOG.md" > "$TEST_ROOT/updated-changelog"
cp "$TEST_ROOT/updated-changelog" "$source_repo/CHANGELOG.md"
source_commit
release_bootstrap >/dev/null
[[ "$(cat "$release_target/scripts/update.txt")" == "candidate" ]]
jq -e '.release.version == 1 and .release.note == "更新收件预览。"' "$origin" >/dev/null

# Restoring the exact approved runtime works even if the installed copy was altered.
printf 'runtime drift\n' > "$release_target/scripts/update.txt"
release_bootstrap >/dev/null
[[ "$(cat "$release_target/scripts/update.txt")" == "candidate" ]]

# Selecting by local repository can match the approved remote, using its committed main.
git clone -q "file://$source_repo" "$fixture_home/maintainer checkout"
output="$(HOME="$fixture_home" bash "$bootstrap" --local-repo "$fixture_home/maintainer checkout" --dry-run 2>&1)"
[[ "$output" == *"$release_name"* && "$output" != *"bootstrap-other"* ]]
# Existing private Skills are enrolled at their first change. Once enrolled they
# cannot silently lose the provenance contract by editing their manifest.
jq 'del(.setup)' "$manifest" > "$TEST_ROOT/legacy-manifest"
cp "$TEST_ROOT/legacy-manifest" "$manifest"
if output="$(release_bootstrap 2>&1)"; then
  exit 1
fi
[[ "$output" == *"不能移除 requireReleaseCheck"* ]]
jq 'del(.release)' "$origin" > "$TEST_ROOT/legacy-origin"
cp "$TEST_ROOT/legacy-origin" "$origin"
release_bootstrap --dry-run >/dev/null
printf 'unaudited content\n' > "$release_source/scripts/update.txt"
source_commit
if output="$(release_bootstrap 2>&1)"; then
  exit 1
fi
[[ "$output" == *"先按 skill-list/README.md 接入发布检查"* ]]
[[ "$(cat "$release_target/scripts/update.txt")" == "candidate" ]]
echo "受管发布治理、版本记录、旧业务接入和恢复批准版本回归通过。"

# 使用真实媒体包和共享母版验证 Kit 本地工作树安装，模拟旧版图标断链。
kit="$TEST_ROOT/kit"
name=feipi-xiaohongshu-read-note
relative="skills/media/notes/$name"
icon=xiaohongshu-read-note.png
mkdir -p "$kit/scripts" "$kit/skills/media/notes" "$kit/assets/skill-icons"
cp "$kit_root/scripts/package_skill.py" "$kit/scripts/"
cp -R "$kit_root/$relative" "$kit/$relative"
cp "$kit_root/assets/skill-icons/$icon" "$kit/assets/skill-icons/"
cp "$REPO_DIR/skill-list/$name.json" "$kit/components/openclaw/skill-list/"
git -C "$kit" init -q
git -C "$kit" symbolic-ref HEAD refs/heads/main
git -C "$kit" add -f "$relative/SKILL.md"
git -C "$kit" -c user.name=Test -c user.email=test@example.invalid commit --quiet -m fixture
target="$fixture_home/.openclaw/skills/$name"
mkdir -p "$target/assets"
cp "$kit/$relative/SKILL.md" "$target/"
ln -s "$(readlink "$kit/$relative/assets/$icon")" "$target/assets/$icon"
media_install() {
  HOME="$fixture_home" PATH="$TEST_ROOT/bin:$PATH" bash "$bootstrap" --manifest "skill-list/$name.json" --yes "$@"
}
# 模拟原生 --force 替换已有安装。
output="$(media_install --dry-run)"
[[ "$output" == *"[update]"* ]]
rm "$target/assets/$icon"
media_install >/dev/null
[[ -f "$target/assets/$icon" && ! -L "$target/assets/$icon" ]]
cmp "$target/assets/$icon" "$kit/assets/skill-icons/$icon"
output="$(media_install --dry-run)"
[[ "$output" == *"[skip]"* ]]
printf 'invalid\n' > "$kit/assets/skill-icons/$icon"
if media_install --dry-run >/dev/null 2>&1; then exit 1; fi
cmp "$target/assets/$icon" "$kit_root/assets/skill-icons/$icon"
echo "媒体 Skill 图标实拷、重复安装及损坏母版拒绝回归通过。"
