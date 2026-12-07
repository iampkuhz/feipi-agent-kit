### Perf issue

**主会话负责规划测量、复核证据和验收修复。** 沿代码定位机制，用实测验证每项修复。

1. **采集并核验 baseline trace。** 按根入口「实际操作与测量」，在测前和采用性能数字前用 `$feitato-verify-benchmarks`。CLI/TUI 用 `$feitato-control-cli`，UI/IDE 用 `$feitato-control-ui` 采集。baseline 核验通过后才据此规划修复。
2. **按成本排序尝试。** 沿代码路径核实假设所指的机制。实跑后才判断性能上限。按以下顺序选办法，较早的办法实测达标后即停止尝试后项。
   1. 省去结果无人使用的工作。
   2. 只做一次，避免重做。
   3. 减少工作量。
   4. 推迟执行。
   5. 移出用户等待或关注的时段。
   6. 并发执行。
   7. 降低单次执行成本。
3. **制定并逐次验证修复。** 根据 trace 拟定方案。跨函数边界时先用 `$feitato-design-code-structure`。按 `references/principles/sequence-verifiable-units.md` 验证每次尝试，通过后再试下一项。按根入口「派工与回接」用 perf-issue 角色配置派 subagent 实现。复核 diff，按 baseline 的操作面和口径采修复后 trace。
4. **解析并比较 artifacts。** 例如将 JSON 导入 SQLite 后比较差异。证据不足或测错操作面时，标明原因并停在验收前。
5. **在 PR 中引用测量。** 引用已核验的测量及其 artifact。
6. **执行 Opening a PR。** 从本 Skill 根整读并执行 `playbooks/opening-a-pr.md`。

持续改善同一指标时，从本 Skill 根整读并执行 `playbooks/hillclimb.md`。

**回复**给出 baseline、修复后数值、差值和 artifact 路径。无法核验的结果写明证据缺口。
