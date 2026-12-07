---
name: principle-sequence-verifiable-units
description: 批量处理、迁移或排列 commit 和 PR 时，每个小单元都在可核状态结束，验过再继续。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 按可逐项验证的单元推进

每项从已知良好状态起步，只做一项变更，逐项检查，通过后才开始下一项。工具批量改动时也要保留逐项检查。

按能证明因果的顺序交付。失败测试在修复之前，删除在重塑之前，基线在实验变更之前。每个 commit 都应能独立落地。
