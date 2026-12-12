# Multica 工程配置

所有仓库入口从 `./workbench multica` 进入。组件自己的声明和实现位于 `runtime/`，维护说明位于 `maintenance/`，验证环境和测试位于 `tests/`。

| 命令 | 职责 |
| --- | --- |
| `./workbench multica agent apply` | 按逐角色声明配置指定 runtime 的 Agent、工作区 Skill 和其他已声明能力 |
| `./workbench multica workflow apply` | 应用 Workflow 声明，可绑定指定项目 |
| `./workbench multica verify merge` | 只读检查 GitHub PR 的目标、已验 head 与实际合入提交 |
| `./workbench multica feitato prepare` | 在 Multica 本轮检出中准备项目固定版本的 Feitato Mode |

命令参数见各自的 `--help`。安装 Agent 或 Workflow 前，使用已登录的原生 Multica CLI，明确工作区与 runtime。通过 `--cli`、`--profile` 选择本机 CLI 与登录身份。默认工程角色引用工作区完整的 `feipi-multica-manage-tasks` Skill；先用原生 `multica skill import` 发布已审核的完整 Skill 包，再应用角色声明。

配置职责、逐角色字段、试验方式和审查文件见 [维护说明](maintenance/README.md)。使用 Managed Git 时，按 [项目启动说明](maintenance/managed-feitato.md) 绑定版本。
