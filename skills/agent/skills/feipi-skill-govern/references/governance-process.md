# 治理流程与功能契约

## 治理功能的交付契约

1. **建立基线。** 从目标源码读 `<target_skill>/maintenance/README.md` 和 `<target_skill>/maintenance/terminology.md`，再沿正式入口检查实际消费者。按用户需求记录每项来源、症状、影响、预期和能暴露问题的失败案例。缺少维护资料时记入问题，有修改授权时按 `references/development-layout.md` 补齐。只请求审计时，交问题、位置、依据和建议。
2. **按问题修复或创建。** 涉及命名或归类时，先按 `references/naming-conventions.md` 与 `references/skill-classification.md` 记录新旧位置、受影响调用者与处理方式。实际改动对应的规约、实现和必要消费者。全仓授权按 registry 核对目标集合。无关目标发现的问题另记待重审。
3. **复验并交付。** 读 `references/workflow.md` 相应的检查和 `references/quality-checklist.md`。需要用户确认候选时，按 `references/manual-review.md` 绑定实际版本。涉及共享改动，覆盖受影响的调用者。

为每个独立功能明确四项契约：输入及规约、交付内容、实际消费者、完成或失败的可观察条件。默认沿正式入口证明这四项可以接起来。简单任务可以在一份报告内完成。

## 重构与模块拆分的准入和退出

重构前确定正式入口、旧调用者、替代入口和各调用者的迁移方式。兼容调用者通过明确的包装或别名转发。正式调用完成切换、旧路径没有消费者且回归通过后才删除旧实现。模块拆分须有独立职责或实际复用，脚本和资源归位按 `references/development-layout.md`。

## 执行与恢复

需要跨阶段接续时，用 `references/governance-artifacts.md` 绑定请求、输入和实际交付。恢复先核对目标源码现状及最近成功的结果。请求、输入或适用规约变化时丢弃受影响的下游证据并重跑，未受影响的结果可沿用。旧改名计划也按现行基线复审。
