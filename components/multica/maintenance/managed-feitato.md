# Multica 项目启动 Feitato Mode

本说明用于另行授权启用 Feitato Mode 的项目和角色。默认工程 Workflow 的四个角色禁止加载 Mode，沿各自的 Skill 声明工作。

Multica 将项目说明和资源写入每轮启动目录的 `.multica/project/resources.json`。启用的项目在说明里登记一行 `feitato-mode-bootstrap:`，并提供下方启动命令。Kit 来源固定为 `https://github.com/iampkuhz/feipi-agent-kit.git`。项目维护者在有权编辑项目配置时发布绑定。项目原有说明可以保留。消费工单沿用日常目标、范围和验收字段。

`kit_commit` 固定含启动器的完整 Kit 提交 SHA。用 `git rev-parse "<kit_commit>:skills/feitato/feitato-mode"` 取得 `mode_tree`。两者都须能从官方远端读回。更新版本时随新 checkout 启用新绑定。旧 checkout 遇到不同版本或同名个人安装时会停在归属检查。

## Managed Git 项目说明中的启动段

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
  "$kit/workbench" multica feitato prepare --launch "$launch" --checkout "$checkout"
)
```
<!-- project-bootstrap-end -->

协调席需要跑合入核对时，复用同一段对 Kit 来源和 SHA 的检查。在临时 Kit 清理前，将最后一行换为 `"$kit/workbench" multica verify merge --repo "$repo" --pr "$pr" --base "$base" --head "$reviewed_head"`。参数来自已确认的工单目标和独立验收回执。

## 隔离项目的 `local_directory/in_place` 同根启动

项目维护者先核准独占试验目录与 daemon，并在项目中登记唯一一条资源，类型为 `local_directory`，显式设置 `execution_mode=in_place`。用 `pwd -P` 在实际 Git 根取得 `local_path`，避免符号链接。项目说明沿用上面的启动段，把绑定行替换为下面这一行。填写平台资源 UUID 和该 Git 根的完整 HEAD。用 `git config --local --get remote.origin.url` 取得 origin 原值，使用无凭据 URL。

```text
feitato-mode-bootstrap: {"kit_commit":"<kit-commit>","mode_tree":"<mode-tree>","in_place":{"resource_id":"<resource-uuid>","origin":"https://github.com/<owner>/<repo>.git","head":"<project-head>"}}
```

在本轮原生 Multica 工单的启动目录执行。启动段中定位 Managed Git 检出的说明改为直接在代码块的 `launch=$(pwd -P)` 后设置 `checkout="$launch"`。各席沿用同一组固定版本，执行后按回执定位 Skill 和对应 Playbook。

启动器用本轮注入的 `MULTICA_CLI_PATH` 只读核对运行中的工单和 daemon，再将注入快照与平台当前的项目绑定及资源登记对照。工单、工作区、daemon、资源、实际 Git 根、origin 或 HEAD 失配时停止。缺少可核对的原生 Run，或资源配置不唯一时也停止。池化运行时由官方 CLI 加载本轮身份。项目提交更新后，先由维护者更新固定 HEAD，再启动后续工单。

## 验收

- 确认各席从项目说明收到相同绑定。用专用校验卡经原生状态进入实现和独立验收，记录 Run、Git HEAD、两个版本标识、`files` 以及各自实际加载的 Playbook。普通工单正文沿用任务要求。
- 同一检出再次运行返回 `unchanged`，新检出返回 `installed`。核对前后 Git HEAD、跟踪文件和 Codex 配置。启动器只在 Git 已忽略的 `.agents/skills/` 中发布完整 Git tree，另写归属回执及装配锁。
- 未启用项目继续原有流程。固定版本失配、未授权来源、Git 跟踪路径以及同名归属冲突均应阻断。当前 PR 的 `Kit verification` 和实际原生 Run 证据供独立席回读。
- 同根入口的回归使用临时 Git 仓库与合成的原生 CLI 返回值。专用 daemon 上的连续角色 Run 需要按试验项目的门禁另行验证。
