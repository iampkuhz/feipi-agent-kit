# Pstack 收尾统一审阅

前四批已确认并推送。本页说明这次正式仓库里的改动及审阅顺序。先看各批要守住的行为，再用 `git diff --cached -- <对应的仓库路径>` 查看暂存差异。审阅工具由你自行选择。两个控制入口来自同固定提交下的 Cursor Team Kit，是 Feitato 的运行依赖。Pstack 源范围仍为 554 条。

| 已发布 | 做了什么 | 提交 |
| --- | --- | --- |
| 第一批 | Feitato Mode 和 Statechart 改短名、按项目分发。Benny 以参考包交付。清理插图和重复元数据。 | `668b3d9` |
| 第二批 | 分发 55 个工程、写作和原则 Skill。专用术语按需保留，共用术语归总表。 | `ce3861f` · [逐文件篇幅变化](feitato-translation-review.md) |
| 第三批 | 接通写作 Skill、Bugbot 路径及历史召回。固定上游逐路径对账。 | `158bc45` |
| 第四批 | 把差异清理放入 Feitato 包内，接通普通提交、PR 草稿和 Autopilot 三条路线。 | `4497fe4` |

## 第五批 · PR 等待和放行

**要解决的问题。** 快速检查可能先列出上一轮的绿项。Watcher 原本会把这些结果当成当前 head 已就绪。另一个实测问题是 GitHub 报 base 陈旧、CI 显示绿时，单 PR 提前报就绪而固定栈白等。

**改动与正式落点。** [Watcher 判定](../../../skills/feitato/feitato-mode/scripts/watch-pr/policy.ts) 以当前 head 的汇总压住旧绿结果，汇总暂不可得时重查。进入人工评审门禁例外前，[GitHub 查询](../../../skills/feitato/feitato-mode/scripts/watch-pr/github.ts) 逐页确认检查仍属于预期 head。[PR State](../../../skills/feitato/feitato-mode/references/pr-state.md) 明确醒来后重读同仓、同 PR、当前 head/base，再判断 CI、线程和授权。GitHub 明确报 `BEHIND` 时，单 PR 和固定栈现在都报 `BLOCKER/stale-base`，交给有权限的 owner 核对分支。

**请重点审。** 从差异核对旧检查全绿而当前 head 仍 `PENDING`、缺汇总或分页时换 head 的情况，三种都不应放行。再对照仅剩本来就允许的人工评审门禁时，原有等待语义是否保留。也请对照陈旧 base 即使 CI 绿也会及时停下。真正合入仍按 [Shipping](../../../skills/feitato/feitato-mode/playbooks/shipping.md) 的授权与落地回读。

**实测。** 旧版在隔离 forge 上提前报 `READY`。新版持续 pending 时等到超时，当前 head 真正变绿后才 `READY`。实际入口已有 9 项对照，58 项 Bun 测试与严格 TypeScript 检查均通过。同一陈旧 base 夹具从提前就绪或超时改为立即报明确阻断，正常就绪、等待和队列完成的对照仍通过。安装候选在本地 Codex 同一轮走过 `STATUS → WAITING → READY → STATUS`，真实 GitHub 已合并 PR 的首查与 `gh pr view` 一致。

## 第六批 · Web/IDE 和 CLI/TUI 的正式控制入口

**要解决的问题。** Bug Fix 等路线要求在缺陷发生的原操作面复验，但 Kit 原先没有可安装的两个精确控制入口。是否真测过依赖调用者临场找工具。

**改动与正式落点。** 注册 [`$feitato-control-ui`](../../../skills/feitato/feitato-control-ui/SKILL.md) 负责 Web、IDE 与 Electron，以及 [`$feitato-control-cli`](../../../skills/feitato/feitato-control-cli/SKILL.md) 负责交互式 CLI 和 TUI。两者均在 `skills/feitato/` 下，项目级显式启用。总入口、Bug Fix、Prototype、现场取证、性能、重构、视觉回归、Autopilot、Shipping 和 PR State 改用精确调用名。配套术语与宿主页也指向正式入口。两个上游控制文件的 MIT 声明归到[根第三方声明](../../../THIRD-PARTY-NOTICES)，随安装包分发。

