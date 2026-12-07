---
name: principle-build-the-lever
description: 处理非琐碎的编辑、迁移、分析或验证时，用脚本、批量改写工具、生成器或给受派者的 Skill 执行或证明结果，交出可复跑实物。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 做成可复跑的工具

只有几处显而易见的改动可以手做。其余工作先手做第一项，再做最小工具，在已手做的首项上实际重跑，验证结果和安全重跑。

- 优先用确定性工具。确需并行分派时，把步骤、验证契约和边界写进同一份由受派者读取、不可改写的 Skill。
- 最终差异中须有确实能执行或证明工作的脚本、工具、生成器或委派 Skill。工作要跨会话延续时，把它提交进 Git。
- 做解决当前问题的最小脚本，避免搭框架。
