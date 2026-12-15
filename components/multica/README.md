# Multica 工程配置

在运行本机 Multica daemon 的管理员终端执行 `./workbench multica apply`。同一 Multica 服务上的同一个 Workspace 只显示一行，可见工作区名称和连接它的 CLI profile。只有一个候选时直接使用，多个时按序号选择。同名时用 slug 或服务地址区分，仍无法区分时补显示标识末尾。

选定工作区后，命令依次列出工作区 Skill、Squad、Workflow 和 Agent。每类按序号对齐，可选项排在前面，`[-]` 表示跳过或受阻。每类回车接受默认选择，新建和升级默认勾选。输入 `all` 选中该类所有可选项，`none` 清空，也可以用空格或逗号分隔序号。升级显示为 `v3 → v4`，同版本或线上版本较新的对象会跳过。旧的同名 Agent 缺少 Kit 标记时，手动选「登记并升级」。已归档的 Agent 需要手动选择恢复。

已登记的 Agent 和已存在的工作区 Skill 可以供选中的配置复用。Squad 和 Workflow 引用同名但未登记的旧 Agent 时，先在 Agent 列表选择「登记并升级」。发布计划会列出由 Agent、Squad 或 Workflow 引入的新建依赖。新建 Agent 共用一个目标 Runtime。已有 Agent 默认沿用原绑定，并按该绑定同步本机 Skill 策略。只发布工作区 Skill、Squad 或 Workflow 时无需选择 Runtime。

Agent 列表同行显示当前 Runtime 名称。用同一组序号选出需要覆盖绑定的 Agent 后，为每个 Agent 单独选择目标 Runtime。只有一个可用候选时直接显示该目标。最终计划列出每个 Agent 的版本、原 Runtime 到目标 Runtime 的变化和 Skill 数量，确认后才写入。能显示颜色的终端会把状态词及其右侧的整行详情一起着色，灰色表示跳过，绿色表示升级，紫色表示覆盖。用 `NO_COLOR=1` 输出纯文本。

核对最终计划，输入 `y` 或 `yes` 后开始写入。回车或输入 `n` 会取消发布。发布回执按名称显示处理结果。运行 `./workbench multica apply --preview` 可以离线查看角色声明和完整 Skill 策略。

项目绑定是单独的平台操作。在同一工作区用 `multica workflow list --output json` 按名称查已发布的 Workflow UUID，再用 `multica project workflow set <项目> <Workflow UUID>` 绑定。更新配置后，用 `multica project workflow get <项目> --output json` 读回项目实际使用的 Workflow，逐席核对接手顺序、接收者和前进／退回路线，记录部署版本和读回结果。用 `multica squad list --output json` 查 Squad UUID，随后用 `multica squad get <Squad UUID> --output json` 查负责人、说明和版本，用 `multica squad member list <Squad UUID>` 查成员及职责。换列、建卡、评论与交付按 [Multica 项目与任务协作 Skill](../../skills/collaboration/feipi-multica-manage-tasks/SKILL.md) 执行。

建卡和维护 Description 从工单协作 Skill 根读 `templates/task.md`，短进展读 `templates/progress.md`。进入工程 Workflow 后，各席先完整读共享 Worker，再完整读本席入口和命中的 Playbook。办理工单时调用工单协作 Skill，从同一包根读本席交接模板，静默发布并读回交接后再换列。分析席维护当前任务约定。未产出的材料由对应产出席在可取回时交接，必需缺项写明负责人和恢复条件。

协调席受托在工程 Workflow 项目建卡时，默认直接建为 Todo，由 Workflow 在建卡时派发给分析席。明确只登记或延期且未指定起始状态时用 Backlog。已准备推进但有具体外部条件挡住当前工作时进入 Blocked，记录缺项、负责人和恢复条件。

## 待人工审核

打开工程项目看板的「待人工审核」列。标题区分发布、PR 和验收，首屏第一条链接直达决定页面。只处理指定给自己、当前候选仍一致的请求。以原系统操作为准，拖动卡片不会批准发布。

协调席先核实审核人、候选和真实请求。在原卡写明操作链接、要做的决定、验证证据与后果后静默入列。普通 CI、上游依赖和 Agent 独立验证留在原阶段。人工列不配接手人，不是常规自动路由的下一步。结果确认后在原卡记录凭据并撤下旧请求，原执行方继续核验交付，有拒绝或候选变化时重新验证。不能把 GitHub 的 waiting 字样当成审批请求。

可用私有工作区视图按工程项目和该状态汇总，显示子卡。配置按名称查工作区实际状态键，禁止硬编码系统派生的 started 序号。新增无入向路由的自定义列随工作流一起保存，避免通过单独新建状态改变默认看板。详见 [Multica 工作流](https://multica.ai/docs/workflows) 和 [GitHub 部署审核](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments)。

[配置维护](maintenance/README.md) · [Agent 字段示例](maintenance/agent.example.jsonc)
