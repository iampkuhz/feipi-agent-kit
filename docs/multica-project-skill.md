# Multica 平台操作 Skill

`feipi-multica-operations` 在同一入口管理项目、资源和 Issue。调用者先选定动作、目标、最终内容和触发效果，Skill 执行七类原生工单操作并读回。工程 Workflow 显式调用项目交付门禁。清单外操作查 [官方手册与同版源码](../skills/collaboration/feipi-multica-operations/references/platform-reference.md)。默认使用官方 `multica`：平台已明确项目时，无需机器映射或仓库接入；本机映射只服务目录自动发现。部署声明管理哪些 Agent，与平台上哪些 Agent 可被授权执行任务，是两个独立问题。

## 原生引用与更名迁移

v13 将 `feipi-multica-manage-tasks` 更名为 `feipi-multica-operations`，沿用协作分类。建卡、编辑、评论和进展共用[原生引用与提及](../skills/collaboration/feipi-multica-operations/references/mentions.md)。脚本用当前工作区的 CLI 解析编号、名称和 UUID，保护编辑前的引用，检查完整读回。通知、派发和广播仍由调用者单独授权。

- 本机用 `./workbench install skills --skill feipi-multica-operations` 定点安装。验证新入口后再移出已核实来源的旧副本。受管项目的旧入口按[仓库接入](../skills/collaboration/feipi-multica-operations/references/project-setup.md)预览并更新。
- 工作区发布时按[组件说明](../components/multica/README.md)同步新 Skill、关联 Skill、四个工程 Agent v5、通用执行 Agent v2 和工程 Workflow v2。核对挂载和步骤引用后再评估旧工作区 Skill 的其他调用者。仓库合入不会直接改写 Cloud。

## 创建项目与补空图标

通过 Skill 新建项目时，Agent 默认选一个符合用途的 Emoji，用户指定的图标优先。名称含糊时参考简介或本次说明，仍不明确就用 📁。名称与图标由同一次 `project create` 提交。网页及其他客户端可独立创建项目，本流程不会拦截它们的请求。

