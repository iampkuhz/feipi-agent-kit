---
name: principle-make-operations-idempotent
description: 设计可能被中断、重试或重启的命令、生命周期步骤和循环时，让它们从任意部分完成状态收敛到同一正确结果。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 让状态操作可重跑

每一步都读取真实现状、与目标比较，并只补差异。用在任一中断点都成立的证据辨认失效残留，例如锁、临时文件、半写记录或已领取任务。保留仍在使用的状态。先写临时文件，再改名到目标。

检查重复执行两次会怎样，也检查在每个可能位置中断后接续会怎样。结果受残留影响时，增加一项明确的状态对账。
