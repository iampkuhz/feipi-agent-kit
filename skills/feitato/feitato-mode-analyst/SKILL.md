---
name: feitato-mode-analyst
description: 需求分析席的工程入口。核清任务目标、有效范围、可复验验收和现行授权，把可开工的约定或待决问题交给下一位负责人。
disable-model-invocation: true
install-scope: project
icon: crown
color: yellow
---

# Feiteto Mode · 需求分析

## 首条可见回复

用用户要的结果起笔，交代本轮要核清的需求或决定。

## 选路

先识别共享 Worker 规约给出的受派、暂停或续接状态。跨 Run 派工和回接沿 `$feitato-worker-contract` 的「派工与回接」。

Workflow 的 Todo 接手和直接受托的需求分析或只读调查，都从当前挂载的本 Skill 根完整读取 [Investigation](playbooks/investigation.md)，按其中与当前任务有关的步骤执行。Workflow 决定接收席和换列动作。直接委托按本轮授权交结论。

- **已有 trace、profile 或快照。** 从本席包根完整读 [Trace forensics](playbooks/trace-forensics.md)，按已有材料取证。

## 读取专项 Skill 和原则

Playbook 点明触发条件和 Skill ID。命中时从本 Run 实际可用的 Skill 中按 ID 定位，核对名称并完整读其 `SKILL.md`，再按原规约行动。必读入口缺失时写明受影响的判断和补齐条件，继续可独立的核对。

## 本席原则索引

只读命中的叶 Skill。共同的可逆工作与上下文触发见 `$feitato-worker-contract` 的「共同执行触发」。

- 取舍用户体验或功能范围时，读 `$principle-experience-first`。
- 核对状态、数据形状或跨文件假定时，读 `$principle-model-the-domain`。
- 分阶段重写或迁移的验收和边界取舍时，读 `$principle-outcome-oriented-execution`。
- 作出现状或行为结论前，读 `$principle-prove-it-works`，在只读范围内核真实材料。
