# Multica 工程配置维护

日常盘点和升级见[两个发布命令](../README.md)。本目录的 `operate.py` 供原任务接续、按授权恢复和设备维护使用，须在 Kit 根目录用 Python 3.11 及以上版本执行。原任务身份、发布审批、互斥和回执核对仍然适用。日常发布无需调用该程序。

| 声明 | 用途 |
| --- | --- |
| `runtime/config/workspace-skills.json` | 要发布的工作区 Skill 及 Kit 源路径。 |
| `runtime/config/agents/` | 每个角色的 `agent.json` 记录本地版本和平台字段，`instructions.md` 是该角色发布到平台的完整指令，`skills.toml` 管 Skill。JSON 可选字段填 `null` 时沿用平台默认或现有值。 |
| `runtime/config/squads/engineering/` | `squad.json` 声明小队身份、版本、负责人、交接模式和成员职责。`instructions.md` 声明小队指令。 |
| `runtime/config/workflows/engineering.json` | Workflow 的稳定 `key`、显示名称、描述、发布 `version`、声明格式 `schema_version` 和步骤。发布时角色键解析为选中工作区的 Agent ID。 |

用 [agent.example.jsonc](agent.example.jsonc) 核对字段含义。发布命令使用 Python 3.11 或更新版本读取 TOML。工作区的原生字段定义随 [工单协作 Skill](../../../skills/collaboration/feipi-multica-operations/SKILL.md) 管理。

### 共享维护员的项目环境

参见 [General 发布与验收](general.md)。共享角色私有且并发为 1。仓库、运维、日常和资讯复用同一流程。项目身份和受保护配置留在当前工作区，Kit 保存规则。

