# Multica 工程配置维护

| 声明 | 用途 |
| --- | --- |
| `runtime/config/workspace-skills.json` | 要发布的工作区 Skill 及 Kit 源路径。 |
| `runtime/config/agents/` | 每个角色的 `agent.json` 记录本地版本和平台字段，`instructions.md` 是该角色发布到平台的完整指令，`skills.toml` 管 Skill。JSON 可选字段填 `null` 时沿用平台默认或现有值。 |
| `runtime/config/squads/engineering/` | `squad.json` 声明小队身份、版本、负责人、交接模式和成员职责。`instructions.md` 声明小队指令。 |
| `runtime/config/workflows/engineering.json` | Workflow 的稳定 `key`、显示名称、描述、发布 `version`、声明格式 `schema_version` 和步骤。发布时角色键解析为选中工作区的 Agent ID。 |

用 [agent.example.jsonc](agent.example.jsonc) 核对字段含义。发布命令使用 Python 3.11 或更新版本读取 TOML。工作区的原生字段定义随 [工单协作 Skill](../../../skills/collaboration/feipi-multica-operations/SKILL.md) 管理。

### 项目角色与维护流程

`runtime/config/project-roles/roles.json` 管两个角色和版本。`common.md` 提供工作区工单入口和共同边界，角色同名文件补充各自的执行要求。模板、工作区和本机项目约束分开维护。修改角色模板后递增受影响的角色版本，使用 `./workbench multica projects` 预览。每个实例按角色键与项目 UUID 联合登记，私有配置中的 `policy` 是项目专属约束，`original`、`installed` 和身份指纹用于比对与恢复，不能随意改写。工作目录与提示词本身不能提供权限隔离。

`runtime/config/workflows/maintenance.json` 只接受七步维护流程，只有 Todo 允许无 ID 的 `project_lead`。共享内容发生变化时常规项目替换会停止，须按全局变更独立复核。先核查在用和归档引用、权限、等待、触发窗口、实际 Skill 文件与原项目规则，再运行项目命令。每个项目先确认旧流程、原负责人、资源和挂载，再用原生 dry-run 确认零迁移，双挂新旧技能、核对指令后移除旧挂载。核对工单状态与指派、实际加载和后续首个授权任务的接手证据。恢复不撤销已发生的 Run。

本机仓库采用独立 `<项目标识>/repo` 和 `in_place`。运维项目须指向 Kit 主干并具备独立复核规则。运行时、权限、环境、被禁用技能和原工作流不由此入口重建。换机时先按平台约定独立登录，另行核验绑定和恢复记录，不复制运行时身份。

### 角色 Skill 配置

Agent 配置 v6 由四席各自显式读取独立入口，并共用 [Worker 规约](../../../skills/feitato/feitato-worker-contract/SKILL.md)。派工、换列和接力沿用原生 Workflow。工作区保留 [Feitato Mode](../../../skills/feitato/feitato-mode/SKILL.md) 供其他使用者及仓库维护专项。各席 `allowed` 只包含本席 Mode 和所需的通用工作 Skill，`forbidden` 禁用执行机可能继承的总 Mode 与其他三席的 Mode。参见 [能力迁移清单](feitato-mode-migration.md) 与 [Agent 与 Skill 关联图](feitato-agent-skill-map.html)。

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

工作区 Skill 以本地和线上包各自的 `agents/openai.yaml` 中的 `version` 为准。版本一致或线上版本较高时跳过，线上版本较低或缺少版本时可发布仓库版本。命令在本机 profile 中按工作区缓存已查到的线上版本，Skill ID 或更新时间变化时重新读取。

运行 `./workbench multica apply` 更新一个已连接工作区的工程配置。命令按服务地址和 Workspace ID 合并工作区选项，每行显示工作区名称、Workspace ID 和关联的 CLI profile。取不到名称时显示「工作区名称未取得」和 Workspace ID。有多个工作区候选时按序号选择。

新建和显式换绑的目标 Runtime 由所选工作区已连接的 daemon 报告，候选限定为在线的本地 Codex，按 UUID 去重。新建 Agent 共用一个目标，每个换绑 Agent 单独选择。只有一项候选时直接使用，多项时按名称和序号选择。命令使用目标 Runtime 对应的 CLI profile 写入 Agent 和本机 Skill 策略。普通 Agent 升级继续按其现有绑定读取本机 Skill 清单。

Agent 平台描述的尾行记录 Kit 角色键与已发布版本。旧记录可以用声明名称匹配，比较时忽略大小写。计划会列出同名旧对象，手动选择后按原 UUID 登记。Agent 的发布版本在配置、工作区挂载和本机 Skill 策略同步完成后登记。只选切换 Runtime 时，命令按对应角色版本同步目标机的本机 Skill 策略；已有版本需能和仓库角色声明对应，或者与本次升级一同选择。

Workflow 的 `key` 是持久身份。平台描述尾部记录发布版本和 key，升级沿用对应 UUID。旧 Workflow 可用已有 key 或原标准名称登记第一个发布版本。修改步骤、接手人或说明后递增 `version`。已选择该 Workflow 的项目会使用更新后的流程，新增项目通过原生 CLI 绑定。

### Codex 插件配置

四个工程角色在各自的 `agent.json` 中用一条 Codex `-c plugins=…` 参数按完整插件 ID 管理整包能力，见[协调席示例](../runtime/config/agents/feitato-coordinator/agent.json)。Codex 0.171.0 需要 `_default.enabled=true` 才会采用显式的插件开关。当前关闭 `cloudflare@created-by-me-remote`，需要调整时在同一个 TOML 表里增删插件 ID。线上已发布过的自定义参数用 `[]` 清除。

### 工程 Squad

- 保留稳定的 `key`，用 `name` 管显示名称。默认 `id: null`，发布先按 key 查找，同一工作区唯一的无标记同名小队可接管并保留 UUID。首次部署到没有该小队的工作区时由平台分配 UUID。只有声明确实限定到特定小队时才填 `id`。key、名称或 UUID 冲突时停止发布。
- 平台描述末尾记录 key 和 `version`。改名、职责、成员或指令后递增版本。同版和线上较新的 Squad 会跳过，其他已选对象仍可发布。
- `leader` 与 `members` 使用 `runtime/config/agents/` 的角色目录名。发布先取得选中工作区的 Agent UUID，再同步小队负责人、成员和职责。成员名单以声明为准，移除声明外成员前会先切换负责人。已有「工程协作」小队接管后沿用原 UUID，既有小队归属由平台保留。
- 发布后用 `multica squad list --output json` 按回执名称查询 UUID，再用 `multica squad get <UUID> --output json` 和 `multica squad member list <UUID> --output json` 核对小队版本及成员。

运行 `python3 -m unittest discover -s components/multica/tests` 验证装配及交付契约。
