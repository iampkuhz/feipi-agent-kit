# 维护入口

接单与只读审查对应 [原 Feitato Mode](../../feitato-mode/SKILL.md) 的工单触发、原始目标和授权，[Investigation](../../feitato-mode/playbooks/investigation.md) 的证据范围，以及现有 `feitato-sharpen-task`。放行、等待和续接分别追溯 [Shipping](../../feitato-mode/playbooks/shipping.md)、[Babysit](../../feitato-mode/playbooks/babysit.md)、[Session pickup](../../feitato-mode/playbooks/session-pickup.md) 和 [PR 状态 Reference](../../feitato-mode/references/pr-state.md)。

上游固定版本见 [Pstack 上游](../../../../docs/maintenance/pstack/upstream.md)。更新时对照来源、实际角色指令和 Workflow，复核本席的授权、证据和停点。

从 [交付协调入口](../SKILL.md) 冷启动，按 [Multica 配置维护](../../../../components/multica/maintenance/README.md) 核对已打包的 Playbook、本席的 Skill 挂载和交接。用 Run 的实际读取记录确认入口、所选 Playbook 和命中原则的顺序。