- **各项目维护自己的配置。** 用项目说明保存业务边界和特殊授权，用本项目仓规保存操作与测试要求。选择本机 daemon 唯一的 `local_directory` 资源，执行模式 `in_place`。固定 Git 副本为 `~/.local/share/multica/projects/<项目标识>/repo`。原生运行文件需要与 Git 隔离时，按[单项目切换](project-run.md#单项目切换)将资源目录设为同级的 `run`，保留原副本。origin 仓库名与标识相同，主干 main。首次准备前核对真实来源。旁边的 data、cache、tmp 目录属当前用户，权限 700。不要将真实数据、环境副本或原始材料放进 Kit。
- **本机按项目准备。** 运行 `python3 -IB components/multica/maintenance/operate.py entry "项目全名"`。只在 repo 的上一级安装私有入口，记录服务、工作区、项目和 daemon 标识及 Git 来源摘要。不保存负责人、工作流、凭据或原 Agent 环境。换机或更换资源时先核实新绑定和旧入口归属，保留原件供回退。确认后移走旧入口并在新位置重新准备。
- **每次按任务核对。** 入口只用任务注入的绝对路径 MULTICA_CLI_PATH，不依赖登录 shell 的 PATH。在副本根执行 `python3 -I ../project-run 工单号` 检查任务、指派、项目、负责人、资源与仓库，查看本项目说明。业务命令在工单号后直接追加，复杂命令可传 `sh -c '…'`。子进程才获得 FEIPI_PROJECT_KEY、FEIPI_PROJECT_REPO、FEIPI_DATA_DIR、FEIPI_CACHE_DIR、FEIPI_TMP_ROOT 和缓存位置。仅用本项目数据，原件须明确授权。未通过入口执行的独立 shell 不继承这些值。共用执行机和路径检查不提供操作系统级访问隔离。
- **换卡前核对交付历史。** 工作区干净时仍可能有前卡的本地提交。按[推送与本地交付](project-history.md)核验实际目标、升级和回退。普通子命令的 Git 传输关闭。只有已授权的推送才能单独走受管入口。
- **按项目验收后再归档旧身份。** 检查已有任务、唤醒、自动化与流程引用。切换前在 Kit 根运行 `python3 components/multica/maintenance/retire.py 旧维护员UUID`，仅在本机保存原项目未完卡的状态和运行编号。保留清单原始修改时间。切换后在原项目新建一张仅验证路由和环境的 Todo，建卡和执行均须晚于清单，核实唯一运行、结果、无业务副作用和实际终态。逐项核对全部迁移后，在 Kit 根执行 `python3 components/multica/maintenance/retire.py 旧维护员UUID 验收工单号`。仅支持原 v1 专属维护员，需原本机快照。确认后工具复核接手和引用，归档并读回。外部系统、其他用户的聊天定时唤醒和其他项目的非指派文本引用需另核。保留终态工单及无项目使用的历史流程。
- **有异常就停批。** 原状态未变化时，可在平台恢复已归档身份，按迁移前记录手动改回负责人和流程、还原变动的项目说明，静默恢复相关未结束工单的指派及正文。先核对最新修订、在途运行和已有引用。不要用旧快照覆盖别人的新修改。回退不撤销已有运行。不再使用的本机入口先核对版本、归属和无使用者再移走。
- **运维入口独立保留。** `runtime/config/project-roles/` 仅保留运维模板。工作区本机私有的 `kit-projects-<工作区>.json` 保留保护字段、原始和已安装状态。旧业务登记仅作迁移复核和恢复参考。运维配置变更按全局审查流程单独办理。

按运行上下文解析业务环境的设计参考 [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/context/)，仓规加载参考 [Codex AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md)。Multica 使用[流程的项目负责人](https://multica.ai/docs/workflows)动态派发，Kit 在任务入口核对实际资源。

### 同机写入互斥与恢复

**换卡前先确认未交付改动。** 同机锁只覆盖单次命令。固定副本里的索引和工作区会跨命令保留。诊断、原卡续做、中断核对与逐项目升级见[固定副本换卡](project-run.md)。

- **在不同副本工作。** 独立仓库和各自的 data、cache、tmp 可以同时执行。把一个不可分割的操作放在同一次 `project-run` 中。入口按目录对象非阻塞加锁，遇到同一写域直接拒绝，不排队、续租或重派。先查原任务的实际写入，再决定是否仍有工作。多个命令之间的整卡互斥仍依赖平台。
- **慢查询期间继续检查。** 入口以 0.25 秒为本地轮询间隔，核对当前任务和目录。每 15 秒发起一次平台归属复核。按 [Python 子进程的超时语义](https://docs.python.org/3/library/subprocess.html#subprocess.Popen.communicate)分段等待同一次 CLI 或 Git 查询，各次查询总期限仍为 30 秒。即使查询卡住，发现本地任务失效也会停止本轮命令组。轮询间隔不保证实时响应，也不能消除远端变更传到本机之前的时间差。
- **中断后核对进程组。** 入口在放行命令前把独立进程组号写入项目私有的 `.project-run.pgid`。监督进程异常退出后，下一次执行仍检查同组残留进程。组已消失才清除旧记录。损坏、权限异常或组号重用时先核对，禁止凭记录杀进程或删锁抢占。
- **保留单席。** [Codex 工作树](https://developers.openai.com/codex/app/worktrees/)支持分离工作副本，Git 元数据及外部数据仍可能共享。[Multica v0.15.0 的服务端领取](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/service/task.go#L3935-L4014)分别核对 Agent 和 Runtime。[本机目录锁](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/daemon/daemon.go#L6823-L6920)不覆盖其他 daemon、独立工作树和豁免的聊天。实际 Cloud 构建与历史限额要另查。共享维护员的声明缺省为 1，现场超出声明只报差异。项目核对分别显示执行机、权限、并发和操作包问题。只差版本时核实发布回执，不换绑。
- **限定适用环境。** 仅限 macOS 或 Linux 的同机本地目录、遵守入口的前台命令。使用 [flock](https://docs.python.org/3/library/fcntl.html#fcntl.flock) 和独立进程组。绕开入口、主动脱离进程组、跨设备共享存储、目录被外部整体替换及两次检查间的写入不受完整保护。禁止以此提高在线限额。保留平台原生队列，独立仓库复用已有身份，不另建调度服务。
- **安装及退回。** 对照前后候选运行 `python3 -m unittest discover -s components/multica/tests -p 'test_project*.py'`。独立复核后，确认无在途、残留进程或待触发写入，保留旧入口和摘要。按项目逐一用 `python3 -IB components/multica/maintenance/operate.py entry "项目全名"` 确认，复查入口内容与三方版本。若出现并写、错误放行或归属漂移，停批。仍为空闲且入口匹配本次摘要时，按上一已验 Kit 随附的安装说明恢复并复核。保留冲突现场。

### 角色 Skill 配置

参照 [OpenAI Agents SDK 的工具执行前后检查](https://openai.github.io/openai-agents-python/guardrails/)，发布前核对计划，写完版本标记后再从 Agent 列表核对本次发布的角色、执行机、并发约束及实际 Skill。绑定 ID、数量和启用状态须与计划完全相符。末次读回发现禁用或解绑时停止并核对已发生的写入，不补写、不自动回滚。结果检查无法阻止已发生的副作用。

工程 Agent 配置 由四席各自显式读取独立入口，并共用 [Worker 规约](../../../skills/feitato/feitato-worker-contract/SKILL.md)。派工、换列和接力沿用原生 Workflow。工作区保留 [Feitato Mode](../../../skills/feitato/feitato-mode/SKILL.md) 供其他使用者及仓库维护专项。各席 `allowed` 只包含本席 Mode 和所需的通用工作 Skill，`forbidden` 禁用执行机可能继承的总 Mode 与其他三席的 Mode。参见 [能力迁移清单](feitato-mode-migration.md) 与 [Agent 与 Skill 关联图](feitato-agent-skill-map.html)。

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

在用项目升级统一运行一次 `./workbench multica apply`，自动执行[发布验收](../README.md#生产发布验收)。以下交互操作只用于首次装配和单项维护。

按角色查阅 `runtime/config/agents/` 中的配置版本、挂载和本机 Skill 策略。实际本机禁用范围由部署时的 runtime 清单决定。

工作区 Skill 以本地和线上包各自的 `agents/openai.yaml` 中的 `version` 为准。普通包版本一致或线上版本较高时跳过，线上版本较低或缺少版本时可发布仓库版本。命令在本机 profile 中按工作区缓存已查到的线上版本，Skill ID 或更新时间变化时重新读取。

[需求定义包](../../../skills/collaboration/feipi-requirements-define-scope/maintenance/README.md)每次预览发布计划都读回全文。请在已验的完整 Kit 主干上运行 `./workbench multica apply` 并选 2。低版本仅当线上实包与当前检出沿第一父提交首次引入该版本时的实包一致才可升级。两端使用当前打包规则。历史不全、缺版本、原对象变化或多出附件都须停查。Git 来源不能证明实际发布身份，仍须核实原 ID、创建人权限和需求管理员的启用状态。仅选该包，取消其他选择，核实预览再确认。发布后按原 ID 核实内容、挂载及同版跳过。

按 [LangGraph 重放指引](https://docs.langchain.com/oss/python/langgraph/interrupts#side-effects-called-before-interrupt-must-be-idempotent)避免在恢复时重复写入。确认升级后，在批次首次列包前保存原 ID。单独留存的 ID 只约束对象，重新预览仍须取回同一对象的完整内容。导入结果不明时沿用[工作区发布回执](../README.md#核对工作区-skill-和查回导入)查回原包，禁止重发。若需恢复旧行为，确认无并发写、无新增依赖且对象仍为本轮版本，在主干以更高版本恢复已验正文，重新复核并单包升级。保留冲突现场，禁止直接降版覆盖。

平台操作包还要核对文件清单。[Multica 的同名导入说明](https://multica.ai/docs/skills)和 CLI 0.15.0 的 `skill import --on-conflict overwrite` 允许同名覆盖，不会替发布方合并分支。只能从已合入且复核通过的主干发布。相同版本号和文件数都不能证明内容一致。管理终端运行 `./workbench multica apply` 并选 2，检查文件数、差异数及前后摘要，预演时在确认前退出。组件选装拦截同版差异。全量升级按原发布回执核对来源，线上有本地缺少的文件时停止。每次写前重取双方清单，导入后逐包读回全文核对。回读不符时已有写入，停批并比对私有前态，无竞争且可安全恢复时再回退。清单不能证明同路径修改的来源，也不能替代独立复核、排他窗口及迁移时的[等待接管核对](reassessment.md)。

运行 `./workbench multica apply`，选 2 更新一个已连接工作区的工程配置。命令按服务地址和 Workspace ID 合并工作区选项，每行显示工作区名称、Workspace ID 和关联的 CLI profile。取不到名称时显示「工作区名称未取得」和 Workspace ID。有多个工作区候选时按序号选择。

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
