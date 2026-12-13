# 维护入口

`SKILL.md` 负责选路、项目绑定、权限、派工和验证交付。各 `playbooks/` 文件维护本路线的触发、角色、步骤和停点。

[总入口](../SKILL.md) 维护共用执行规则和[原则索引](../SKILL.md#原则索引)。[原则与 TypeScript 实践](principles.md) 记录参考资料的来源、调用方和复验范围。[worker 规约](../worker.md) 供实际受派角色首读。[PR 状态](../references/pr-state.md) 由 Babysit、Shipping 和 Autopilot 复用。[代码审查](../references/code-review.md) 由 Babysit 调用。

Feiteto Mode 按项目级安装。已迁入的 Investigation 从 `playbooks/investigation.md` 接手。改动应复验实际影响到的路线、运行路径、退出条件和证据消费者。

## 入口复验

固定版本见[Pstack 上游](../../../../docs/maintenance/pstack/upstream.md)。重跑入口时沿用 `SKILL.md` 已批准的 `description`，字段 SHA-256 为 `c5206d0248d8c30a8dc8cf77b225decc7016fcdbf77bdf481e696aeb1d1acd8e`。

- 核对 22 条路线与实际文件一一对应。对照 PR 跟进、已授权合入和只读调查，分别核验 Babysit、Shipping 和 Investigation 的终点。
- 核对 24 条原则及 TypeScript 实践随包安装且可按路径读取。升级旧安装时检查入口退役、已安装引用和宿主列表。用命中和未命中的任务核对读链、缺失条件及回执。
- 复跑入口到 Prototype、普通 worker 和 Eval 盲评的分流，核对首读边界与回执。用能实际运行的 CLI Bug fix 检查最终报告是否带验证证据。
- 已指定 Multica 工程阶段时，从当前步骤接手。用各席不同的 Skill 挂载配置核对同一个总入口、角色参考和交接停点，并在实机 Run 验证读取的实际包。

## 包内引用核查

- [总入口](../SKILL.md) 由 Kit registry 和宿主加载，链接 22 个 Playbook、运行 Reference 与 [Worker](../worker.md)。PR State 引用 Full 和 Shipping 两份分支说明。
- [PR watcher](../scripts/watch-pr/watch-pr) 从 PR State 调用。启动器从 CLI 加载 GitHub、策略、输出和类型模块，首次运行无需安装运行依赖。Worktree cleanup 调用 [审计脚本](../scripts/worktree-audit.sh)。
- [Kit 路线测试](../tests/run.sh) 调用 `check_runtime_routes.py`。watcher 测试由 `scripts/package.json` 的 `test` 发现三个 `*.test.ts`，并加载测试辅助模块；`typecheck` 使用 `watch-pr/tsconfig.json` 的 `include` 发现 `types.compile.ts`。从 `scripts/` 运行 `bun run test` 和 `bun run typecheck`。
- Codex 读取 [agents/openai.yaml](../agents/openai.yaml)。Kit 布局校验加载 [评估用例](../evals/cases.json)；治理流程按约定读取本页与[术语表](terminology.md)。
- [NOTICE](../NOTICE) 标明迁入代码的范围和固定版本，许可原文见[仓库根目录的第三方声明](../../../../THIRD-PARTY-NOTICES)。项目安装时汇入套件的 `.agents/feitato-notices.txt`。

确认到的孤立文件为零。自定义图标 `assets/engineering-feiteto-mode.png` 已按本次要求撤下，对应两个 Codex 图标字段也已移除。

## 预留依赖

以下预留 ID 尚未进入当前工作树的调用处。逐文件迁移时沿固定原件和交审证据核定。

| 上游 Skill | Feiteto 预留 ID |
| --- | --- |
| `swarm` | `$feipi-engineering-coordinate-parallel-work` |
| `interrogate` | `$feipi-engineering-challenge-design-changes` |
| `no-comments` | `$feipi-engineering-review-code-comments` |
| `benchmark-checklist` | `$feipi-engineering-verify-benchmarks` |
| `deslop` | `$feipi-engineering-clean-code-diff` |