已获准补缺时，按[项目图标](../skills/collaboration/feipi-multica-operations/references/project-management.md#项目图标)逐项核对未归档项目。后台任务只读盘点，跨项目写入沿用独立复核和交互式身份。已有图标在改名和复查时保持原样。权限不足、写入被拒或读回不符时，分别报告项目和图标的实际结果。

## 设计依据

| 对标来源 | 实现中的做法 | Multica Skill 的对应选择 |
|---|---|---|
| [Agent Skills 默认行为](https://agentskills.io/skill-creation/best-practices)与 [Anthropic 技能编写指南](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices) | 给出默认做法，按操作风险决定 Agent 的判断空间。 | 按用途选择图标，用户指定时保留原值。例子不构成固定映射，也不扩大写入授权。 |
| [Anthropic 的 Agent Skills 实践](https://www.anthropic.com/research/equipping-agents-for-the-real-world-with-agent-skills) | 可重复操作交给工具，通过代表性案例验证。 | Multica CLI 0.15.0 的 `project create` 和 `project update` 均支持 `--icon`。按 UUID 复查能发现此前的手改，复查与写入之间仍有并发风险。用超时、手改和重复执行检验边界。 |
| [OpenAI Linear Skill](https://github.com/openai/skills/blob/main/skills/.curated/linear/SKILL.md) | 先确认团队、项目和意图，按分诊、计划等场景组织步骤，先读再写。 | 先分流项目管理与 Issue 协作；用工作区、项目 UUID 定位，再选清单、概览或明确写动作。沿用本机 `multica` 登录态。 |
| [GitHub Awesome Copilot Issues Skill](https://github.com/github/awesome-copilot/blob/main/skills/github-issues/SKILL.md) 与 [GitHub Projects CLI](https://cli.github.com/manual/gh_project_item-edit) | 写前查询实际字段和目标 ID，按任务类型组织内容，只修改需要变更的字段，返回目标链接；Projects CLI 支持 JSON。 | 复用现有 Issue 模板；项目变更只传目标字段，用 JSON 读回确认，并返回已验证的链接或 UUID。 |
| [Anthropic Linear API Skill](https://github.com/anthropics/claude-tag-plugins/blob/main/linear/skills/linear-api/SKILL.md) | 单独核对身份，区分展示编号与 UUID，重复的筛选和分页封装在脚本。 | `project.py` 集中做工作区与项目身份核对、摘要和分页；只读列表与聚合概览封装，项目写入使用原生命令。 |
| [Multica 内置 Skill（0.6.3）](https://github.com/multica-ai/multica/blob/18fa9f728a9e25f2465df2789631edb2a75442ad/server/internal/service/builtin_skills/multica-platform/references/projects.md) | 通过原生 CLI 操作项目与资源；项目描述、仓库及目录会进入后续任务上下文。 | 区分项目资源、临时 checkout 和本机绑定；资源写前核对现有值，写后重列。只有明确要求才改变 Agent 的执行目录或方式。 |

## 项目操作示例

| 用户说法 | Skill 的行为 |
|---|---|
| “看进行中的项目；这个项目做到哪了？” | 从已确认的 CLI 工作区查清单，按 UUID 或仓库绑定查概览。项目完成数来自服务端总计，Issue 只取一页，资源按需展开。 |
| “新建发布准备项目，截止月底” | 核对工作区并查重，用 `project create --title "$title" --icon "$emoji"` 同传截止日期，按返回的 UUID 读回名称、日期和图标。超时先查原项目，只有确认未创建才重试。 |
| “补齐网页上新建的项目图标” | 只对清单和写前详情两次均为空的目标执行 `project update "$project_id" --icon "$emoji"`。读回并复查，空缺补齐后再跑零写入。 |
| “把这个 GitHub 仓库绑定到项目；把项目改为进行中” | 分别核对项目、资源和目标状态，按授权写入、读回。项目状态更新不会被扩写成 Issue 更新；目录映射与 Agent 派发仍是独立操作。 |

后续功能需要另有实际需求和命令证据再加入。当前无需增加 MCP、API 客户端、凭据来源或新的分发入口。项目删除、批量改写、工作流及服务运维未纳入这批功能。

运行方法见 [项目管理操作参考](../skills/collaboration/feipi-multica-operations/references/project-management.md)。

## 任务边界与恢复

- 每次写入核对身份、工作区、项目和 Issue；后台身份不完整时不回退个人 profile。派发核对平台 Agent、活动 Run 与已知目录约束，不以本机受管名单、模型、推理配置或 Skill 实例 ID 限制通用操作。
- 执行端确认实际 cwd、可执行文件、MCP 和验收能力；未知能力保留待验证，不伪称可用，也不因派发端缺少工具就拒绝。交接包区分 `required_executables` 与 `validation_commands`。
- 查询保留全部根线程轻量摘要，再按相关线程展开，避免只读最新五条遗漏要求。后台遵守当前平台每轮最终评论、正文文件与 parent 契约。
- 发布材料不强制附件、不自动改整单状态，也不代表测试或验收通过。只有明确意图且满足整单条件时单独改变状态。

确定性回归入口是目标 Skill 的 `tests/run.sh`，行为评估标准在 `evals/cases.json`。真实平台验证使用 Cloud 上明确授权的独立测试项目，分别记录原生派发与交付、重试恢复、身份拒绝及全部线程摘要；这些结果与源码结构通过、安装副本一致性分别报告。

## 2026-11-12 验证范围

- macOS 与 Podman Linux 实际运行项目脚本 24 项、组件 54 项测试；registry 全部 10 个 Skill 的布局与安装过滤校验通过。
- 当时的隔离 API、数据库和临时 profile 验证了实际派发、身份隔离、线程、附件和失败恢复。该自建平台实验已随 Podman 服务退役。
- 当时实测 API 0.6.3 与 CLI 0.8.2 混用存在附件关联冲突。重试保留了 pending 回执并避免重复上传。该结果仅适用于记录中的版本组合。
- v6 经工作台备份后定点安装到 Codex、Claude Code、Qwen、Qoder、OpenClaw；全部运行文件与源码一致，排除了 tests/evals。六个相关组件文件通过既有安装器定点发布；工作区 Skill 内容由原生 CLI 备份、更新及读回，保留现有 `-general` 展示名。
- 发布期间机器角色绑定发生变化，完整运维计划已失效，未应用。角色指令模板及运行文件已同步源码，但本轮未改平台 Agent 实例配置、模型或任务队列；角色声明与新机器绑定的诊断留在运维范围，不成为普通任务入口的前置条件。
