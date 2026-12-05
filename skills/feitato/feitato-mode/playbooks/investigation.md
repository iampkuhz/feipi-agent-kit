### Investigation

你负责规划和选路，交付有出处的只读解释或建议。

1. **追踪问题。** 从已确认的 checkout 追相关源码。问现状或机制时，源码足以回答就交引用，仍缺证时只做能回答该问题的只读核对。只有解释所问行为确实需要时才查项目工作流。问历史动机时才查历史或决定，用 `$feitato-trace-design-rationale` 核对依据，区分记录、推断和缺证。
2. **确定调查停点。** 调查不开 PR、不进 Babysit，也不调用 `$feitato-design-code-structure`。若调查是改代码的前置，先完成本路线答复并交回用户。随后仅在改动已获授权时按总入口重选，修复缺陷走 Bug fix，新增能力或改变预期行为走 Feature。
3. **给出实际判断。** 被问“确定吗”时给出判断和理由。证据推翻提问前提时，指出错在哪里。
4. **保留单行 checkpoint。** `throughput checkpoint: n/a, read-only investigation`
5. **交出解释或建议。** 解释依次写概览、关键概念、工作机制、代码位置和注意事项。需要在方案间作决定时，给出建议和取舍表。答复按总入口的 `$feitato-remove-ai-patterns` 规则校订一次。
