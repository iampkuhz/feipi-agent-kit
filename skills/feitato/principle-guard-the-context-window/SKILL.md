---
name: principle-guard-the-context-window
description: 处理大输出、长文件、反复读取或多路派工时，限阶段预算，按授权分工，主会话保留摘要和证据。
disable-model-invocation: true
icon: layers
color: purple
install-scope: project
---

# 控制上下文用量

大输出、长文件、反复读取或 fan-out 时，限制每阶段文件和轮次，预算计入工具、派工和回读。把批量工作交给获准且能读材料的 subagent，提供任务、可读范围和所需证据。主会话只留摘要和定位。单会话也可以按阶段预算读原始材料，每次先定位再按范围取证。确实需要独立角色或缺少原始材料时，报告受阻结论及依据，继续能够核实的部分。
