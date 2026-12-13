# Multica 工程配置维护

| 声明 | 用途 |
| --- | --- |
| `runtime/config/workspace-skills.json` | 要发布的工作区 Skill 及 Kit 源路径。 |
| `runtime/config/agents/` | 每个角色的 `agent.json` 和 `instructions.md` 管原生字段与职责，`skills.toml` 管 Skill。JSON 可选字段填 `null` 时沿用平台默认或现有值。 |
| `runtime/config/collaboration.md` | 四席共用的本轮身份、仓库定位和交接约定。 |
| `runtime/config/squads/engineering/` | `squad.json` 声明小队身份、版本、负责人、交接模式和成员职责。`instructions.md` 声明小队指令。 |
| `runtime/config/workflows/engineering.json` | Workflow 的稳定 `key`、显示名称、描述、`schema_version` 和步骤。发布时角色键解析为选中工作区的 Agent ID。 |

用 [agent.example.jsonc](agent.example.jsonc) 核对字段含义。发布命令使用 Python 3.11 或更新版本读取 TOML。工作区的原生字段定义随 [工单协作 Skill](../../../skills/collaboration/feipi-multica-manage-tasks/SKILL.md) 管理。

### 角色 Skill 配置

- `[allowed]` 的键为要挂载的工作区 Skill ID，值为调用场景。发布时从同一张表生成原生挂载与角色指令。
- `[specialty]` 记录专项归属和触发条件。需要实际执行时，为获准的专项任务单独准备角色对应的 Skill 入口与直接依赖。四个日常工程 Agent 只挂载 `[allowed]`。
- `[forbidden]` 按原因列出明确禁止的 Skill。共享能力按角色显式登记。`inherit_runtime_skills = false` 时，按当前 runtime 的清单禁用本机 Skills，`disabled_runtime_skills` 用于追加平台 `root` 和相对 `key` 标识。

`./workbench multica apply --preview` 从同一套声明预览允许、专项和禁止名单。实际本机禁用范围由部署时的 runtime 清单决定。

工作区 Skill 以本地和线上包各自的 `agents/openai.yaml` 中的 `version` 为准。版本一致直接跳过，线上版本较低或缺少版本时发布本地版本，线上版本较高时报告冲突。命令在本机 profile 中按工作区缓存已查到的线上版本，Skill ID 或更新时间变化时重新读取。Agent 继续按实际指令、配置和 Skill 挂载逐项比较。

运行 `./workbench multica apply` 更新一个已连接工作区的工程配置。命令在发布前显示工作区名称（可查询时）、UUID 和 profile。本机连接多个工作区时需输入序号，取消或结束输入会取消本次发布。选中的连接须有唯一在线的本地 Codex runtime，以及有权管理 Agent、Squad 和 Workflow 的登录身份。工程角色以声明中的 Kit 名称精确匹配。更新工作区 Workflow 会作用于已选择该 Workflow 的项目，新增项目通过原生 CLI 绑定。

Workflow 的 `key` 是持久身份，改显示名称时保留它。平台描述最后一行保存 `[workbench workflow key: kit-engineering]`，供发布脚本在选中的工作区找到并更新对应 UUID。迁移旧版时会识别原标准名称并补上标记。工作区尚无这条流程时首次创建，此后沿用回执中的 UUID。项目绑定使用该工作区的 UUID。

### 工程 Squad

- 保留稳定的 `key`，用 `name` 管显示名称。默认 `id: null`，发布先按 key 查找，同一工作区唯一的无标记同名小队可接管并保留 UUID。首次部署到没有该小队的工作区时由平台分配 UUID。只有声明确实限定到特定小队时才填 `id`。key、名称或 UUID 冲突时停止发布。
- 平台描述末尾记录 key 和 `version`。改名、职责、成员或指令后递增版本。发布逐项核对实际配置，即使版本相同也会修正漂移。线上版本更高时停止。
- `leader` 与 `members` 使用 `runtime/config/agents/` 的角色目录名。发布先取得选中工作区的 Agent UUID，再同步小队负责人、成员和职责。成员名单以声明为准，移除声明外成员前会先切换负责人。已有「工程协作」小队接管后沿用原 UUID，既有小队归属由平台保留。
- 发布后用 `multica squad list` 找到回执中的 UUID，再用 `multica squad get <UUID> --output json` 和 `multica squad member list <UUID> --output json` 核对小队版本及成员。

运行 `python3 -m unittest discover -s components/multica/tests` 验证装配及交付契约。
