---
name: feipi-multica-manage-tasks
description: 用 Multica 查询、创建或更新工单，回复和发布材料，按 Workflow 接力，指派 Agent 或设置单卡唤醒。也适用于管理项目与仓库资源。平台写入按授权执行。
disable-model-invocation: false
icon: board-kanban
color: blue
---

# Multica 项目与任务协作

使用已安装的官方 `multica`。首次使用时查看本机版本及所需子命令帮助。沿用已选工作区和平台提供的任务上下文。`SKILL_DIR` 指本次加载的 Skill 根。

## 确定身份与目标

- 后台使用本轮注入的 task token、task ID、agent ID、workspace ID 和 server URL。缺任何一项时保留本地结果并报告，停止写入。交互式调用沿用用户选定的身份和工作区。
- 写前从 Skill 根读 `references/operations.md`「核对身份与归属」。仅在用户明确授权或仓库规则已对当前客户端和工作范围启用协作时写入。
- 用户以当前仓库为目标且平台未提供明确项目时，才按 `references/project-setup.md`「定位与主动纳管分开」定位。项目资料、成员及仓库资源的管理见 `references/project-management.md`。
- 需要执行仓库操作时，从本轮项目资源确认实际 checkout 和 Git 根，读取目标仓库的 `AGENTS.md` 及适用规约。

## 选择工单操作

从 Skill 根读 `references/operations.md` 的对应章节。已有活动 Run、接收方不明确或写入结果未知时，先用查询核对现状。

| 章节 | 核心入口 | 何时使用 |
| --- | --- | --- |
| 查询工单与执行 | `multica issue list / search / get`、`issue comment list`、`issue runs` | 找卡、读取要求和状态、核对已有 Run。先看完整的根线程摘要，再按需展开。 |
| 创建工单 | `multica issue create` | 用 `templates/task.md` 写范围和验收条件。区分先登记和明确要求启动。 |
| 静默更新工单 | `multica issue update --no-start` | 补充需求或调整字段，保留主动触发下一步的决定。 |
| 回复与发布材料 | `multica issue comment add` | 在正确线程发布说明、证据、PR 或附件。按本轮最终评论和正文文件约定执行。 |
| 推进与退回 | `multica issue status` | 达到项目步骤条件且获准后按 Workflow 换列，核对接收方和 Run。 |
| 指派与手工派发 | `multica agent list / get`、`issue assign --no-start`、`issue comment add` | 设负责人，或在已获授权时明确 `@Agent` 唤醒。先检查是否已有状态接力或匹配唤醒。 |
| 单卡唤醒与续接 | `multica issue wakeup list / create` | 已确认需等待本卡的事件或时间，登记续接条件，读回目标和规则。 |

工程 Workflow 启用交付门禁时，从 Skill 根读 `references/engineering-delivery.md` 的对应章节。按项目规约锁定目标、记录独立验收或核实实际合入，再执行获准的状态变更。

## 回报与恢复

返回已核实的 Issue 链接或 UUID、实际状态与执行结果、证据和缺项。分别说明材料已发布、已转验收、验收通过及已结卡。发出请求后结果未知时，从 Skill 根读 `references/operations.md`「恢复结果未知的操作」。
