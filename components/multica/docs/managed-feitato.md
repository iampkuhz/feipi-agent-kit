# Managed Git 项目启动 Feitato Mode

Multica 将项目说明和资源写入每轮启动目录的 `.multica/project/resources.json`。启用的项目在说明里登记一行 `feitato-mode-bootstrap:`，并提供下方启动命令。Kit 来源固定为 `https://github.com/iampkuhz/feipi-agent-kit.git`。项目维护者在有权编辑项目配置时发布绑定。项目原有说明可以保留。消费工单沿用日常目标、范围和验收字段。

`kit_commit` 固定含启动器的完整 Kit 提交 SHA。用 `git rev-parse "<kit_commit>:skills/feitato/feitato-mode"` 取得 `mode_tree`。两者都须能从官方远端读回。更新版本时随新 checkout 启用新绑定。旧 checkout 遇到不同版本或同名个人安装时会停在归属检查。

## 项目说明中的启动段

将下方起止标记之间的内容追加到已获准启用的项目说明。将两个占位符换成完整 SHA。已有工作流的角色从 Project Context 执行该段。若项目已有更早读取 Mode 的步骤，应把同一启动段安排在首次读取前，并核对该工作流的使用范围。

<!-- project-bootstrap-start -->
本项目启用 Feitato Mode。启动配置固定如下。

feitato-mode-bootstrap: {"kit_commit":"<kit-commit>","mode_tree":"<mode-tree>"}

每个席在本轮的 Multica 外层启动目录核对注入的项目 GitHub 资源，用原生 `"$MULTICA_CLI_PATH" repo checkout` 按资源的 URL 和 ref 定位本轮检出。把返回的 Git 根绝对路径放入 `checkout`。按项目规约核权，在首次读取 Feitato Mode 前运行以下命令。准备成功后，完整读取回执里的 `skill` 文件，再完整读取同版适用 Playbook。发生阻断时回报实际失败。

```bash
(
  set -eu
  launch=$(pwd -P)
  kit_commit=$(python3 - "$launch/.multica/project/resources.json" <<'PY'
import json
import re
import sys

with open(sys.argv[1], encoding="utf-8") as stream:
    description = json.load(stream).get("project_description", "")
prefix = "feitato-mode-bootstrap:"
rows = [line[len(prefix):] for line in description.splitlines() if line.startswith(prefix)]
if len(rows) != 1:
    sys.exit("Feitato Mode 启动阻断：需要唯一的 Multica 项目绑定")
pin = json.loads(rows[0]).get("kit_commit")
if not isinstance(pin, str) or not re.fullmatch(r"[0-9a-f]{40}", pin):
    sys.exit("Feitato Mode 启动阻断：Kit commit 须为完整 SHA")
print(pin)
PY
  )
  kit=$(mktemp -d)
  trap 'rm -rf -- "$kit"' EXIT
  git -C "$kit" init -q
  git -C "$kit" remote add origin https://github.com/iampkuhz/feipi-agent-kit.git
  GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null \
    git -C "$kit" -c protocol.allow=never -c protocol.https.allow=always \
    fetch -q --depth=1 https://github.com/iampkuhz/feipi-agent-kit.git "$kit_commit"
  test "$(git -C "$kit" rev-parse 'FETCH_HEAD^{commit}')" = "$kit_commit"
  GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null \
    git -C "$kit" -c core.hooksPath=/dev/null checkout -q --detach "$kit_commit"
  python3 "$kit/components/multica/scripts/prepare-feitato.py" "$launch" "$checkout"
)
```
<!-- project-bootstrap-end -->

## 验收

- 确认各席从项目说明收到相同绑定。用专用校验卡经原生状态进入实现和独立验收，记录 Run、Git HEAD、两个版本标识、`files` 以及各自实际加载的 Playbook。普通工单正文沿用任务要求。
- 同一检出再次运行返回 `unchanged`，新检出返回 `installed`。核对前后 Git HEAD、跟踪文件和 Codex 配置。启动器只在 Git 已忽略的 `.agents/skills/` 中发布完整 Git tree，另写归属回执及装配锁。
- 未启用项目继续原有流程。固定版本失配、未授权来源、Git 跟踪路径以及同名归属冲突均应阻断。当前 PR 的 `Kit verification` 和实际原生 Run 证据供独立席回读。