**请重点审。** UI 仍需驱动原界面并取得操作后的画面或状态。TUI 仍需经真实终端会话发送输入并观察输出。两个入口都应绑定正确实例，无法操作或取证就停在相关验收动作前。任选 [Bug Fix](../../../skills/feitato/feitato-mode/playbooks/bug-fix.md) 和 [Runtime Forensics](../../../skills/feitato/feitato-mode/playbooks/runtime-forensics.md) 确认调用名和停点，同时核对项目安装范围及许可。

**实测。** Codex 实际加载项目安装的两个精确入口。Chromium 点击触发状态变化，并从无障碍树核对结果，同时排除相似窗口。tmux 真 PTY 上实跑文本、Enter、窗口缩放、Ctrl-C 和退出，管道启动作为反例。IDE 与 Electron 按实际产品另验。

## 第七批 · 跨轮恢复、选路与交接

**要解决的问题。** 同轮 watcher 醒来、Codex 跨轮接续、宿主自动唤醒是不同的验证。队列结束也需要再确认 PR 的实际落点。

**改动与正式落点。** [Autonomous Run](../../../skills/feitato/feitato-mode/playbooks/autonomous-run.md) 接通同一任务的 TSV 台账。[Eval](../../../skills/feitato/feitato-mode/playbooks/eval.md) 接通同题竞案的并行产出和独立评分，并写明跨厂商和盲评的实际条件。[Prototype](../../../skills/feitato/feitato-mode/playbooks/prototype.md) 与[多阶段计划](../../../skills/feitato/feitato-mode/playbooks/multi-phase-plan.md) 改用已注册的原则和设计入口。[Feature](../../../skills/feitato/feitato-mode/playbooks/feature.md) 删去在领域建模叶 Skill 已有的例子，保留派工输入、实际操作面核验、逐项提交及验收后才读 PR 入口的要求。总入口将历史路径保留为定位，接手规约读取和回执核对在前。

**请重点审。** Autonomous 是否仍按原判据停止。Eval 只有相同供应商时，应如实标明本地评分范围，缺盲评条件就只交已核内容。Prototype 在操作者保留选型时应交证据并停住。Feature 仍须实测通过后才读 PR 流程。另查[PR 状态](../../../skills/feitato/feitato-mode/references/pr-state.md) 和 [Shipping 分支](../../../skills/feitato/feitato-mode/references/pr-state-shipping.md) 是否仍要求同一候选、当前 head 和实际目标分支。接续线索不充分时，读历史、采现场或转下一阶段前应按各自入口核对授权和当前工作区。

**实测。** 固定 PR 清单从本地 watcher 超时后可以按原顺序重启。两次独立的 Codex CLI 进程显式恢复同一会话，回读发现第二个 PR 实际合到了父分支，按规则停下。两条都落到目标 trunk 的正例通过。Watcher 自己在错分支和正确分支都可能报 `COMPLETE`，最终须由 Shipping 逐条回读。Autonomous 实际加载已注册台账入口，两轮日志进入同一 TSV，独立 `cmp` 判据通过后停止。 结构化 Prototype 用两组运单输入实跑两种策略，只改隔离原型，保留用户选型，生产文件摘要一致，未进入 Feature 或开 PR。

**边界。** Session Pickup 在普通 CLI 文本请求中仍会提前整读约 4.5 万字符的历史，短改后原例仍可复现。结构化显式调用在会话有独立 rollout 时能派出 Guard 子席，子席完整首读 Worker、取证并交短回执。父席仍主动读取了三个定位，未证明只消费回执。Prototype 的纯文本测试也出现偏到 Bug Fix 的实例。Trace 的条件授权本地用例先分析旧 profile，再明确依据和权限后才采同一进程。成对旧证据用例未新采样，但附带上下文有提前读取，仍保留顺序缺项。Eval 已通过精确入口安装与读路核对，真实跨厂商盲评需要对应宿主。

## 文件篇幅对照

使用 tiktoken 0.12.0 的 o200k_base 统一统计全文。数值反映载荷体量，每轮实际读入取决于任务选路。上游差值较大的既有文件可对照最右列区分这次新增与旧译已入库的扩展。

