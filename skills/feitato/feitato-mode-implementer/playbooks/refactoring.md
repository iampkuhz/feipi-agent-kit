# Refactoring · 保持行为的结构调整

1. **固定行为基线。** 从用户入口记录本轮须保持的结果，使用现有行为测试、对照输出或可复跑观察。缺覆盖时先补针对行为的最小检查，新增测试前读 `$principle-test-behavior-not-implementation`。
2. **确定要消除的结构问题。** 读 `$principle-model-the-domain` 和 `$principle-foundational-thinking`，核清不变量、调用图与应保留的契约。跨函数边界时先用 `$feitato-design-code-structure`。发现功能缺口或会改变用户可见行为时交回重新定范围。
3. **先减再迁。** 读 `$principle-subtract-before-you-add` 和 `$principle-laziness-protocol`，清掉由本次改动触及的重复路径、孤立引用和多余层次，再改结构。改 API 要迁移实际调用者并清掉已退役入口。每步跑原行为检查。
4. **在实际产物验等价。** 比较本轮基线和候选的输出。需要时用匹配操作面的控制 Skill。按 `$principle-minimize-reader-load` 说明变更降低的阅读负担。交基线、候选、等价证据、例外和待验证处。
