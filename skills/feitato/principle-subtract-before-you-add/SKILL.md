---
name: principle-subtract-before-you-add
description: 给系统加功能、重构或重写时，先移除无用代码、重复校验和占位引用，再在更简单的底座上做。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 先清理再建设

- 先减到最低所需，再打磨。
- 按已观察到的使用方式设计，只按规约所需增加校验器、解析器或保护。
- 精简提示，删重复指令及超出需要的模板。
- Reference 没有独有内容时直接删除，避免留占位。

长期保持新增能力的同时让系统表面相同或更小、结构更简单。
