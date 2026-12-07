---
name: principle-model-the-domain
description: 写有状态的逻辑、遇到很多分支或跨文件重复假定同一数据形状时，用合适的结构表达领域，排除无效状态。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 用数据结构表达领域

用状态机代替散落的布尔标志和阶段判断，用类型模型代替松散参数，用映射、注册表或可判别联合收拢分支，用 reducer 代替零散修改。按真实访问路径选择索引、队列或规范化集合。

数据形状明确、局部且没有扩张迹象时，保持简单。增加间接层却没删掉分支或无效状态的抽象要重新核对。每加一个功能就延长分支链，或新增一个必须与原标志同步的布尔值，都是重新审视结构的信号。
