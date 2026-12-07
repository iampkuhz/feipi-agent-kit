---
name: principle-minimize-reader-load
description: 代码难追时分别检查要穿过多少层，以及读者需要记住多少隐藏或可变状态。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 降低读者理解代码的负担

- 把只转发的层内联，例如单调用方包装、无第二实现的适配器和透传方法。
- 优先用返回值和局部变量收缩可变状态。从字段、模块状态到全局状态，能收小就收小。用派生值代替同步副本。
- 不变量在边界命名一次，调用方直接沿用。

让新读者用 30 秒找出值从哪来、什么可以改它。答不出时，继续减层或收状态。
