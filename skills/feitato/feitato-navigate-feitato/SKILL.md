---
name: feitato-navigate-feitato
description: 查 Feiteto Mode、Playbook、独立 Skill、原则或安装入口，按当前项目和宿主状态给出一个能用的起步提示。用户明确问怎样选、何时用或为什么当前无法调用时使用。
disable-model-invocation: true
install-scope: project
icon: code
color: default
---

# Feiteto 导航

先回答用户的问题。问怎样做时只读核路，至多给一个可以发送的提示和实际依据。用户要求执行时，核实并调用 `$feitato-mode`，按其「选路」「权限」执行获准工作。需求仍不清楚时只问一项：安装、启动、路线、排障或个性化。

## 查实际入口

1. 从实际 Kit 项目读 `skills/registry.yaml`，核对 exact Skill ID、`SKILL.md` 和当前宿主是否加载该入口。正式已登记但当前未加载时，说明安装或刷新条件。对隔离候选，只读获准清单，标为候选且待登记或发布。宿主能力未见入口时，说明缺少什么，给获准的本地下一步。
2. Playbook 从 `$feitato-mode` 的「选路」找到并读命中文件。工程原则和 TypeScript 实践从同一入口的「原则索引」定位参考文件。用户点名旧原则命令时，给一个通过 `$feitato-mode` 描述任务的起步提示。独立 Skill 按宿主实际调用方式。
3. 安装和配置查仓库 `docs/workbench.md` 与实际 `./workbench` 帮助，核登记范围和宿主；仅在用户要求安装时写入。只在角色配置影响当前答案时核实际模型、推理选项和宿主限制。需要项目可执行验真入口时查 `$feitato-create-verification-skill`；已有 harness 或 formal verification 入口时先读实际条款。

## 快速选路

- 普通缺陷、PR 跟进、接续旧任务和多阶段计划先查 Feiteto「选路」。跟进 PR 到可合入与实际合入分别按授权。
- 想知道代码怎么运行查 `$feitato-explain-code-flow`，想知道设计理由查 `$feitato-trace-design-rationale`，想听子系统讲解查 `$feitato-teach-code`。
- 回顾当前会话自上次用户发言后的变化查 `$feitato-recap-session`，要字幕视频查 `$feitato-recap-session-video`。从其他会话找线索需另核获准来源；接手续作按 Session pickup。
- 排查入口掉线先核本轮是否显式调用、宿主能否持续加载，再查当前工作区与独立子 Agent 的实际授权。计划、无人值守、云 Agent 或自动化的能力按当前宿主核实。

需要帮写请求时，读 `references/prompting.md`「写请求」。需要一个可直接发送的示例时，从 `references/recipes.md` 选一条改写。链接给用户实际可打开的项目文档或获准证据。
