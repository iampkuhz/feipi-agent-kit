# Multica Cloud

从仓库根目录执行 `./workbench install mac`，Homebrew 会安装官方 `multica-ai/tap/multica`。把 Mac 接为执行机时，使用官方 CLI 登录并查看 daemon 状态。

```bash
multica setup cloud --profile cloud
multica daemon status --profile cloud
```

Multica Cloud 提供平台服务。Mac 上的 daemon 执行绑定到本机的任务，登录自启按需使用 `multica daemon autostart enable --profile cloud`。用 `type -a multica` 可以核对终端实际调用的版本。 [官方运行时说明](https://multica.ai/docs/daemon-runtimes)

## 在 runtime 上安装 Agent

每台机器在 Kit 根目录运行一次 `./multica-agents --setup`。它会把命令链接到 `~/.local/bin/`，后续可在任意目录直接运行。登录 Multica 后，用下方命令同步。

```bash
multica-agents
```

要让全局命令记住已登录的原生 CLI 和命名 profile，在 Kit 根目录显式选择一次。CLI 路径含空格时保留引号。

```bash
MULTICA_CLI_BIN="/path/to/native/multica" ./multica-agents --setup --profile cloud
multica-agents --preview
```

默认安装只建立命令链接。显式选择时，安装器先用所选 CLI 和 profile 读取工作区列表。读取成功后，在 `~/.local/state/multica/agent-install/` 保存 CLI 的绝对路径、选中的 profile 和服务地址的校验值。读取失败时保留已保存的选择。登录与凭据由原生 CLI 管理。CLI 消失、登录失效或服务地址改变时，先用原生 CLI 核对配置，再按上面的命令重新选择。

默认使用 CLI 当前的工作区，优先选本机注册的匹配 runtime。需要选择时，终端会列出候选及序号。也可像下方示例一样，输入网页工作区切换菜单里的名称，以及「Runtimes」页面上的机器名或 runtime 名。

```bash
multica-agents --workspace "我的工作区" --runtime "Poolab"
```

已登录的 AntMultica CLI 若提供相同的配置、工作区、runtime、Agent 和 Skill 命令，可共用这套安装入口和角色声明。单次调用显式指定 `MULTICA_CLI_BIN`、`--profile` 或 `MULTICA_SERVER_URL` 中任一项时，本次从显式参数和原生 CLI 默认值解析连接。切换平台时可像下方示例一样同时提供 CLI 和 profile。已有环境指定了 `MULTICA_SERVER_URL` 时，它优先于 CLI 配置中的服务地址。

```bash
MULTICA_CLI_BIN=/path/to/ant-multica multica-agents --profile ant --preview
```

命令从 [通用 Agent 声明](config/runtime-agents.json) 安装下列角色。同一 workspace 中的 Session Browser、LexiFlow 等工程项目可以选择同一组 Agent。`provider` 指执行工具类型，当前为 Codex。新角色使用绑定 runtime 的默认模型和推理档位。已有角色的模型和推理档位在声明省略对应字段时原样保留。

| Agent | 职责 | 对应 Feitato 路线 |
| --- | --- | --- |
| `Feitato Coordinator` | 登记目标，选路，协调派工、交接和获准后的放行 | Multi-phase plan、Autopilot、Shipping |
| `Feitato Analyst` | 澄清需求、补验收标准、搜集资料和核实事实 | Investigation、需求澄清、取证 |
| `Feitato Implementer` | 在任务指定的 checkout 实现、修复和自测，提交可复核证据 | Feature、Bug fix、Refactoring |
| `Feitato Verifier` | 独立审查需求、设计或代码，按指定操作面和候选复跑验收 | 独立审查、Verify claim、Shipping 核验 |

同一工作区的第二个 runtime 可以用 `--name-prefix` 安装独立的一组角色。安装器在原名称前加上前缀和一个空格，例如 `LexiFlow Feitato Implementer`。

```bash
multica-agents --workspace "我的工作区" --runtime "LexiFlow" --name-prefix "LexiFlow" --preview
multica-agents --workspace "我的工作区" --runtime "LexiFlow" --name-prefix "LexiFlow"
```

预览、安装和后续同步使用同一个前缀。已有同名 Agent 时，报错会给出 `--bind "KEY=带前缀的完整显示名称"`，例如 `--bind "feitato-coordinator=Env=QA Feitato Coordinator"`。同步前会校验 runtime 绑定。同名冲突、回执前缀不符或绑定名称不符时，安装器会先报错。原有默认组继续用省略前缀的命令同步。

Playbook 按任务选用，跨阶段的 Playbook 可调用不同角色。同一候选的独立验证交给未参与实现的 Agent 会话。每张 Issue 的交接简报传入目标项目、仓库、起点或候选、可改范围、验证入口和证据位置。项目资源登记仓库及起始 ref，项目规约决定验证方式、获准的 Git 远端和工单结束条件。简报可沿用 [任务和交接模板](TASK_TEMPLATE.md)。

Managed Git 项目可在 Multica 项目说明中固定 Feitato Mode 版本。各席从该项目绑定启动，在本轮检出内准备规则包。 [配置和验收](docs/managed-feitato.md)

`git pull` 后重跑即可按 Agent UUID 更新。既有 Multica 公有云安装记录原位沿用，原先安装的 `Codex Builder` 会按原 UUID 更新为 `Feitato Implementer`。跨版本接入其他服务的既有 Agent 时，可按其网页名称绑定，例如 `--bind "codex-builder=Codex Builder"`。希望只看变更时可加 `--preview`，使用命名登录 profile 时加 `--profile PROFILE`。

需要由 Git 管理某个 Agent 的 Workspace Skill 绑定时，在对应声明添加 `"workspace_skills": ["feipi-multica-manage-tasks"]`，其中列出的 Skill 须已存在于目标 workspace。列表会同步整套绑定，`[]` 会清空。省略该字段时沿用平台配置。Skill 正文及 runtime Skill 继承设置沿用各自的管理入口。

全局命令链接到当前 checkout，与 `workbench install` 和旧 `multica-ops` 发布入口独立。Agent 绑定按服务地址、工作区和 runtime 保存在 `~/.local/state/multica/agent-install/`。已经用旧入口管理的同一个 Agent，后续选定一个入口维护。

## 安装默认工程 Workflow

在 runtime 主机发布 `feipi-multica-manage-tasks` 完整 Skill，然后指定 Workflow 名称和要接入的项目。共享 Agent 指令会调用本 Skill 的建卡模板和操作规约。

```bash
./workbench install skills --agent codex --skill feipi-multica-manage-tasks
multica-agents --workflow "工程交付" --project <项目UUID>
```

工作区和 runtime 仍用现有选择参数。加 `--preview` 可看看这次将写入哪里。省略 `--project` 时只安装 Workflow；使用项目专用名称可独立修改该项目的流程。

`config/engineering-workflow.json` 描述状态、接收角色、步骤指令和返修去向。安装时以实际 Agent ID 替换角色键，调用原生 `multica workflow create/update --steps-file`；指定项目时再调用 `multica project workflow set`。每步以原生 CLI 的退出码为准，失败当场停止。安装后的工单通过条件见 [工单与跨 Run 交接](TASK_TEMPLATE.md)。

## 仓库维护的配置

- `config/runtime-agents.json` 和 `config/instructions/engineering/` 维护 `multica-agents` 同步的通用角色及指令。
- `config/agents.json` 维护旧 `multica-ops` 的受管部署声明及项目资源。
- 可选的 `config/machine.example.json` 提供 Cloud 机器绑定示例。使用 `~/.config/feipi-multica/machine.json` 保存准确的 Cloud 工作区、daemon、runtime 和项目 UUID。本机登录态由官方 CLI 管理。
- 任务操作走官方 `multica` 或 Web。需要本机操作回执时可选用 `multica-work`。配置差异和运行验收见 [操作手册](docs/adaptation-runbook.md)，任务协作见 [Skill 操作参考](../../skills/collaboration/feipi-multica-manage-tasks/references/operations.md)。
- 可选的本机工具通过 `python3 scripts/install-runtime.py` 发布到 `~/.local/share/multica/ops`。只用官方 CLI 的机器可以直接通过 Cloud 管理任务。

## 实机验收记录

实机验收记录保存在本机 `VALIDATION.md`，由 Git 忽略。退役自建服务的数据库卷和附件卷属于私有数据。可重复执行的验收步骤见 [操作手册](docs/adaptation-runbook.md#可重复验收)。
