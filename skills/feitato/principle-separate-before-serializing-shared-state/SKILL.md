---
name: principle-separate-before-serializing-shared-state
description: 多个执行者可能写同一文件、分支、键或对象时，先核实是否确需共享写目标。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 并发写入先隔离再串行

独立事实各写自己的文件、键、分支或状态目录，在读取处汇总。即使只写各自字段，共用同一份 state.json 仍是共享修改。

只有一个共享写目标确为不变量时，采用锁、单写入者、顺序阶段或 compare-and-swap 驯服并发。说明文字不能代替实际的并发约束。提出加锁时先查能否拆开写入。
