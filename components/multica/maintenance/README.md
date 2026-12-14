# Multica 工程配置维护

| 声明 | 用途 |
| --- | --- |
| `runtime/config/workspace-skills.json` | 要发布的工作区 Skill 及 Kit 源路径。 |
| `runtime/config/agents/` | 每个角色的 `agent.json` 记录本地版本和平台字段，`instructions.md` 是该角色发布到平台的完整指令，`skills.toml` 管 Skill。JSON 可选字段填 `null` 时沿用平台默认或现有值。 |
| `runtime/config/squads/engineering/` | `squad.json` 声明小队身份、版本、负责人、交接模式和成员职责。`instructions.md` 声明小队指令。 |
| `runtime/config/workflows/engineering.json` | Workflow 的稳定 `key`、显示名称、描述、`schema_version` 和步骤。发布时角色键解析为选中工作区的 Agent ID。 |

用 [agent.example.jsonc](agent.example.jsonc) 核对字段含义。发布命令使用 Python 3.11 或更新版本读取 TOML。工作区的原生字段定义随 [工单协作 Skill](../../../skills/collaboration/feipi-multica-manage-tasks/SKILL.md) 管理。

### 角色 Skill 配置

Agent 配置 v4 由四席各自显式读取独立入口，并共用 [Worker 规约](../../../skills/feitato/feitato-worker-contract/SKILL.md)。派工、换列和接力沿用原生 Workflow。工作区保留 [Feitato Mode](../../../skills/feitato/feitato-mode/SKILL.md) 供其他使用者及仓库维护专项。各席 `allowed` 只包含本席 Mode 和所需的通用工作 Skill，`forbidden` 禁用执行机可能继承的总 Mode 与其他三席的 Mode。参见 [能力迁移清单](feitato-mode-migration.md) 与 [Agent 与 Skill 关联图](feitato-agent-skill-map.html)。

| 工程席 | 入口 |
| --- | --- |
| 需求分析 | [feitato-mode-analyst](../../../skills/feitato/feitato-mode-analyst/SKILL.md) |
| 实现 | [feitato-mode-implementer](../../../skills/feitato/feitato-mode-implementer/SKILL.md) |
| 独立验证 | [feitato-mode-verifier](../../../skills/feitato/feitato-mode-verifier/SKILL.md) |
| 交付协调 | [feitato-mode-coordinator](../../../skills/feitato/feitato-mode-coordinator/SKILL.md) |

每个角色入口从本包完整读取命中的 Playbook。Playbook 在需要作出判断或执行动作时，用完整 Skill ID 调用本席已挂载的专项 Skill 和原则。核对新版本时，先检查实际只挂载本席入口，再核对打包的 Playbook、对应原则的可用性及 Run 中实际的文件读取。

- `allowed` 列出要直接挂载的工作区 Skill ID。发布时按这份列表同步原生挂载。同一个 ID 在一个角色内只能出现一次。
- `inherit_runtime_skills = true` 保留执行机上的通用 Skill。`forbidden` 枚举该角色需要禁用的本机 Skill ID。发布从 runtime 清单按完整 ID 匹配，用 Multica 原生接口按实际路径设置禁用，并启用不在当前禁用范围内的既有禁用项。`inherit_runtime_skills = false` 会禁用执行机清单中的全部本机 Skill。
- 仓库内的 `.agents/skills/` 由 Codex 从实际 checkout 发现，沿用项目自己的维护方式。TOML 的行尾注释用于评审，调用说明维护在对应 Skill 的 `SKILL.md`。

`./workbench multica apply --preview` 从同一套声明预览 Agent 配置版本、工作区挂载和本机 Skill 策略。实际本机禁用范围由部署时的 runtime 清单决定。

