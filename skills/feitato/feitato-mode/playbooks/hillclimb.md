### Hillclimb

**主会话负责指标和实验完整性，委派尝试并审查结果。** 持续改善同一可测指标时走本路线。一次性修复由总入口分到 Bug fix 或 Perf issue。包内路径从当前 Skill 根解析。

每轮一个改动，以实测裁决保留或撤回。未经核验的改动禁止叠加。宣布有效前按 `references/principles/prove-it-works.md` 核运行证据。

1. **复现问题并固定停止判据。** 追目标架构和影响结果的真实负载，如数据量、历史、状态和并发。复现需要性能采集时，先过总入口「实际操作与测量」的门禁。选能复现症状的场景，复现不了就先修 repro。定一个指标及改善方向。stop predicate 须同时满足目标和最低尝试轮数。用用户给定的数值，未给则先商定。
2. **验证并冻结 measurement harness。** 按 `references/principles/build-the-lever.md` 准备测量工件。用实际负载验证能复现症状且能区分较轻负载，分不开就修订负载或指标。性能 harness 经 `$feitato-verify-benchmarks` 审核后冻结。一条可复跑命令输出指标的足量采样中位数、错误数和完成量。改动前记录 baseline 和通过的 regression gate（必须继续通过的测试）。
3. **建立决策日志。** 用 `$feitato-record-task-progress` 建 `decision.tsv`，在 worktree 内时确保被 Git 忽略。每轮前读，轮后写一行：`id, hypothesis, change, before, after, delta, tests, verdict, note`，verdict 填 `kept` 或 `reverted`。
4. **按实际机制排序假设。** 用「复现问题并固定停止判据」得到的架构提出可检验的机制。性能指标只借 `playbooks/perf-issue.md`「按成本排序尝试」的顺序。
5. **逐轮委派、测量、裁决。** 每轮只检验一个假设。
   - 按 `references/principles/guard-the-context-window.md` 把限定范围的改动交 subagent，主会话审查 diff。按已加载总入口「按任务选推理级别」使用 Hillclimb 实现角色配置。无合适受派者时停在改动前。多个独立假设可并行时，按 `references/principles/separate-before-serializing-shared-state.md` 为每位受派者分配自己的 worktree。
   - 用冻结的 harness 测改动前后，跑 regression gate。常规改动须实测向好、改善超过噪声且门禁通过才保留。纯简化按「越过平台期」裁决。其余改动完整撤回。
   - 获准时每项保留改动各做一个 commit，只暂存并提交本轮改动，保留既有暂存。按 `references/principles/sequence-verifiable-units.md` 验完本轮再继续。
   - 转入无人值守前，从 `playbooks/autonomous-run.md` 只借「选择唤醒机制（wake mechanism）」。醒后按本页「裁决停止」核原判据。
6. **越过平台期。** 连续撤回或停滞时，换假设类别、把接近有效的尝试合成新假设、重读源码或试新机制。按 `references/principles/laziness-protocol.md` 优先保正确性和简洁性。行为回归即撤回。确实简化、同口径实测持平且行为与门禁均通过时保留。
7. **裁决停止。** 达到原 stop predicate 即停。未达标且仍有低成本假设时继续，余案都不值成本时可以停。保持原判据。真卡住时交代已试动作和卡点。
8. **交接 PR。** 整读并执行 `playbooks/opening-a-pr.md`，按实验接纳顺序叠放保留的 commits。

**回执。** 给指标和目标、baseline 到最终值及百分比变化、总轮数及保留与撤回数。每项保留改动各用一行，附 `decision.tsv` 路径及下一轮最值得验证的假设。
