# 维护入口

`SKILL.md` 负责选路、项目绑定、权限、派工和验证交付。各 `playbooks/` 文件维护本路线的触发、角色、步骤和停点。

[总入口](../SKILL.md) 维护共用执行规则。[worker 规约](../worker.md) 供实际受派角色首读。[工程原则](../references/principles.md) 供执行者查通用判断。[PR 状态](../references/pr-state.md) 由 Babysit、Shipping 和 Autopilot 复用。[自动评论核对](../references/bugbot-triage.md) 由 Babysit 调用。

候选新增一个 Skill，放在 `engineering/`，运行时仍按用户级平铺加载。旧 Investigation 草稿没有迁入。改动应复验实际影响到的路线、运行路径、退出条件和证据消费者。

## 入口复验

固定版本见[Pstack 上游](../../../../docs/maintenance/pstack/upstream.md)。重跑入口时沿用 `SKILL.md` 已批准的 `description`，字段 SHA-256 为 `c5206d0248d8c30a8dc8cf77b225decc7016fcdbf77bdf481e696aeb1d1acd8e`。

- 核对 22 条路线与实际文件一一对应。对照 PR 跟进、已授权合入和只读调查，分别核验 Babysit、Shipping 和 Investigation 的终点。
- 核对固定原件的 24 条原则、派工和模型适配。用普通任务与独立 Skill 调用对照，核实际入口、缺失条件和回执。已写入候选的依赖沿实际调用和单文件 `skill_calls` 证据核对。
- 复跑入口到 Prototype、普通 worker 和 Eval 盲评的分流，核对首读边界与回执。用能实际运行的 CLI Bug fix 检查最终报告是否带验证证据。

## 预留依赖

以下预留 ID 尚未进入当前工作树的调用处。逐文件迁移时沿固定原件和交审证据核定。

| 上游 Skill | Feiteto 预留 ID |
| --- | --- |
| `swarm` | `$feipi-engineering-coordinate-parallel-work` |
| `interrogate` | `$feipi-engineering-challenge-design-changes` |
| `no-comments` | `$feipi-engineering-review-code-comments` |
| `benchmark-checklist` | `$feipi-engineering-verify-benchmarks` |
| `deslop` | `$feipi-engineering-clean-code-diff` |
