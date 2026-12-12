# Multica 工程配置

所有仓库入口从 `./workbench multica` 进入。组件自己的声明和实现位于 `runtime/`，维护说明位于 `maintenance/`，验证环境和测试位于 `tests/`。

| 命令 | 职责 |
| --- | --- |
| `./workbench multica skill apply` | 发布并读回 Kit 声明的工作区 Skill |
| `./workbench multica issue configure/create/review/close` | 安装工程字段、一次建卡并关掉 PR 自动结卡、按合入证据结卡 |
| `./workbench multica agent apply` | 按逐角色声明配置指定 runtime 的 Agent、工作区 Skill 和其他已声明能力 |
| `./workbench multica workflow apply` | 应用 Workflow 声明，可绑定指定项目 |
| `./workbench multica verify merge` | 只读检查 GitHub PR 的目标、已验 head 与实际合入提交 |
| `./workbench multica feitato prepare` | 为单独启用 Mode 的项目准备其固定版本 |

命令参数见各自的 `--help`。安装 Agent 或 Workflow 前，使用已登录的原生 Multica CLI，明确工作区与 runtime。通过 `--cli`、`--profile` 选择本机 CLI 与登录身份。默认工程角色的 Skill、触发条件和禁止名单在各角色声明中维护。先用原生 `multica skill import` 发布相应的完整 Skill 包。应用 Agent 时还需用服务的管理员凭据读执行机 Skill 清单并下发禁用项。

配置职责、逐角色字段、试验方式和审查文件见 [维护说明](maintenance/README.md)。单独启用 Feitato Mode 的项目按 [项目启动说明](maintenance/managed-feitato.md) 绑定版本。
