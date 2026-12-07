---
name: principle-outcome-oriented-execution
description: 有明确阶段界线的重写或迁移，以目标结构和可验证结果为准，避免为平稳过渡留下临时兼容层。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 按可验收的终态推进

事先明确哪些阶段允许暂时失效，限定影响范围并保留可逆路径。迁移过程中保留能发现当前改动问题的检查。用阶段门槛证明达成目标，计划结束前做完整的静态与实际运行验证。
