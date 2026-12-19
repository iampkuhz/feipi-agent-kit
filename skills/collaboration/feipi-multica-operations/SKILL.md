---
name: feipi-multica-operations
description: 执行已授权的 Multica 平台操作并读回结果。适用于项目与资源管理、工单查询、建卡、静默编辑、评论与进展、换列、指派、派发和单卡唤醒。生成和核验原生引用，按授权处理提及。
disable-model-invocation: false
icon: board-kanban
color: blue
---

# Multica 平台操作

录卡、交接和执行前按本 Skill 根 `references/decisions.md` 的「来源」核实动作。运维与维护任务回报按该文件「首屏」核对实测结果。保留其他项目独立审查和渠道规则。

调用者确定要做的动作、授权对象、写入内容和触发效果。需求、验收结论和下一步由调用者按项目规约决定。使用最新稳定版官方 `multica`。CLI 负责认证、每轮凭据和权限错误，平台负责调度、唤醒与 Run 生命周期。本包选择请求范围，核对目标和业务结果。直接执行需要的命令，遇到具体差异再查帮助。

## 输入与输出

- 沿用已确认的工作区、项目、工单及回复目标。运行环境提供明确值时复用。仅需将名称、状态或 Workflow 的前进／退回解析为平台标识时，查询得到唯一结果即可。缺动作、目标、正文、触发方式或授权时，把具体缺项交回调用者。
- 后台沿用本轮注入身份。执行写入前，从 Skill 根读 `references/operations.md`「核对身份与归属」。由官方 CLI 认证，目标越界或无法确认所需执行身份时暂停对应写入。
- 项目和资源管理从本 Skill 根读 `references/project-management.md`，工单操作读 `references/operations.md` 的同名章节，表中指定独立文件的按该入口执行。返回实际写入及读回证据。多步动作分别回报。结果未知时按该文件「恢复结果未知的操作」核对同一请求。
- 起草或编辑 Description、评论、进展和交接时，涉及引用、提及或已有正文的，写前从本 Skill 根读 `references/mentions.md`，按该文件生成引用、保护原文并验收读回。其他 Skill 复用同一入口。

**研发版本。** 仅目标项目实际绑定 Kit 工程四席流程时，登记或补挂版本需求、组织发布及验收收尾前，先从本包根读 `references/engineering-release.md` 对应章节。汇总父卡不派工。General 和普通审查沿原流程。

## 只读诊断

查询单卡进展、阻塞或唤醒时，从本 Skill 根执行 `python3 -B scripts/project.py read 工单编号 --diagnose`。排查工作区全部项目用 `python3 -B scripts/project.py health`。个人终端按已有绑定传 `--profile` 和 `--workspace-id`。后台沿用注入身份。优先一次取回证据，仅在结果不全或需要进一步判断时继续查。范围见 `references/operations.md`「查询工单与执行」。

## 工单操作

General 流程（包括会议纪要）录卡、接手、换列和续接前，先完整读本包根的 `references/general.md`。

| 章节 | 调用者给出的业务输入 |
| --- | --- |
| 查询工单与执行 | 工单，或项目与查询条件。按需给线程、Run 或分页范围。 |
| 创建工单 | 项目、标题、最终正文、初始状态或已选定的建卡方式。 |
| 静默更新工单 | 工单、要改的字段和最终值。 |
| 回复与发布材料 | 工单、最终正文、回复方式、所需线程及附件。明确 `@` 交接走「指派与手工派发」。 |
| 推进与退回 | 工单、目标状态或明确的 Workflow 前进／退回、本次是否允许启动接力。 |
| 指派与手工派发 | 工单、目标及选择的动作。启动时还需交接正文。 |
| 工程退修与重规划 | 按本包根 `references/engineering-repair.md` 核对原卡反例和席位。 |
| 工程等待与接手 | 新增依赖、暂停、解阻或交接异常。按本 Skill 根 `references/engineering-waits.md` 做单卡核查，交出写域并结束父 Run。 |
| 单卡唤醒与续接 | 工单、等待条件或时间、接收 Agent、续接指令。事件等待需明确窗口。 |

建卡或维护 Description 时，从本 Skill 根读 `templates/task.md`。报告本轮实质变化时读 `templates/progress.md`。工程 Workflow 各席读当前步骤指定的交接模板。三类稿件的每级列表条目都以可独立读懂的加粗结论起笔，一条写一件事，再补必要条件、证据或动作。发布前删去提示和无内容的条目或小节，保留影响接手的待决事项。平台写入按已选动作执行。

仅提供本地目录时，按 `references/project-setup.md`「从目录查项目」做只读定位。清单外的动作、CLI 版本差异、平台行为或异常，读 `references/platform-reference.md`「检索顺序」，在原授权内确认能执行的同一动作。

## 异常重审与接回

收到工作区周期核查、异常事件或原席交回时，从本包根读 `references/reassessment.md`。使用受管范围与本轮身份，筛选、核权和交付分别留证。不得从超时或候选推断批准。
