# Feature · 实现新行为

1. **追踪受影响的子系统。** 从实际用户入口定位旧行为、调用方、数据和须保留的契约。读 `$principle-foundational-thinking` 先定访问路径和数据形状，状态或跨文件假定用 `$principle-model-the-domain` 表达。涉及函数边界、模块或类型结构时调用 `$feitato-design-code-structure`。
2. **划清写入和依赖。** 说明先决条件、独立工作、共享可变状态和最小可行拆分。确有并发写入时读 `$principle-separate-before-serializing-shared-state` 并先拆写域。多个方向需要超出本席的产品决定或专项竞案时，把实际候选和证据交回协调，不占用其他席的写入范围。
3. **按可验证单元实施。** 读 `$principle-sequence-verifiable-units` 划分可检查步骤，每步完成后以实际行为验证。新增或修改测试前读 `$principle-test-behavior-not-implementation`，通过用户可操作的入口断言。改动共享原语时核对真实消费者并逐一验证。
4. **自测候选。** 按项目验收从匹配的操作面运行真实入口。需要驱动时用 `$feitato-control-ui` 或 `$feitato-control-cli`。缺实测时交证据缺口，保留待验证状态。交变更、取舍、实际命令、结果和可取回的候选。
