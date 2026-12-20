# 文档导航

工作台命令从仓库根目录运行。用 `./workbench --help` 查看命令。

## 按任务查找

| 要做什么 | 从哪里开始 |
| --- | --- |
| 安装 OpenCLI、连接 Chrome | [三步开始](../README.md#opencli-快速开始) · [检查连接和登录](workbench.md#检查-opencli) · [版本选择](workbench.md#安装和升级版本) |
| 新 Mac 安装工具、桌面应用和 Shell 配置 | [Mac 安装指南](../components/mac/docs/setup.md) |
| 在 Alibaba Cloud Linux 3 安装和检查 Zsh、Neovim 和版本管理工具 | [Linux 终端](../components/linux/README.md) |
| 在新 Mac 重建 Podman 服务和登录自启 | [新 Mac 服务重建](setup-new-mac.md) |
| 安装或检查仓库配置 | [安装和检查](workbench.md#安装和检查) |
| 查看 `workbench` 参数 | [命令速查](workbench.md#命令与参数) |
| 手动配置凭据与复制项目文档 | [换机传输](workbench.md#换机传输) |
| 安装、发布或开发 Skill | [Agent 操作手册](agent-handbook.md) |
| 判断本地服务是否真的可用 | [服务验收指南](verification/README.md) |
| 部署或维护独立组件 | [Multica](../components/multica/README.md) · [OpenClaw](../components/openclaw/README.md) · [OpenClash](../components/openclash/README.md) |

## 维护参考

- 仓库目录职责、运行副本及扩展入口见 [架构说明](architecture/overview.md)。
- 仓库协作和工具操作要求见 [AGENTS.md](../AGENTS.md) 、[工具使用规范](governance/tool-usage.md)与 [Skill 布局与分发](governance/skill-layout.md)。
- Pstack 项目记录见[上游](maintenance/pstack/upstream.md)、[迁移收尾待办](maintenance/pstack/skill-migration-followups.md)和[审阅台账](maintenance/pstack/file-review-register.md)。显式调用 `$feipi-pstack-migrate-agent-skills-tmp` 启动或恢复总控。单文件在对应会话处理、交审及接收反馈，全局进度、配对与版本持续记入 Git 跟踪的审阅台账。
- 专项文档包括 [家庭健康 Skill](family-health-skill.md)、[Multica 项目管理 Skill 设计](multica-project-skill.md) 和 [专利交底 Skill 维护记录](maintenance/feipi-patent-generate-innovation-disclosure.md)。
- 工作台早期的来源、取舍和实机结果见 [实施记录](workbench-plan.md) 与 [实机验收记录](workbench-validation.md)。现行命令以 [工作台手册](workbench.md) 为准。