工作区 Skill 以本地和线上包各自的 `agents/openai.yaml` 中的 `version` 为准。版本一致直接跳过，线上版本较低或缺少版本时发布本地版本，线上版本较高时报告冲突。命令在本机 profile 中按工作区缓存已查到的线上版本，Skill ID 或更新时间变化时重新读取。Agent 继续按实际指令、配置和 Skill 挂载逐项比较。

运行 `./workbench multica apply` 更新一个已连接工作区的工程配置。命令按服务地址和 Workspace ID 合并工作区选项，每行显示工作区名称、Workspace ID 和关联的 CLI profile。取不到名称时显示「工作区名称未取得」和 Workspace ID。有多个工作区候选时按序号选择。

目标 runtime 必须由所选工作区连接的 daemon 报告，且属于该工作区、在线并为本地 Codex。候选按 runtime ID 去重。只有一个候选时直接使用，多个时按序号列出名称和完整 runtime ID，零候选时在查询本机 Skill 清单和写入配置前退出。取消工作区或 runtime 选择会终止发布。

Agent 按声明名称匹配，忽略大小写。每个同名 Agent 都须单独确认替换，默认取消。确认后按声明更新原 UUID，必要时调整 runtime 绑定，并在配置同步后恢复归档记录。取消的 Agent 保留现有配置。仅由已取消角色声明挂载的工作区 Skill 跳过同步，其他角色需要的 Skill 和独立登记的工作区 Skill 继续同步。引用已取消角色的 Squad 和 Workflow 跳过本轮同步。若所有角色都取消，本轮结束。工作区内有多个同名记录时，须先确定唯一的同名 Agent。

命令先检查默认 CLI profile，再按名称顺序检查其他 profile，使用第一个成功列出目标 runtime 的连接发布，并在回执中显示实际采用的 profile。发布需要该登录身份有权管理 Agent、Squad 和 Workflow。更新工作区 Workflow 会作用于已选择该 Workflow 的项目，新增项目通过原生 CLI 绑定。

Workflow 的 `key` 是持久身份，改显示名称时保留它。平台描述最后一行保存 `[workbench workflow key: kit-engineering]`，供发布脚本在选中的工作区找到并更新对应 UUID。迁移旧版时会识别原标准名称并补上标记。工作区尚无这条流程时首次创建，此后沿用回执中的 UUID。项目绑定使用该工作区的 UUID。

### Codex 插件配置

四个工程角色在各自的 `agent.json` 中用一条 Codex `-c plugins=…` 参数按完整插件 ID 管理整包能力，见[协调席示例](../runtime/config/agents/feitato-coordinator/agent.json)。Codex 0.171.0 需要 `_default.enabled=true` 才会采用显式的插件开关。当前关闭 `cloudflare@created-by-me-remote`，需要调整时在同一个 TOML 表里增删插件 ID。线上已发布过的自定义参数用 `[]` 清除。

### 工程 Squad

- 保留稳定的 `key`，用 `name` 管显示名称。默认 `id: null`，发布先按 key 查找，同一工作区唯一的无标记同名小队可接管并保留 UUID。首次部署到没有该小队的工作区时由平台分配 UUID。只有声明确实限定到特定小队时才填 `id`。key、名称或 UUID 冲突时停止发布。
- 平台描述末尾记录 key 和 `version`。改名、职责、成员或指令后递增版本。发布逐项核对实际配置，即使版本相同也会修正漂移。线上版本更高时停止。
- `leader` 与 `members` 使用 `runtime/config/agents/` 的角色目录名。发布先取得选中工作区的 Agent UUID，再同步小队负责人、成员和职责。成员名单以声明为准，移除声明外成员前会先切换负责人。已有「工程协作」小队接管后沿用原 UUID，既有小队归属由平台保留。
- 发布后用 `multica squad list` 找到回执中的 UUID，再用 `multica squad get <UUID> --output json` 和 `multica squad member list <UUID> --output json` 核对小队版本及成员。

运行 `python3 -m unittest discover -s components/multica/tests` 验证装配及交付契约。
