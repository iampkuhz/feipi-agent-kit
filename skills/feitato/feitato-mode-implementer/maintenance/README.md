# 维护入口

包内 Feature、Bug fix、Refactoring、Perf issue、Authoring a skill、Opening a PR 顺次来自 [原 Playbook 目录](../../feitato-mode/playbooks)。保留实际入口取证、失败先行、行为基线、实测门槛和 PR 交接。当前实现席直接实施、自测并交候选，后续决策沿 Workflow。

上游固定版本见 [Pstack 上游](../../../../docs/maintenance/pstack/upstream.md)。更新时对照来源、实际角色指令和 Workflow，复核本席的授权、证据和停点。

原型和现场取证承接原 [Prototype](../../feitato-mode/playbooks/prototype.md) 及 [Runtime forensics](../../feitato-mode/playbooks/runtime-forensics.md)。原 Hillclimb 由协调席持有总体判据，实现席承担单轮试验。原则按当前已挂载能力和原索引在实际决策前调用。

从 [实现入口](../SKILL.md) 冷启动，按 [Multica 配置维护](../../../../components/multica/maintenance/README.md) 核对已打包的 Playbook、本席的 Skill 挂载和交接。用 Run 的实际读取记录确认入口、所选 Playbook 和命中原则的顺序。
