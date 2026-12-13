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

路径从当前挂载的本 Skill 根解析。在办理任务前完整读所选 Playbook。存在明确的恢复指令或原生唤醒时先读 [Session pickup](playbooks/session-pickup.md) 核准恢复点，再读实际要推进的路线。

| 当前委托或步骤 | 先读 |
| --- | --- |
| Chat 接单、起草工单、同轮审查或受托派工 | [Intake](playbooks/intake.md) |
| 只查 PR 状态或只跟进门禁 | [Babysit](playbooks/babysit.md) |
| Workflow 待合入或已明确授权的交付收尾 | [Shipping](playbooks/shipping.md) |

Playbook 点名的专项 Skill 和原则在触发时从当前实际可用的 Skill 中按 ID 定位，核对名称并完整读 `SKILL.md` 后应用。缺失项交给有权承接的人，保留受影响动作的停点。操作者保留的决定按已有授权处理。
