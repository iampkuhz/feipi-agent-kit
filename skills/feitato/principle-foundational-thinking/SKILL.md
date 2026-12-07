---
name: principle-foundational-thinking
description: 写逻辑前先定核心类型、数据结构和实施顺序。多个执行者需要共享状态时，先核对并发写入的影响。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 先定数据结构与基础

逐条梳理访问路径，再按主要路径选数据结构，让后续逻辑直接可见。以结构为单位去重。

共享状态前问，另一个执行者同时改它会怎样。可能互相影响时，先隔离。

清理死代码，再先搭后续各阶段都会用的 CI、测试和共享类型。提交保持小而单一。
