# 跨文件、跨 Skill 术语速查

按英文原词、中文别名或 Skill ID 查本页。迁移时先核原句和实际消费者，再把会改变选路、工具、证据或授权的术语留在执行处。专业词首次出现可加短中文释义。命令、字段、Skill ID 和固定回执保留实际拼写。普通描述、隐喻和历史别名可留在索引，正文写出动作。

维护时先按原词、别名和对象类型查重。已有词条补来源、适用范围或别名。同名不同对象分开记。跨项目稳定用法放本页。项目专用的版本、许可、迁移状态和待接通计划放项目维护记录。每条新增或改义至少给一处可核对的源码位置。引用来源有变化时复核实际消费者。

## 运行时、Trace 与性能

| 原词或别名 | 建议写法和选用判据 |
| --- | --- |
| `Runtime forensics`、live process、live signal | **Runtime forensics（运行时取证）** 针对正在运行的异常实例取得现场信号。已有工件只需分析时走 Trace forensics。 |
| `Trace forensics`、existing artifact、recorded trace | **Trace forensics（已有轨迹诊断）** 读取已保存的 profile、trace 或快照。确需复证现场且有授权时才转 Runtime forensics。 |
| matching surface、wrong-surface | **匹配的操作面（matching surface）** 指异常实际发生的 UI、IDE、CLI、TUI 或运行入口。驱动还要覆盖同一实例和所需信号。 |
| CPU profile、CPU profiling | **CPU profile** 是采样产物，**CPU profiling** 是采集动作。忙转用调用栈解释热路径；进程总 CPU 数值可作辅助观察。 |
| hot path、hot function | **热路径（hot path）** 是常执行或耗时占比高的调用路径。回执同时定位热函数和调用者。 |
| heap snapshot、leaked object | **heap snapshot（堆快照）** 是对象和引用的时点图。用它追踪疑似泄漏对象。 |
| retainer chain、GC root、retention path | **retainer chain（保留链）** 追踪对象经哪些强引用连到 **GC root（GC 根）**。总内存趋势单独记录。 |
| CDP trace、visual glitch、loop firing without input | **CDP trace** 是 Chrome DevTools Protocol 的事件轨迹。视觉异常核对无输入时的重复事件，区分调度循环与其视觉更新。 |
| instrumentation、instrument the live process | **instrumentation（运行时观测或插桩）** 按实际动作选译。为活进程加入临时观察点时同时标明授权、实例和恢复动作。 |
| CDP eval、`Runtime.evaluate` | **CDP eval** 是上游描述。Chromium CDP 执行处用真实方法名 `Runtime.evaluate`，并沿当前任务限定目标和许可。 |
| hotfix the live code without reloading | **免重载临时调整运行代码**。在 Runtime forensics 中用于对照和恢复。正式 `hotfix` 交给获准的修复流程。 |
| artifact、artifact path、reduce the artifact、smoking gun | **原始产物或工件**保留路径。**约简**留下可回查的证据。`smoking gun` 在本语境检索原词即可，正文写清热路径、保留链或重复触发等具体现象。 |
| mechanism、source location、symbol、allocates or schedules | **故障机制**由现场对照证实。**source location（源码位置）** 给文件、符号和实际分配、调度或触发行。 |
| cited diagnosis、Reply、throughput checkpoint | **带证据引用的诊断（cited diagnosis）**含信号、发现、机制证据、源码和产物路径。Runtime 与 Trace 的 `throughput checkpoint: n/a, read-only forensics` 保留为原样的一行。 |
| measurement harness、regression gate、baseline | **measurement harness（测量工件）**固定运行入口、输入及采样口径，记录计时、错误和实际完成量。**regression gate（回归门禁）**判定能否通过。**baseline（基线）**提供同口径比较。 |
| noise floor、bottleneck、limiting factor | **噪声下限**是当前工具和工作负载能与运行波动区分的最小差异。**瓶颈或限制因素**是限制当前指标的资源或代码路径，用 profile、计数器或相应实测定位。 |

固定来源为 pstack Git `41e400932eca14f289e7db717a70455256b6d388` 下 `pstack/skills/poteto-mode/playbooks/runtime-forensics.md` L3–L11、同目录 `trace-forensics.md`、`perf-issue.md`，以及 `hillclimb.md` L8 的测量工件和回归门禁。查仓内实际选路见 [Feiteto Mode](../../skills/feitato/feitato-mode/SKILL.md)，查上游身份与检索方法见 [pstack 上游术语与对象索引](../../skills/agent/skills/feipi-pstack-migrate-agent-skills-tmp/references/upstream-terminology.md)。

测量口径与报告见 [Benchmark 核验](../../skills/feitato/feitato-verify-benchmarks/SKILL.md)和 [解释数字的原则](../../skills/feitato/feitato-mode/references/principles/explain-the-number.md)。

## Skill、派工与证据

