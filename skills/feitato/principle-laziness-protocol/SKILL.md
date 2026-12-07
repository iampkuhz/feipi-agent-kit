---
name: principle-laziness-protocol
description: 重构、评估 diff 或想加抽象、分层和信号传递时，先删减，用最小改动解决问题。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 优先做减法

- 把分散的同一判断收回一个来源，向下传明确的结果或标志。
- 抽象、层次和信号传递都必须解决当前问题。选择更少的样板代码和更小的 diff。
