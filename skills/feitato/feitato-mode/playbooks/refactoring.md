### Refactoring

当前会话负责守住可观察的行为契约，同时调整实现结构。

本路线处理聚焦的中小型重构。发现功能缺口或真实缺陷时拆出另办，先按原契约交付结构改动。要重新设计时，说明改版目标并转 Feature。大型或跨领域结构调整交 `$feitato-run-complex-workflow`。

1. **先固定现有行为。** 追踪受影响子系统，在改结构前用行为刻画测试、snapshot 或等价检查固定行为。没有覆盖就先补。类型检查和 lint 不能充当行为基线。
2. **指出结构缺口。** 用 `references/principles/model-the-domain.md` 判断缺了什么结构。保留形状清楚的局部代码。重塑须消除分支或非法状态，禁止增加间接层。
3. **写明目标结构。** 按 `references/principles/foundational-thinking.md` 和 `references/principles/redesign-from-first-principles.md` 定模块布局、类型和调用图。跨函数边界时先用 `$feitato-design-code-structure` 定形，再动代码。
4. **先删后加。** 用 `references/principles/subtract-before-you-add.md` 先移除死代码、单调用者包装、多余校验和孤立引用。按 `references/principles/laziness-protocol.md` 实施达到目标的最小改动，撤回猜测性整理。
5. **小步迁移。** 每步都跑绿行为基线。改 API 时按 `references/principles/migrate-callers-then-delete-legacy-apis.md` 在同一批迁全调用者并删旧 API，禁加兼容层或保留双路径。逐个对实物核查改名，涵盖字符串、正文和反向引用。获准派工时，按已加载入口「派工与回接」将机械改动交子 Agent，明确路径、改名和要守住的行为。
6. **从真实产物验等价。** 按 `references/principles/prove-it-works.md` 核验证据。较大改造跑新旧输出对比、录制基线回放，或用匹配操作面的 `$feitato-control-ui` / `$feitato-control-cli` 做 smoke test。
7. **核阅读负担。** 用 `references/principles/minimize-reader-load.md` 确认差异在哪降低阅读负担。没有收益就撤回本轮改动。
8. **整理可验证的提交。** 按 `references/principles/sequence-verifiable-units.md` rebase，按减法、结构调整、后续清理排序，每片跑绿行为基线后再到下一片。随后从同版 Skill 根完整读 `playbooks/opening-a-pr.md`，交变更范围及验证证据。

**回复**交结构变化、行为基线、等价证据、阅读负担变化，以及实际交付和撤回项。
