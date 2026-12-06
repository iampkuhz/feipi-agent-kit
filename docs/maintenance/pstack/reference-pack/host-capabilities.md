# 宿主映射

本 Kit 走注册表和 Workbench，Codex 项目运行路径指向已核实的项目 Skill 根。Cursor 的 manifest、插件缓存、斜杠命令和后台代理字段用于查阅固定原件。上游 Claude Code 兼容说明的工具名和模型名须在具体宿主重新核实。

| 上游对象 | Kit 承接 | 验收 |
| --- | --- | --- |
| Cursor 插件与通用 manifest | 在上游固定提交查原 manifest，Kit 由 Skill 注册表发布 | 实际安装端、Skill ID 和加载字节 |
| Task 与后台代理 | Kit Worker 派工和真实可用工具 | 首读、候选、授权范围和回执 |
| 模型别名 | 采用已发布的本项目配置 | 可见模型与角色，个人配置单独管理 |
| Cursor Automations 与共享 issue 渠道 | [Benny 审阅模板](benny/README.md) 的宿主适配待验 | 实际连接器、目标、权限、来源与批准 |
| UI 或 CLI 驱动 | 检查项目安装的 [feitato-control-ui](../../../../skills/feitato/feitato-control-ui/SKILL.md)、[feitato-control-cli](../../../../skills/feitato/feitato-control-cli/SKILL.md) 或经批准的等价工具 | 同一操作面的复验证据与回执 |
| 宿主专属自动评审 | 历史来源。Kit 运行走[原生代码审查](../../../../skills/feitato/feitato-mode/references/code-review.md)，只用通用线程定位和仓库门禁 | 真实 repo、base、head、审批和回读 |
| Origin CLI | [PR State](../../../../skills/feitato/feitato-mode/references/pr-state.md) 的可选 forge 适配。已绑定的 forge 优先。仓库确认在 GitHub 时可用 GitHub 工具 | 实际目标仓库、命令和权限 |
| Grok 专用操作界面 | 已撤下该 Skill。产品界面验证走已发布的图形或终端控制入口 | registry、项目安装与旧版退役回读 |

目标宿主安装见 [工作台说明](../../../workbench.md)。配置范围以实际发布的项目设置为准。
