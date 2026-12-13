# Multica 工程配置

在运行本机 Multica daemon 的管理员终端执行 `./workbench multica apply`。本机只连接一个工作区时，命令显示该工作区并直接使用。连接多个时，按列出的序号选择本次发布目标。随后在选中的工作区核对本机在线的 Codex runtime，依次同步工程字段、工作区 Skill、Agent、工程 Squad 和 Workflow。

发布回执会显示 Squad 的 key、名称、版本和 UUID，以及 Workflow 的 key、名称和 UUID。用 `multica squad get <Squad UUID> --output json` 查负责人、说明和发布版本，用 `multica squad member list <Squad UUID>` 查成员及职责。

项目绑定是单独的平台操作。要让项目使用已发布的流程，在同一工作区用原生 `multica project workflow set <项目> <回执中的 Workflow UUID>`。换列、建卡、评论与交付按 [Multica 项目与任务协作 Skill](../../skills/collaboration/feipi-multica-manage-tasks/SKILL.md) 执行。

建卡前从工单协作 Skill 根读 `templates/task.md`，按已知内容拟定 Description 后调用该 Skill「创建工单」。进入工程 Workflow 后，分析席维护当前任务约定，各席按所在步骤从同一 Skill 读本席的交接模板，用工单评论发布结果。未产出的材料由对应产出席在可取回时交接，必需缺项写明负责人和恢复条件。

[按项目扫描 Backlog](backlog/README.md)提供默认关闭的配置样例、定时入口和只读记录。

[配置维护](maintenance/README.md) · [Agent 字段示例](maintenance/agent.example.jsonc)
