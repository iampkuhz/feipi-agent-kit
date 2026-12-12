# Multica 原生工单操作

## 核对身份与归属

交互式调用沿用选定的 CLI profile 和工作区。如需明确指定，使用原生全局 `--profile` 和 `--workspace-id`，不切换默认配置。后台直接用注入身份调用 `multica`，不读取或回退个人 profile。`SKILL_DIR` 指本次加载的 Skill 根。

```bash
multica workspace get --output json
multica project get "$project_id" --output json
multica issue get "$issue_id" --output json
```

写前核对工作区 `id`、项目 `id/workspace_id`、已有工单的 `id/project_id/workspace_id`。本轮可复用已核实结果，切换目标或恢复未知请求时重新核对。执行仓库命令前核对实际 cwd 和项目授权。

## 查询工单与执行

已知项目时用 `multica issue list --project "$project_id" --output json`，按 `has_more` 翻页。跨标题、描述和评论找线索可用 `multica issue search "$query" --output json`。搜索返回候选，逐张用 `issue get` 核对完整编号及项目，尤其是按编号搜索时。

```bash
multica issue comment list "$issue_id" --roots-only --summary --output json
multica issue comment list "$issue_id" --thread "$thread_id" --tail 10 --output json
multica issue runs "$issue_id" --active --output json
```

完整查看根线程摘要，再展开含有效要求、授权或更新的线程。正文或回复仍不完整时沿相关线程继续读取。展开线程的翻页游标在 stderr，用成对的 `--before/--before-id`。只看最近几条或折叠结论时，按实际覆盖范围报告。需要被折叠的已解决讨论时，按当前 CLI 帮助选择相应的完整读取模式。

`scripts/project.py` 的 `find` 和 `read` 可辅助有界查询。用 `--project-id` 指定已核对的项目，只有从本机目录自动发现时才用 `--directory`。`find` 是一页标题或编号匹配，按 `has_more/next_offset` 继续。`read` 默认返回需求预览和全部根线程摘要，按需使用 `--full-description`、`--thread` 和 `--runs`。后台省略 profile，所选工作区必须等于注入值。

## 创建工单

从 Skill 根用 `templates/task.md` 写问题、范围和验收条件，在实际工作目录保存 UTF-8 正文。

```bash
multica issue create --project "$project_id" --title "$title" --status backlog --description-file ./task.md --output json
```

先登记用项目实际待排期状态，工程 Workflow 为 `backlog`。明确要求立即交 Workflow 时，使用项目的启动状态，工程 Workflow 为 `todo`，让目标列决定接收方。按这两种方式建卡时都省略 assignee，读回卡片和 Run。注明“由当前聊天处理”时可发静默备注。它只记录归属意图，目录锁和原生会话依运行环境确定。

## 静默更新工单

用 `multica issue update "$issue_id" --no-start`，只传授权变更的字段，例如 `--description-file`、`--priority` 或本版 CLI 支持的字段参数。读回实际字段。项目的自定义状态按配置核对；带接收角色的阶段交接按下文「推进与退回」。

## 回复与发布材料

评论用 `multica issue comment add "$issue_id" --content-file ./reply.md --output json`。在实际 cwd 写 UTF-8 文件，保留真实换行。由评论触发的任务加上本轮指定的 `--parent`，合并线程按实际环境给出的目标回复。后台遵守本轮最终评论契约，平台要求只发最终评论时，开始和过程信息留在当前执行。

静默备注、只发布材料或为后续原生换列留证时，正文以 `/note` 开头，交接由选定的触发入口执行。把已有 PR 或提交链接直接写进正文，按需要传 `--attachment`。正文和附件遵循原生 cwd 限制。核对附件时用官方下载命令写入本次唯一临时目录，再检查内容。写入成功并读回后清理临时正文，失败或结果未知时保留。

交付内容可按 Skill 根的 `templates/delivery.md` 组织。只发布材料时保留整单状态；满足项目条件并已获授权时，再单独执行状态迁移。

## 推进与退回

先从本轮 Workflow 上下文核对步骤判据、目标状态键和接收方。信息不足时，用 `multica project workflow get "$project_id" --output json` 查看项目实际生效的 Workflow。若当前 CLI 缺少此命令且本轮上下文不足，报告缺项，暂停依赖这些信息的换列或派发。

按「回复与发布材料」在实际线程留证，再用 `multica issue status "$issue_id" "$target_status" --output json` 换列。读回状态、接收方和 Run。Workflow 的 `next_status_key` 和 `back_status_key` 指明推进与退回的目标，项目规约决定何时满足条件。

有对应接收角色时，让状态变化触发下一步。仅在明确要求静默换列时用 `--no-start`。同次交接使用一个触发入口；已有匹配唤醒时按「单卡唤醒与续接」处理，其他获授权的手工派发按下一节。

## 指派与手工派发

用 `multica agent list` 和 `multica agent get "$agent_id"` 核对目标 UUID、项目权限和可知的资源约束。先查 `issue runs --active`，已有活动执行时先确认如何交接。设负责人使用 `multica issue assign "$issue_id" --to-id "$agent_id" --no-start --output json`，读回负责人。

按「推进与退回」核对 Workflow 路线，并检查是否已有匹配唤醒。明确获准手工启动且两个触发入口都不适用时，在本轮目标线程的评论正文写 `[@名称](mention://agent/UUID)`。交接给当前负责人时可直接用该评论。读回评论、触发结果和 Run。`queued` 表示已接收派发，实际运行及完成情况以 Run 回读为准。

用 Skill 根的 `templates/handoff.json` 写目标、范围、期望目录、通过标准、已有产物和剩余工作。`required_executables` 放程序名，`validation_commands` 放完整验收命令，`required_mcp` 放待核验能力。实际 cwd、工具能力和 MCP 由执行端确认，缺失时报告具体失败层。

## 单卡唤醒与续接

有已授权的等待条件且确需续接时，用 `multica issue wakeup list "$issue_id" --output json` 核对该卡的现有规则。同一用途、条件和接手目标已有启用且未结束的规则时复用。交互式设置时传已核实的 `--agent-id`；后台为本 Agent 续接时可沿用注入身份。需要在原线程交付时传本轮真实的 `--parent`。事件等待按实际窗口用 `--expires-in` 或 `--expires-at`。在指令写清触发后要检查什么，登记后读回规则并记录恢复点。

等待单一时间点时可用 `multica issue wakeup create "$issue_id" --kind at --at "$resume_at" --instruction-file ./resume.md`，其中 `resume_at` 使用 RFC3339 时间。

工程卡等待关联 PR 合入时，先按 Skill 根的 `references/engineering-delivery.md`「等待后续合入」核对关联，再用 `multica issue wakeup create "$issue_id" --until-pr merged --instruction-file ./resume.md` 登记单卡续接。触发后仍须重新核对卡片和实际合入证据。项目级巡检及定期补派由项目单独定义和授权。

## 恢复结果未知的操作

超时或结果未知时，先从平台读回工单、字段、评论、附件、唤醒规则或 Run，只补做已确认缺失的动作。无法判断时保留本次输入与待核状态，避免重复建卡、发布或启动。状态和 PR 合入证据分别从各自系统核对。
