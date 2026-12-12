# 适配清单与责任边界

本清单对应 `multica-ops` 的受管部署，默认声明 Codex Builder。机器身份保存在私有 `machine.json`。跨项目通用角色由 [独立安装入口](../README.md#在-runtime-上安装-agent) 管理。

| 适配 | 当前落地 | 检查/维护入口 |
|---|---|---|
| Codex Builder | 原生 App Server；model=gpt-6.1-sol/high | Agent 声明、精确 Codex runtime、共享 Skill |
| 个人 OpenClaw | 作为录入、查询和显式交接入口；原渠道/记忆不复制到后台 | Agent Kit 安装共享 Skill；不重启个人 Gateway |
| 技能 | 说明、脚本、引用文件、依赖文件完整核对；源码与安装目标比较 | 既有安装器 + doctor 内容摘要；workspace Skill 显式附加 |
| MCP | 保留 provider 原生继承语义 | 必需/可选能力声明；无任务内证据则不声称可用 |
| 项目绑定 | ASD 已管理的本地 resource UUID | 新机器先生成目录与 daemon，再 plan/apply |
| 进度/派发 | 原生 Workflow 优先接力；独立派发使用一次有效触发 | request-id 本机回执、原生 trigger_outcomes/runs 读回 |
| 认证 | 已登录的 Cloud profile 供日常；完整任务契约供后台；缺项拒绝 | multica-task，独立缺项测试与实机评论归属 |
| 换机 | 登录现有 Cloud 工作区并重新绑定执行机 | 官方 CLI、私有机器绑定与 plan/apply |

## 尚需按场景扩展的能力

- 必需 MCP 的真实后台调用：本轮没有把桌面工具等同后台工具；通用 dispatch 遇到非空 required_mcp 会拒绝，需要为具体 MCP 增加真实任务探针再开放该要求。
- 当前任务入口约束为单主力机器的 in_place 项目；原生 worktree 仍可使用原有项目流程。跨机器和直接 UI 同时派发不是本机回执锁能提供的分布式事务。
- Mac mini 真机冷启动、后台 Documents 权限、Cloud 连接和 runtime 注册需到货后执行。MacBook 的 record/note 可连接新服务；需要检查新机目录并派发时，在 Mac mini 上运行 multica-work（可经既有 SSH），不拿 MacBook 的本地目录检查代替远端检查。
