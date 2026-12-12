# 原生任务操作与可选回执

## 身份、项目和只读上下文

`multica` 是默认入口。交互式调用沿用用户选定的 CLI profile 和工作区，不固定为 personal；后台使用注入的完整任务身份，不传个人 profile。选择工作区用 `--workspace-id`，不改变默认工作区。下面的 `mc` 仅表示已经选好身份的原生 CLI，`SKILL_DIR` 是本次加载的 Skill 目录。

```bash
mc() { multica --profile "$profile" --workspace-id "$workspace_id" "$@"; }
mc workspace get --output json
mc project get "$project_id" --output json
mc issue get "$issue_id" --output json
```

写操作前核对工作区 `id`、项目 `id/workspace_id` 和 Issue `id/project_id/workspace_id`，不靠标题或当前目录猜。单轮内复用读回结果；切换目标或恢复未知请求时重新核实。后台不得用上面带个人 profile 的函数；直接调用注入环境中的 `multica`。

也可用 Skill 的查询辅助入口，只有 Python 标准库和官方 CLI 即可工作：

```bash
python3 "$SKILL_DIR/scripts/project.py" find --project-id "$project_id" --profile "$profile" --workspace-id "$workspace_id" --query '关键词'
python3 "$SKILL_DIR/scripts/project.py" read "$issue_id" --project-id "$project_id" --profile "$profile" --workspace-id "$workspace_id"
python3 "$SKILL_DIR/scripts/project.py" read "$issue_id" --project-id "$project_id" --thread "$thread_id" --limit 10 --runs
```

显式项目无需 machine.json 或运维命令。后台省略 profile，所选工作区必须等于注入值；项目由当前平台任务上下文明确指定。需要从仓库自动发现时省略 `--project-id` 并用 `--directory`，见项目接入。

find 是一页标题/编号包含匹配，`has_more/next_offset` 用于继续，不是全局语义去重。read 默认读取需求预览和**全部根线程轻量摘要**；`--runs` 才查活动运行。先扫描完整索引，再按相关 ID 用 `--thread` 展开。正文截断时加 `--full-description`。原生线程游标在 stderr，继续读取使用成对的 `--before/--before-id`；不得因预览或尾部回复没有出现要求，就认定要求不存在。

## 写入、派发与发布

以下每一项都先按上节核对目标归属，并读当前环境给出的评论/状态规则。正文文件放实际工作目录内，以 UTF-8 写入真实换行；附件也遵守原生工作目录限制，不自动附加绕过参数。不要把未知来源正文拼进 shell。评论成功后才清理文件。

| 意图 | 原生操作 |
|---|---|
| 记录需求、不启动 | `mc issue create --project "$project_id" --title "$title" --status backlog --description-file ./task.md --output json`；不传 assignee，读回确认未启动。项目用自定义初始状态时按项目实际状态键。 |
| 静默更新需求、日期、优先级或状态 | `mc issue update "$issue_id" ... --no-start --output json`；只传要求修改的字段，读回。状态必须匹配项目实际工作流。 |
| 静默备注或发布材料 | 正文以 `/note` 开头：`mc issue comment add "$issue_id" --content-file ./reply.md --output json`；任务评论触发的回复需加本轮指定的 `--parent`。附件按需要追加 `--attachment`，已有提交或 PR 链接可直接放正文。 |
| 明确派发 | `mc agent list --output json` 选择 UUID，`mc agent get "$agent_id" --output json` 核对；查 `mc issue runs "$issue_id" --active --output json`。确认可启动后先 `mc issue assign "$issue_id" --to-id "$agent_id" --no-start --output json`，再发布包含 `[@名称](mention://agent/UUID)` 和交接内容的评论。读回触发结果和 Run；不使用会取消旧任务的 rerun。 |
| 原生 Workflow 交接 | 当前阶段通过且目标状态有对应接收席时，在当前线程发普通证据回执，再用 `mc issue status "$issue_id" "$next_status" --output json` 原生推进，读回状态、接收席及新的 Run。 |
| 其他已授权交接 | 没有对应状态接力时，先检查已有的一次性唤醒是否匹配本轮 Run、产出和接收席，否则走明确 mention。每次交接使用一个触发入口。 |
| 申请验收 | 材料发布后，仅在整单已满足申请条件且有相应意图时，单独 `mc issue update "$issue_id" --status "$review_status" --no-start --output json` 并读回。部分交付默认保留整单状态。 |

后台一轮只发最终评论（若当前平台有多线程/特殊角色规则，则按具体契约）。不为开始、过程或报告落盘另发评论。交付模板只组织证据，不替代测试、下载核对或验收人判断。需要核对附件时使用官方 attachment 帮助下载到本次唯一临时目录，并检查内容，而非把 hash 当正确性证明。

## 恢复原生操作

原生写操作超时或结果未知时，沿本轮 Issue、Run 和线程读回相关字段、评论及附件。只补做已确认未执行的动作。状态和 PR 合入证据分别从各自系统读取。
