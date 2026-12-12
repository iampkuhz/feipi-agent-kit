# Multica 工程配置维护

| 声明 | 用途 |
| --- | --- |
| `runtime/config/workspace-skills.json` | 要发布的工作区 Skill 及 Kit 源路径。 |
| `runtime/config/agents/` | 每个角色的 `agent.json` 和 `instructions.md` 管原生字段与职责，`skills.toml` 管 Skill。JSON 可选字段填 `null` 时沿用平台默认或现有值。 |
| `runtime/config/collaboration.md` | 四席共用的本轮身份、仓库定位和交接约定。 |
| `runtime/config/workflows/engineering.json` | 工程状态、处理角色及推进和退回条件。安装时角色键解析为当前工作区的 Agent ID。 |

用 [agent.example.jsonc](agent.example.jsonc) 核对字段含义。发布命令使用 Python 3.11 或更新版本读取 TOML。工作区的原生字段定义随 [工单协作 Skill](../../../skills/collaboration/feipi-multica-manage-tasks/SKILL.md) 管理。

### 角色 Skill 配置

- `[allowed]` 的键为要挂载的工作区 Skill ID，值为调用场景。发布时从同一张表生成原生挂载与角色指令。
- `[specialty]` 记录专项归属和触发条件。需要实际执行时，为获准的专项任务单独准备角色对应的 Skill 入口与直接依赖。四个日常工程 Agent 只挂载 `[allowed]`。
- `[forbidden]` 按原因列出明确禁止的 Skill。共享能力按角色显式登记。`inherit_runtime_skills = false` 时，按当前 runtime 的清单禁用本机 Skills，`disabled_runtime_skills` 用于追加平台 `root` 和相对 `key` 标识。

`./workbench multica apply --preview` 从同一套声明预览允许、专项和禁止名单。实际本机禁用范围由部署时的 runtime 清单决定。

运行 `./workbench multica apply` 更新当前 daemon 上唯一工作区的工程配置。需要同一工作区内唯一在线的本地 Codex runtime，以及有权管理 Agent 和 Workflow 的登录身份。工程角色以声明中的 Kit 名称精确匹配。更新工作区 Workflow 会作用于已选择该 Workflow 的项目，新增项目通过原生 CLI 绑定。

运行 `python3 -m unittest discover -s components/multica/tests` 验证装配及交付契约。
