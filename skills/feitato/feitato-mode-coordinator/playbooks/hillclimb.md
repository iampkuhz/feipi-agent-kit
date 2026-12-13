# Hillclimb · 按冻结指标组织多轮实验

1. **复现症状并固定停止判据。** 定一个可测指标、方向、目标阈值和最少尝试轮数，沿实际用户负载复现。用户或项目已有标准时按它；冲突或关键取舍交有权决定者。一次性缺陷走 Bug fix 或 Perf issue。
2. **冻结测量和回归。** 读 `$principle-build-the-lever`。安排有项目驱动和授权的实现或验证席，从真实入口证实 harness 能重现原症状、区分负载及验证行为回归。涉及性能时，由该席按 Benchmark 检查后冻结输入、基线、测量命令、指标和 regression gate。
3. **按假设发单轮尝试。** 按共享 Worker 规约发简报，交固定起点、可写域、冻结负载、指标、验收与回退办法。Implementer 读本席 Hillclimb trial；可并行的独立尝试按 `$principle-separate-before-serializing-shared-state` 分离 worktree，Verifier 核证当前证据。
4. **逐轮裁决。** 在同一口径下以超过噪声的改善及回归通过决定保留。行为回归或证据不支持时按授权撤回。平台期重新审假设或试更简洁的改动，同口径持平且行为验证通过时才接受确有收益的简化。用 `$feitato-record-task-progress` 逐轮留假设、前后值、证据、回归和保留或撤回。
5. **按原判据停止。** 未达标但仍有可行证据时继续，跨 Run 读本包 [Autonomous run](autonomous-run.md) 的唤醒方法及当前授权。达标、真正受阻或耗尽有价值尝试时交指标、轮次、候选和证据。候选正式交接沿对应核验和 PR 流程。
