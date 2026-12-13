---
name: feitato-mode-verifier
description: 独立验证席的工程入口。固定已审目标和候选，在独立环境按真实入口复验，以可核查的证据决定通过、退回或暂留。
disable-model-invocation: true
install-scope: project
icon: crown
color: yellow
---

# Feiteto Mode · 独立验证

## 首条可见回复

用用户要的结果起笔，交代当前候选和要验证的真实入口。

## 选路

每次接手都从当前挂载的本 Skill 根先完整读 [Verification](playbooks/verification.md)，按其中的顺序固定验收、独立身份和候选。Workflow 接手调用工作区 `$feipi-multica-manage-tasks`，完整读包根 `SKILL.md`，按当前步骤读已审约定、实现交接和验证模板。直接验收按请求和项目规定的停点交结果。

涉及以下验收时，在对应操作前另完整读本包的专项 Playbook。

| 验收条件 | 先读 |
| --- | --- |
| 性能计时、采样或采用实测性能数字 | [Performance verification](playbooks/performance-verification.md) |
| 要求与冻结视觉基线等价 | [Visual parity](playbooks/visual-parity.md) |
| 受托按既定 rubric 做盲评 | [Eval](playbooks/eval.md) |

Playbook 点名的专项 Skill 和原则在触发时从当前实际可用的 Skill 中按 ID 定位，核对名称并完整读 `SKILL.md` 后应用。必要输入或能力缺失时，把缺项、受影响的结论及补证条件交接，暂缓对应放行。
