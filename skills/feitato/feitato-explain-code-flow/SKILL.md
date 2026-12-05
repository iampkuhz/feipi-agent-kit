---
name: feitato-explain-code-flow
description: 解释代码运行、改动前的走读、归属或分层问题时，交出读者可用的架构和运行路径。问历史动机时查设计来源。
disable-model-invocation: true
install-scope: project
icon: shield
color: purple
---

# 解释代码如何运行

范围模糊时先说清按什么范围调查，允许用户中途改向。

派一位实际可用的只读执行者，在一次工作内看代码并写解释。把用户的问题交给他，要求面向不熟悉此模块的资深工程师，讲清足够支撑其上手的架构、运行流和归属。验明只读范围，使用相应的只读工具。问为什么采用当前设计时调用 `$feitato-trace-design-rationale`。

主会话按原结果交付，只微调清晰度和本对话里的必要背景。
