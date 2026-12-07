---
name: principle-guard-the-context-window
description: 处理大输出、长文件、反复读取或多路派工时，限阶段预算，按授权分工，主会话保留摘要和证据。
disable-model-invocation: false
user-invocable: false
icon: layers
color: purple
install-scope: project
---

# 控制上下文用量

大输出、长文件、反复读取或 fan-out 时，限制每阶段文件和轮次，预算计入工具、派工和回读。把批量工作交给获准且能读材料的 subagent，提供任务、可读范围和所需证据。主会话只留摘要和定位。缺授权、角色或材料时停在依赖动作前并报告，其他获准工作可继续。
