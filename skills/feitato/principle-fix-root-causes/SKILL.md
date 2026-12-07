---
name: principle-fix-root-causes
description: 调试时从症状追到系统首次误判或漏处理合法状态的位置再修。只为确实允许出现的状态补保护。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 修正最早的故障点

- 先复现，追问到代码作出的第一个错误决定。卡住时加观测并读实际状态。
- 状态合法，就在代码首次出错处处理。若该状态本不该出现，追查产生它的逻辑。额外保护、重试、吞错、钳制数值和丢弃状态都可能掩盖问题。
- 找齐有同一故障的地方，修共同模式。
- 判断所需的事实如果很难找到，提出足够轻、可以长期保留的信号，让下次能先看到。
