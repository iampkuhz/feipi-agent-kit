# Runtime forensics · 获准的现场诊断

1. **先核旧证据和现场授权。** 先前已有采样的任务，先说明旧材料无法判断什么以及哪项请求授权本轮现场取证。从已挂载 `$feitato-worker-contract` 的「共同取证」读「现场采样」。确认实例、操作面、信号、驱动和恢复方法后才附加。
2. **从该实例取可解释信号。** 按 `$feitato-control-ui` 或 `$feitato-control-cli` 操作。CPU、堆或渲染采样按实际症状选。涉及计时或性能数字，采前和引用前先过 `$feitato-verify-benchmarks`。长工件按 `$principle-guard-the-context-window` 控制范围。
3. **最小对照并恢复状态。** 用同一实例复证原因。需改变实例状态时核准该动作、原状和恢复方法，结束后核查。定位源码，交信号、原始工件、最强结论及未证实项。确认根因且另有修复授权后，回本席入口读 Bug fix 或 Perf issue。
