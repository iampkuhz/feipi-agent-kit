# Bug fix · 复现并修复缺陷

1. **先在实际操作面复现。** 核对失败输入、预期、环境和当前候选。界面用 `$feitato-control-ui`，命令行用 `$feitato-control-cli`。原入口未触发时缩小条件或加最小观察点。碰不到实际入口时记录缺项，在依赖这次复现的修复或验收前停。
2. **按证据定位根因。** 先读 `$principle-fix-root-causes`。沿实际调用和状态提出可证伪假设，每轮选能排除最多候选的观察。涉及回归历史时用 `$feitato-trace-design-rationale`。同一前提下反复失败时读 `$principle-attack-the-premise`，直接验证共同前提。
3. **以同一失败条件驱动修复。** 有便宜且明确的本地回归路径时，先读 `$principle-test-behavior-not-implementation` 和 `$feitato-verify-bug-fix-with-tdd`，实际跑出预期失败再修。路径昂贵或依赖大量集成时保留原复现，修后原样复跑。涉及函数或模块边界时先用 `$feitato-design-code-structure` 定结构。
4. **回原入口验收。** 在同一输入和操作面复跑；结果不确定时写待验内容。用 `$principle-sequence-verifiable-units` 编排获准的提交，原复现工件适宜提交时先记录失败。交根因、最小修复及修前失败、修后通过的证据。
