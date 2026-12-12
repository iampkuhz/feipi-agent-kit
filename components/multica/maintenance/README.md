# Multica 工程配置维护

| 声明 | 用途 |
| --- | --- |
| `runtime/config/workspace-skills.json` | 要发布的工作区 Skill 及 Kit 源路径。 |
| `runtime/config/agents/` | 角色的原生字段、工作区 Skill、能力范围和指令。可选字段填 `null` 时采用平台默认或现有值。 |
| `runtime/config/collaboration.md` | 四席共用的本轮身份、仓库定位和交接约定。 |
| `runtime/config/workflows/engineering.json` | 工程状态、处理角色及推进和退回条件。安装时角色键解析为当前工作区的 Agent ID。 |

用 [agent.example.jsonc](agent.example.jsonc) 核对字段含义。角色正式配置使用标准 JSON。工作区的原生字段定义随 [工单协作 Skill](../../../skills/collaboration/feipi-multica-manage-tasks/SKILL.md) 管理。

运行 `./workbench multica apply` 更新当前 daemon 上唯一工作区的工程配置。需要同一工作区内唯一在线的本地 Codex runtime，以及有权管理 Agent 和 Workflow 的登录身份。工程角色以声明中的 Kit 名称精确匹配。更新工作区 Workflow 会作用于已选择该 Workflow 的项目，新增项目通过原生 CLI 绑定。

运行 `python3 -m unittest discover -s components/multica/tests` 验证装配及交付契约。
