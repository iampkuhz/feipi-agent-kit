# Multica 工程配置

在运行本机 Multica daemon 的管理员终端执行 `./workbench multica apply`。命令发现当前工作区及本机在线的 Codex runtime，然后发布工程字段、工作区 Skill、Agent 与工程 Workflow。

项目首次使用这套工程流程时，用原生 `multica project workflow set <项目> "Feipi Agent Kit · 原生审查与交付"` 绑定。换列、建卡、评论与交付按 [Multica 项目与任务协作 Skill](../../skills/collaboration/feipi-multica-manage-tasks/SKILL.md) 执行。

建卡前从工单协作 Skill 根读 `templates/task.md`，按已知内容拟定 Description 后调用该 Skill「创建工单」。进入工程 Workflow 后，分析席维护当前任务约定，各席按所在步骤从同一 Skill 读本席的交接模板，用工单评论发布结果。未产出的材料由对应产出席在可取回时交接，必需缺项写明负责人和恢复条件。

[配置维护](maintenance/README.md) · [Agent 字段示例](maintenance/agent.example.jsonc)
