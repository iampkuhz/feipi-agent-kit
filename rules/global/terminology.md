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
| measurement harness、regression gate、baseline | **measurement harness（测量工件）**固定运行入口、输入及采样口径。**regression gate（回归门禁）**判定能否通过。**baseline（基线）**提供同口径比较。 |

固定来源为 pstack Git `41e400932eca14f289e7db717a70455256b6d388` 下 `pstack/skills/poteto-mode/playbooks/runtime-forensics.md` L3–L11、同目录 `trace-forensics.md`、`perf-issue.md`，以及 `hillclimb.md` L8 的测量工件和回归门禁。查仓内实际选路见 [Feiteto Mode](../../skills/engineering/feipi-engineering-feiteto-mode/SKILL.md)，查上游身份与检索方法见 [pstack 上游术语与对象索引](../../skills/agent/skills/feipi-pstack-migrate-agent-skills-tmp/references/upstream-terminology.md)。

## Skill、派工与证据

| 原词或别名 | 建议写法和选用判据 |
| --- | --- |
| Skill、`SKILL.md`、Playbook、Reference | **Skill** 有包根 `SKILL.md` 与宿主元数据。**Playbook** 是包内的执行路线。**Reference** 在相应动作处按需读取。跨 Skill 写准确 ID，包内执行引用写包根可达路径。 |
| control skill、`$control-ui`、`$control-cli` | 上游控制能力的分支总称。UI、IDE、Electron 对应 `$control-ui`，交互 CLI、TUI 对应 `$control-cli`。身份和接通状态查 pstack 项目记录。 |
| guard-the-context-window、`$principle-guard-the-context-window` | 上游简称与独立原则 Skill 的准确 ID。处理大工件时由获准角色约简，主会话留可追溯的发现。 |
| Subagents、subagent、reasoning level、main thread | `Subagents` 是上游 Poteto Mode 的章节名。**subagent（子 Agent）**按任务与宿主选 **reasoning level（推理级别）**。这里的 **main thread** 指负责诊断的主会话。 |
| Bug fix、Perf、Perf issue | 在 Runtime forensics 的交接句中是两个包内路线。到 Feiteto Skill 根读取 `playbooks/bug-fix.md` 或 `playbooks/perf-issue.md`。 |
| candidate、verdict、independent verifier | **候选**绑定实际版本；**verdict**绑定候选与验证结果；**独立 verifier**持有自己运行取得的证据。 |

对象边界参照 [Skill 治理术语](../../skills/agent/skills/feipi-skill-govern/maintenance/terminology.md)、[Feiteto Mode 术语](../../skills/engineering/feipi-engineering-feiteto-mode/maintenance/terminology.md)和 [pstack 上游术语与对象索引](../../skills/agent/skills/feipi-pstack-migrate-agent-skills-tmp/references/upstream-terminology.md)。

## Git 与 PR

| 原词或别名 | 建议写法和选用判据 |
| --- | --- |
| base、head、commit SHA | 保留 **base** 和 **head**，在跨分支、堆栈或多仓库时注明仓库和目标。CI、verdict 与复验绑定实际 **commit SHA**。 |
| checkout、worktree、branch | **checkout** 按原句区分检出动作与已检出的目录。**worktree（工作树）**指当前文件目录或 `git worktree` 实例。**branch（分支）**指 Git 引用。 |
| merge-ready、landed、PR | **merge-ready** 表示到达约定的合入前状态。**landed** 表示已从平台回读确认进入预期目标分支。**PR** 是托管平台的变更审查对象。 |

选用场景和跨平台权限见 [Feiteto Mode 术语](../../skills/engineering/feipi-engineering-feiteto-mode/maintenance/terminology.md)及 [Shipping 流程](../../skills/engineering/feipi-engineering-feiteto-mode/playbooks/shipping.md)。
