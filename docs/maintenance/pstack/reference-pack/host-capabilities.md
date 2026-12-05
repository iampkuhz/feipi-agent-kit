# 宿主映射

本 Kit 走注册表和 Workbench，Codex 项目运行路径指向已核实的项目 Skill 根。Cursor 的 manifest、插件缓存、斜杠命令和后台代理字段用于查阅固定原件。上游 Claude Code 兼容说明的工具名和模型名须在具体宿主重新核实。

| 上游对象 | Kit 承接 | 验收 |
| --- | --- | --- |
| Cursor 插件与通用 manifest | 在上游固定提交查原 manifest，Kit 由 Skill 注册表发布 | 实际安装端、Skill ID 和加载字节 |
| Task 与后台代理 | Kit Worker 派工和真实可用工具 | 首读、候选、授权范围和回执 |
| 模型别名 | 采用已发布的本项目配置 | 可见模型与角色，个人配置单独管理 |
| Cursor Automations 与共享 issue 渠道 | [Benny 审阅模板](benny/README.md) 的宿主适配待验 | 实际连接器、目标、权限、来源与批准 |
| UI 或 CLI 驱动 | 检查 control-ui、control-cli 或经批准的等价工具 | 同一操作面的复验证据与回执 |
| 原生 PR 功能和 Bugbot | 现行 PR State、Babysit 与对应 Reference | 真实 repo、base、head、来源和回查 |

目标宿主安装见 [工作台说明](../../../workbench.md)。配置范围以实际发布的项目设置为准。
