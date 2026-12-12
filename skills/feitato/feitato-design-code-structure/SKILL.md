---
name: feitato-design-code-structure
description: 为直接编码容易定错结构的工程改动梳理类型、签名和模块边界，实施中跟进。用户要求做架构设计时适用。用 $feitato-design-code-structure 显式启用。
disable-model-invocation: true
install-scope: project
icon: layers
color: blue
---

# 设计代码结构

沿调用追踪所有受影响的系统。大型或有争议的设计需用 `$feitato-compare-candidates` 时，给具备该入口的协调角色交目标、约束和授权。等比较结果期间，继续已定部分，暂停依赖结构取舍的实现。

其他情况编码前草拟两种形态，各写类型、签名和模块边界。比较状态是否有唯一 owner、任务是否有唯一途径、调用者须知道多少，选择状态 owner 唯一、任务走法唯一且调用者需要知道最少的形态。绕行重复时重新定形。

交付结构和取舍，实施时跟进边界。只获设计授权时停在结构交付。
