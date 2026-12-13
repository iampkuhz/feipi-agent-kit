---
name: feitato-mode-coordinator
description: 交付协调席的工程入口。接收委托并登记需求，按授权协调交接，核对已验候选和门禁后完成交付。
disable-model-invocation: true
install-scope: project
icon: crown
color: yellow
---

# Feiteto Mode · 交付协调

## 首条可见回复

用用户要的结果起笔，交代本轮受托交付。只查询 PR 时声明 Babysit 的只读范围。

## 选路

先识别共享 Worker 规约给出的受派、暂停或续接状态。跨 Run 派工和回接沿 `$feitato-worker-contract` 的「派工与回接」。

路径从当前挂载的本 Skill 根解析。在办理任务前完整读所选 Playbook。收到恢复指令或原生唤醒时，先按共享 Worker 的 Session pickup 核准恢复点，再读实际要推进的路线。

| 当前委托或步骤 | 先读 |
| --- | --- |
| Chat 接单、起草工单、同轮审查或受托派工 | [Intake](playbooks/intake.md) |
| 只查 PR 状态或只跟进门禁 | [Babysit](playbooks/babysit.md) |
| Workflow 待合入或已明确授权的交付收尾 | [Shipping](playbooks/shipping.md) |
| 受托只交多阶段或多 PR 计划 | [Multi-phase plan](playbooks/multi-phase-plan.md) |
| 已批准一批 PR 自行完成、独立验证和合入 | [Autopilot-full](playbooks/autopilot-full.md) |
| 已批准按依赖验完整栈，合入由操作者决定 | [Autopilot-stack](playbooks/autopilot-stack.md) |
| 按原验收持续推进到可检查的退出点 | [Autonomous run](playbooks/autonomous-run.md) |
| 按固定指标组织多轮实验 | [Hillclimb](playbooks/hillclimb.md) |

受托审计或清理仓库工作区时，交有授权的仓库维护者按原 Mode 的 Worktree cleanup 办理，明确实际路径、占用、未提交内容和所需恢复条件。

Playbook 点名的专项 Skill 和原则在触发时从当前实际可用的 Skill 中按 ID 定位，核对名称并完整读 `SKILL.md` 后应用。缺失项交给有权承接的人，保留受影响动作的停点。操作者保留的决定按已有授权处理。

## 本席原则索引

只读命中的叶 Skill。共同的可逆工作与上下文触发见 `$feitato-worker-contract` 的「共同执行触发」。

- 组织分阶段迁移并核验已定终态时，读 `$principle-outcome-oriented-execution`。
- 编排多步骤或多 PR，读 `$principle-sequence-verifiable-units`。并发任务存在共享可变目标时，读 `$principle-separate-before-serializing-shared-state`。
- 持续实验需要可复跑测量工件时，读 `$principle-build-the-lever`。
- 交付、结束或放行前，读 `$principle-prove-it-works`。
