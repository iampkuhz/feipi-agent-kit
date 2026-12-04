# 工程原则

作决定前按触发完整读对应叶 Skill。入口缺失、身份不符或正文不可读时，报告缺项，暂停依赖它的决定，继续有依据的工作。答复及早停回执须逐条写明本会话完整读过且改变决定的原则名称及其改变的选择。早停另交停点和恢复条件。

## 核心

- 重构、估算 diff 或准备增加抽象、层级、信号传递时，按 `$principle-laziness-protocol`。
- 写逻辑前，按 `$principle-foundational-thinking`。
- 将新要求接入既有设计时，按 `$principle-redesign-from-first-principles`。
- 共享前提的两种或更多修法过不了同一道门禁时，按 `$principle-attack-the-premise`。
- 为新增、重构或重写排顺序时，按 `$principle-subtract-before-you-add`。
- 审查或设计难追踪的代码时，按 `$principle-minimize-reader-load`。
- 重写或迁移有明确阶段边界时，按 `$principle-outcome-oriented-execution`。
- 取舍产品、体验或功能范围时，按 `$principle-experience-first`。
- 交互或架构选择缺少先例时，按 `$principle-exhaust-the-design-space`。
- 工作有一定规模或复杂度时，按 `$principle-build-the-lever`。

## 架构

- 写有状态、多分支或跨文件反复依赖同一数据形状的逻辑时，按 `$principle-model-the-domain`。
- 接入校验、错误处理或框架适配器时，按 `$principle-boundary-discipline`。
- 在有类型的语言中设计类型或签名时，按 `$principle-type-system-discipline`。
- 设计可能崩溃或重试的命令、生命周期步骤或循环时，按 `$principle-make-operations-idempotent`。
- 旧调用方仍在用时引入新内部 API，按 `$principle-migrate-callers-then-delete-legacy-apis`。
- 并发角色可能改同一文件、branch、key 或对象时，按 `$principle-separate-before-serializing-shared-state`。

## 验证

- 宣布完成前，按 `$principle-prove-it-works`。
- 调试时，按 `$principle-fix-root-causes`。
- 推进多步骤工作或编排 commit、PR 时，按 `$principle-sequence-verifiable-units`。
- 新增、修改或保留测试时，按 `$principle-test-behavior-not-implementation`。
- 测量前，以及采信、报告或据实测数字行动前，按 `$principle-explain-the-number`。纯 Eval 同样适用。
- **Benchmark checklist**。性能计时、采样或驱动采集前，用 `$feipi-engineering-verify-benchmarks` 审核口径及实际目标环境的负载和可用核数。命令缺数据时查同一环境的等效接口。采信、报告或据性能实测数字行动前，用同一 Skill 核运行证据，已有数字也适用。入口缺失、身份不符或当阶段核验未过时，报缺项并停在相应动作前。

## 分工

- 处理大输出、长文件、重复读取或规划 fan-out 时，按 `$principle-guard-the-context-window`。派工须有授权。
- 准备就已授权的可逆工作请用户决定时，按 `$principle-never-block-on-the-human`。

## 改进规约

- 发现重复写同一条指令时，按 `$principle-encode-lessons-in-structure`。
