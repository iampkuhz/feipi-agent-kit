---
name: feitato-trace-design-rationale
description: 查设计取舍、行为更改、回归、复盘或实测阈值时，从提交和 PR 讨论还原决策。
disable-model-invocation: true
install-scope: project
icon: shield
color: purple
---

# 查设计决定的来由

读引入该对象和历次改动的提交、PR 讨论。缺线索时再补其他来源。引用当事人写下的依据，明确区分自己的推断和记录能够回答的范围。还需要弄清运行机制时，沿实际入口定位关键调用和可观察结果。确需独立走读且具备入口和授权时，可调用 `$feitato-explain-code-flow`。