| 原词或别名 | 建议写法和选用判据 |
| --- | --- |
| Skill、`SKILL.md`、Playbook、Reference | **Skill** 有包根 `SKILL.md` 与宿主元数据。**Playbook** 是包内的执行路线。**Reference** 在相应动作处按需读取。跨 Skill 写准确 ID，包内执行引用写包根可达路径。 |
| control skill、`$control-ui`、`$control-cli` | 上游控制能力的分支总称。Kit 中 Web UI、IDE、Electron 用 [`$feitato-control-ui`](../../skills/feitato/feitato-control-ui/SKILL.md)，交互 CLI、TUI 用 [`$feitato-control-cli`](../../skills/feitato/feitato-control-cli/SKILL.md)。 |
| guard-the-context-window、`$principle-guard-the-context-window` | 上游简称与旧调用名。现从 Feitato Mode 原则索引读取相应参考。处理大工件时由获准角色约简，主会话留可追溯的发现。 |
| context window、fan-out、Subagents、subagent、reasoning level、main thread | **上下文窗口**是会话可用的上下文容量。**fan-out** 把可独立执行的工作分给多个角色。**subagent（子 Agent）**按授权范围工作并回交摘要和证据，按任务与宿主选 **reasoning level（推理级别）**。**main thread** 是负责当前任务的主会话。`Subagents` 也是上游 Poteto Mode 的章节名。 |
| 待接通候选 | 候选版本存在，实际宿主尚未完成安装或调用验证。分别核对 registry、Skill 正文和当前宿主。 |
| 同题竞案、cross-judge | 候选席共用同一任务和只读背景，各持独立写入位置。**cross-judge** 是独立只读评委。跨厂商或盲评有硬性要求时，分别核对实际模型归属和候选去标识结果。 |
| Bug fix、Perf、Perf issue | 在 Runtime forensics 的交接句中是两个包内路线。到 Feiteto Skill 根读取 `playbooks/bug-fix.md` 或 `playbooks/perf-issue.md`。 |
| candidate、verdict、independent verifier | **候选**绑定实际版本；**verdict**绑定候选与验证结果；**独立 verifier**持有自己运行取得的证据。 |

对象边界参照 [Skill 治理术语](../../skills/agent/skills/feipi-skill-govern/maintenance/terminology.md)、[Feiteto Mode 术语](../../skills/feitato/feitato-mode/maintenance/terminology.md)和 [pstack 上游术语与对象索引](../../skills/agent/skills/feipi-pstack-migrate-agent-skills-tmp/references/upstream-terminology.md)。

派工、入口和竞案的实际用法见 [上下文管理](../../skills/feitato/feitato-mode/references/principles/guard-the-context-window.md)、[Feitato 导航](../../skills/feitato/feitato-navigate-feitato/SKILL.md)、[Feature](../../skills/feitato/feitato-mode/playbooks/feature.md)和 [同题竞案](../../skills/feitato/feitato-compare-candidates/SKILL.md)。

## 验证与会话回顾

| 原词或别名 | 建议写法和选用判据 | 源码 |
| --- | --- | --- |
| feature map、Doctor | **功能地图**按真实用户入口列功能和可执行步骤。**Doctor** 在驱动前只读核查验证实例身份、状态及前置条件。 | [创建项目验证](../../skills/feitato/feitato-create-verification-skill/SKILL.md)、[维护项目验证](../../skills/feitato/feitato-maintain-verification-skill/SKILL.md) |
| 同步提交、同步点、反例 | **同步提交**是最近一次确认验证描述与覆盖代码一致的 Git 提交。**反例**是违反待验证性质的输入或动作序列。 | [创建形式验证](../../skills/feitato/feitato-create-formal-verification-skill/SKILL.md)、[维护形式验证](../../skills/feitato/feitato-maintain-formal-verification-skill/SKILL.md) |
| Eval | 用可观察的实际任务表现和预先设定的判据评估行为。涉及性能主张时另核测量证据。 | [Skill 行为评估](../../skills/agent/skills/feipi-skill-govern/references/development-layout.md#evals)、[解释数字的原则](../../skills/feitato/feitato-mode/references/principles/explain-the-number.md) |
| 代理证据、确定性复核、可独立验证 | 时间戳、自述、旧缓存或仅编译成功，至多间接反映待验行为。**确定性复核**能用相同输入重跑并检查同一结果。**可独立验证**要求第三方能用原始证据和判据复核。 | [实证原则](../../skills/feitato/feitato-mode/references/principles/prove-it-works.md)、[明确任务](../../skills/feitato/feitato-sharpen-task/SKILL.md) |
| 可逆原型 | 在原授权和任务范围内试做，用实际观察判断可验证的方案分岔，试后可撤回。 | [明确任务](../../skills/feitato/feitato-sharpen-task/SKILL.md) |
| 本人消息锚点、待用户决定 | **本人消息锚点**取本次回顾请求前最近一条本人用户消息。排除宿主通知、工具和其他角色的输出。**待用户决定**保留仍未解决且确须用户处理的事项与有效选项。 | [文字回顾](../../skills/feitato/feitato-recap-session/SKILL.md)、[视频回顾](../../skills/feitato/feitato-recap-session-video/SKILL.md) |

## Git 与 PR

| 原词或别名 | 建议写法和选用判据 |
| --- | --- |
| base、head、commit SHA | 保留 **base** 和 **head**，在跨分支、堆栈或多仓库时注明仓库和目标。CI、verdict 与复验绑定实际 **commit SHA**。 |
| checkout、worktree、branch | **checkout** 按原句区分检出动作与已检出的目录。**worktree（工作树）**指当前文件目录或 `git worktree` 实例。**branch（分支）**指 Git 引用。 |
| merge-ready、landed、PR | **merge-ready** 表示到达约定的合入前状态。**landed** 表示已从平台回读确认进入预期目标分支。**PR** 是托管平台的变更审查对象。 |

选用场景和跨平台权限见 [Feiteto Mode 术语](../../skills/feitato/feitato-mode/maintenance/terminology.md)及 [Shipping 流程](../../skills/feitato/feitato-mode/playbooks/shipping.md)。
