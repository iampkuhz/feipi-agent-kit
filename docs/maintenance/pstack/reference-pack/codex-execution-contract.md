# Feitato 的 Codex 执行契约

本页补充同目录的宿主映射。Kit 的任务和授权以已加载的 Feitato Mode、Worker 和所选路线为准。每次采用宿主能力时，以当前接口和实际回执定可用范围。

## 装配与派工

- 从正式 registry 选精确项目级 ID，用 Workbench 实拷到 checkout 的 `.agents/skills/<ID>/SKILL.md`。App Server 派工前，以实际 cwd 查 `skills/list`，按登记名称、原位路径和启用状态匹配。解析后仍须是 checkout 内的原位普通文件，再按已冻结版本核入口摘要。装配变化后刷新发现并重核。条件不足时停在 `turn/start` 前。
- 结构化输入使用已核准的同一名称和路径。Codex 0.171.0 实测正文按路径加载。近名路径和发现列表里的外部链接目标可以被加载，缺路径也能结束回合。单 Skill 请求中的其他 `$ID` 仍可额外触发文件加载。请求前逐一核对实际调用范围，单入口试验只允许该 ID。同版实测中，CLI 和 App Server 的普通文本显式带 `$feitato-mode` 时，首个模型请求已含完整入口。结构化输入也通过正文比对。未点名的对照未加载完整入口。文件命令时序核对显式读取和选路，请求捕获核对回复前注入的内容。[Codex App Server 的 Skills 接口](https://learn.chatgpt.com/docs/app-server#skills)
- 派工简报沿 Mode「派工与回接」，以实际 Worker 绝对路径首读。核对角色第一条文件读取和随后加载的入口及指定路线。缺首读文件时，回准确路径和缺项，暂停随后依赖动作。模型完成回合后，仍按 Worker 回执区分成功、部分完成和受阻。
- 依实际任务在父回合绑定 cwd、操作审批、可读资料及可写根。MultiAgentV2 子 Agent 继承父回合权限。macOS Codex 0.171.0 实测角色文件声明 `sandbox_mode="read-only"`，子会话在可写父回合中仍读取了未分配样本并创建哨兵。需要独立只读核验时，改由获准的受限根会话派工。具名文件权限可拒绝指定路径及其符号链接；在所选执行入口用允许读、拒绝读和拒绝写实测，外部工具另核权限。[Codex 子 Agent 配置](https://learn.chatgpt.com/docs/agent-configuration/subagents)
- 需要项目专用角色时核对实际项目、信任和角色注册。夹具经历 `unknown agent_type` 后，在受限根会话显式绑定 `agents.<role>.config_file` 和本测试 checkout 的信任后，专用角色首读同版 Worker，并成功读取获准样本。子会话在负例探针前停住，路径、别名和写入的宿主拒绝证据来自同版直接沙箱命令。缺准确角色时按原授权停在相应核验前。
- 长轨迹约简给子 Agent 精简简报、允许的文件和定位方式。MultiAgentV2 若省略 `fork_turns` 会继承完整历史。需要隔离父会话上下文时显式设 `fork_turns: "none"`，同版 Worker 仍是首读。macOS App Server 临时线程默认派工遇 `no rollout found`；显式无继承后，新子会话首读同版 Worker，只从获准长轨迹回交实际检查点与行号。[Codex 0.171.0 派工实现](https://github.com/openai/codex/blob/rust-v0.171.0/codex-rs/core/src/tools/handlers/multi_agents_v2/spawn.rs#L205-L237)

## Kit 档位和实际权限

Workbench 核对两个受管档位。Codex CLI 0.171.0 实测 `feipi-review` 在空白项目和沿用 Kit 项目默认配置的夹具中均启动为 `read-only`，模型在调用写入前停止。`feipi-develop` 启动为 `workspace-write` 并成功写入自有夹具。三案均显式传入 `approval=never`。

同版 App Server 实测拒绝 `--profile`，测试项目沿宿主默认配置启动为 `danger-full-access`。通过 App Server 派工时，在实际请求中绑定沙箱策略和授权范围，再核对 Worker 的读写行为。

## 交互 CLI 与 TUI

第六批已分别发布 `$feitato-control-cli` 和 `$feitato-control-ui`。需要网页操作时，按 [Playwright MCP 项目入口](../../../../tools/browser/playwright-mcp/README.md) 在本轮启用并核对工具。依赖 Feitato Mode 自动选路时，先核调用方实际使用的新 ID。正式发布的两个入口可独立调用。

按 `$feitato-control-cli` 绑定目标进程、版本、cwd 和所属 PTY。Codex CLI 0.171.0 的 Linux arm64 实例经独立 tmux 终端完成一次提交，终端从 110×28 缩到 82×20 后继续响应。Esc 实际中断了等待中的回合，下一条输入正常返回，`/quit` 以 0 退出。模型回包来自容器环回服务。首试连发文本和 Enter 时仍停在输入框，分开粘贴、核对输入和发送 Enter 后走通。无 PTY 的同一命令报错，验收保留在该入口的停点。[Codex CLI 交互命令](https://learn.chatgpt.com/docs/developer-commands?surface=cli)

## 可核的 Forge 首查与恢复边界

- `check` 的单次快照使用已核 GitHub CLI 选项 `--status-only --max-query-errors 1`。一次快照可能含 PR 查询、评审线程和检查汇总。缺可读 checks 时报告状态查询阻断，保留实际 PR 与 head 的只读来源。该选项约束查询失败次数，命令本身的传输超时需由实际宿主另核。 `drive` 的重试仍由 PR State 决定。 [开放 PR 正例](https://github.com/cursor/plugins/pull/1440) · [缺 checks 对照](https://github.com/cursor/plugins/pull/1439)
- 持续跟盯的实测见公开 PR #50078。同一 head/base 下，实际 watcher 从 `WAITING` 转为评审线程 `BLOCKER`。本机桥接读取真实终态，回读 PR 后按已绑定线程发起一个新回合。错目标、head 变化和重复结果留在放行前。这个样本以只读轮询取得事件。账户级 `gh event listen` 仍须实际订阅授权和正式目标。[公开跟盯样本](https://github.com/oven-sh/bun/pull/50078)
- Codex 0.171.0 的 `sqlite_home` 只定位 SQLite 状态库，线程 rollout 的日期目录由实际 Codex home 决定。持久跨进程接续需确认两端的隔离保存位置和同一归属 ID。Linux 断网容器中已实测退出旧进程、启动新进程并从容器独立存储恢复。模型由本地固定回包提供。 [配置字段](https://developers.openai.com/codex/config-reference) · [固定版本 rollout 路径](https://github.com/openai/codex/blob/295eca93394bb83a6ec8e0841033f3997f97fcbd/codex-rs/rollout/src/recorder.rs#L1704-L1721)

## 继续与回执

- 保留实际线程 ID、执行者、最近一轮、下一动作及证据。显式继续以前一回合的实际状态为准。App-server 的 `turn/start` 针对现有线程送入新回合；`turnTrigger` 记录触发来源。仓库中计划无人值守时，另按 Autonomous run 核实真实事件或心跳能唤醒同一任务并能停止。缺该项时，在当前活跃会话有界推进。本机临时线程实测旧回合可用实际 thread 和 turn ID 停到 `interrupted`，未知线程拒绝，同线程新回合保留前轮标记。这个回执覆盖显式停止与续跑。Linux 另用文件事件触发接续回合，验证目标匹配、事件类型、去重和停止后无新回合。选择正式自动化前仍需验其真实来源、实际目标和停止通道。
- 普通回顾按 Recall 本身处理。用户明确要求接手一个指定旧会话时，由 Recall 调用当前项目精确的 `$feitato-mode`，从「接续旧任务」进入 Session Pickup。缺已安装入口时报告实际缺项并暂停接手。
- 在查询会话前，用本轮授权和已核回执或索引匹配任务、线程及项目。原生 `thread/read` 的 `includeTurns: false` 和桌面连接器的同名选项都可能返回会话预览。只获准核身份时，使用不返回内容的已获准回执或索引。获准读取历史且需要某一轮时，先核线程与工作区；原生 `thread/turns/list` 用 `itemsView: "notLoaded"` 逐页核目标回合，再按精确线程和回合调用 `thread/items/list`。桌面 `read_thread` 的分页也可能带消息正文，`maxOutputCharsPerItem: 0` 仍须按正文读取授权。先单独核索引，再访问已获准的目标回合。不要在同一次读取中打开索引和待核历史。任务、线程、工作区或回合失配时，停下依赖该历史的动作。跨进程接续核已授权的持久线程。临时线程无法取历史时，沿本轮授权复用已录事件或短回执。[Codex App Server](https://learn.chatgpt.com/docs/app-server)
- 主会话只获准收取长轨迹回执时，由调用方为主会话与核验者各开一个权限可验证的根会话。在传入历史前，主会话限制正文和别名读取；核验者只取得获准材料，以同版 Worker 首读，交任务、出处摘要、检查点行号和下一动作。先核来源与当前授权，再传递短回执。macOS App Server 0.171.0 实测，主会话读取原路径及符号链接均被拒绝，核验者可读取指定轨迹、不能读取另一份夹具，两边都不能写入。主会话从 203 字节回执确认恢复点，接收回合零工具调用。此结果绑定指定文件上的权限和独立根会话；桌面普通接手仍按其实际宿主权限取证。
- GraphQL 回退按首查固定的 head 核每页。页间 head 变更时重查，再判断对应检查；已有旧绿仍需核新 head。按实际 CLI 回放核过稳定分页、首屏或后续页换 head，以及旧绿到新 head 自己转绿的路径。当前修复候选与第 5 批 watcher 文件相交，保持独立。
- PR 路线从同版 Skill 根读 `references/pr-state.md`。绑定仓库、forge、PR 和实际 head/base。缺 authorization 或回读条件时停在对应动作前。真实创建、发帖、推送或合入须同时有实际 forge、权限和状态回读。确认已合入时检查目标 PR 的终态、实际合入提交及目标分支是否包含它。公开样本已对照 GitHub 合入时间线与当前 main，Kit 自身 PR 的状态变化仍须实测。[公开合入样本](https://github.com/cursor/plugins/pull/1433)