| 正式文件 | 固定原件 | 已发布 | 本次 | 本次增减 |
| --- | ---: | ---: | ---: | ---: |
| [Feitato 根入口](../../../skills/feitato/feitato-mode/SKILL.md) | 2,618 | 4,230 | 4,240 | +10 |
| [Autonomous Run](../../../skills/feitato/feitato-mode/playbooks/autonomous-run.md) | 429 | 556 | 573 | +17 |
| [Autopilot Full](../../../skills/feitato/feitato-mode/playbooks/autopilot-full.md) | 1,565 | 1,299 | 1,303 | +4 |
| [Bug Fix](../../../skills/feitato/feitato-mode/playbooks/bug-fix.md) | 519 | 641 | 645 | +4 |
| [Eval](../../../skills/feitato/feitato-mode/playbooks/eval.md) | 596 | 724 | 771 | +47 |
| [Feature](../../../skills/feitato/feitato-mode/playbooks/feature.md) | 591 | 978 | 948 | −30 |
| [多阶段计划](../../../skills/feitato/feitato-mode/playbooks/multi-phase-plan.md) | 342 | 418 | 404 | −14 |
| [Perf Issue](../../../skills/feitato/feitato-mode/playbooks/perf-issue.md) | 375 | 498 | 502 | +4 |
| [Prototype](../../../skills/feitato/feitato-mode/playbooks/prototype.md) | 448 | 552 | 539 | −13 |
| [Refactoring](../../../skills/feitato/feitato-mode/playbooks/refactoring.md) | 697 | 647 | 651 | +4 |
| [Runtime Forensics](../../../skills/feitato/feitato-mode/playbooks/runtime-forensics.md) | 284 | 468 | 472 | +4 |
| [Shipping](../../../skills/feitato/feitato-mode/playbooks/shipping.md) | 1,056 | 486 | 490 | +4 |
| [Visual Parity](../../../skills/feitato/feitato-mode/playbooks/visual-parity.md) | 254 | 400 | 404 | +4 |
| [PR State](../../../skills/feitato/feitato-mode/references/pr-state.md) | 仓内整合 | 1,557 | 1,743 | +186 |
| Watcher 五个文件合计（含测试） | 21,290 | 21,290 | 22,904 | +1,614 |
| [Control UI](../../../skills/feitato/feitato-control-ui/SKILL.md) | 1,036 | — | 617 | 较原件 −40% |
| [Control CLI](../../../skills/feitato/feitato-control-cli/SKILL.md) | 1,004 | — | 563 | 较原件 −44% |

两个控制入口都保留操作与取证规则，收掉通用脚本示例，改用项目已有驱动，缺驱动时按需用临时工具。分发包没有加新的运行脚本、依赖或必读文件。Watcher 增量约一半用于回归测试，覆盖此前确实误判的 CI 结果和陈旧 base。Feature 本轮只去掉重复例，四项吞吐检查、独立验证和 PR 交接仍在。

## 同版校验

正式合成稿通过 71 个 Skill 的全仓结构和隔离项目安装检查，覆盖项目级排除、安装过滤、元数据和许可证。Feitato 的本包入口测试、两份新增控制 Skill 的检查、58 项 watcher Bun 测试及 TypeScript 严格校验通过。

## 仍需真实环境的验收

- GitHub 开放 PR 的实时 CI 变化、原生无人值守唤醒，以及获授权后的实际合入与落地。只读首查、实验 forge 与本地手动接续的证据各自记录。
- 真实产品 UI、IDE、Electron、外部 API 与测量负载使用目标项目已经授权的实例。本地 UI/TUI 夹具覆盖实际控制与判据。
- Claude 账号行为及宿主多席调度仅在选用对应宿主或工作流时验收。所需前置见[收尾待办](skill-migration-followups.md)。

[分组台账](pstack-group-review-register.md)保留批次、当前状态和固定源范围。第三批基线为 426 条原样、116 条适配及 12 条有据排除。后续适配和 Grok 专用 Skill 的撤下已登记在[上游逐路径台账](pstack-path-inventory.tsv)。
