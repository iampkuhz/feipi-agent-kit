# Multica 工作区配置

## 项目维护 v2

用 `./workbench multica maintenance preview` 离线核查角色与流程。v2 由独立 Workflow 的 Todo 向当前项目负责人提供执行指令。v1 和既有 Agent、Skill、调度保持原样。按[项目维护 v2 操作与验收](maintenance/maintenance-v2.md)核对单项目预览、异常、分批发布和回退。

## 跨项目受理需求

在 Chat 选 **Multica Requirements Manager**（需求管理员）。可在输入框的「+」指定项目，或直接写项目全名、项目链接或工单编号。开场提示只填入草稿，可以编辑后再发。

| 你可以这样说 | 预期结果 |
| --- | --- |
| 这个参数还有必要吗？先聊聊。 | 只读核对，分开写现状和建议。 |
| 把这个想法先记下来，不开工。 | 查重，无重复时仅登记。 |
| 补充刚才那张卡，原件要保留，不用启动。 | 定位唯一原卡，静默补充，不另派。 |
| 推进这张卡，先给方案，不要实施。 | 写明停点，再按当前项目流程提交，核对接手人和执行记录。 |

在 Kit 根运行 `./workbench multica apply`，选中需求管理员及缺失依赖，核对最终计划后确认。该角色不加入工程小队或任何工作流，无须逐个项目登记。只为安装此入口时，清空无关选项，保留既有角色和流程。部署后在新聊天中验证，不能用快速建卡的默认指派代替项目接手。

[需求管理](../../skills/collaboration/feipi-multica-manage-requirements/SKILL.md)负责受理和提交，按需调用[需求定义](../../skills/collaboration/feipi-requirements-define-scope/SKILL.md)整理内容，交给[平台操作](../../skills/collaboration/feipi-multica-operations/SKILL.md)写入并读回。需求管理员可以查阅相关资料，具体实施和交付仍由原项目负责。

两个新包的 `install-scope: project` 使用户级批量安装跳过它们，避免从本机默认带给其他 Agent。工作区挂载仍由本角色声明控制。通用需求定义也可以单独安装在其他项目中。

撤回入口前，先查实际新增对象、引用和运行。确认可停用时归档本次新增的 Agent。两个新包仅在没有其他消费者且获准删除时清理，保留共用的平台操作包和原卡历史。回退 Git 提交不会移除线上对象，`projects --restore` 只用于恢复项目登记。

## 按项目管理

在 Kit 根目录运行 `./workbench multica projects`，只读核对当前工作区。看到全部「一致」就可以结束。

| 表格列 | 读法 |
| --- | --- |
| 项目全名 | Multica 中的原名。「·」前的分类文字不决定角色和路由。命令行按全名或 UUID 定位项目。 |
| 当前工作流 | 项目正在使用的流程。只有需要变更的项目才会在表格下方列出前后差异。 |
| 接手方式或负责人 | 专属维护员显示实际名称，其他项目按阶段或手动指派。 |
| Kit 角色 | 维护员使用的角色模板，或共享的执行角色。窄屏会将这一列显示为分组标题。 |
| 核对结果 | 「一致」表示该类项目的检查通过。「待发布」用 `./workbench multica apply` 处理共享角色或工程流程。「可登记」「待更新」用 `./workbench multica projects --apply` 处理。「待续办」须指定中断的项目。 |

专属维护项目核对原负责人、项目资源、角色指令、技能挂载和维护工作流。工程项目核对四席、工程步骤和路由，Default 项目检查手动指派条件和通用执行员。配置检查不会派发测试工单。

第一次使用时先发布缺失的共享角色和技能，再登记项目。运行 `./workbench multica projects --apply`，按提示输入需要新增的项目序号，空格或逗号分隔，回车只更新已登记项目。确认后，工具先发布未绑定的「项目维护」流程，再逐项检查、切换和回读。异常时停止后续项目。

**执行顺序**由本次选项决定。多项目变更时，工具把角色键为 `multica-operator` 的项目排在最后，避免在其他项目切换前先改变负责共享配置的运维入口。其余项目保持选定的相对顺序。该规则在 `runtime/lib/projects.py` 的批次排序中维护，无需给项目设置优先级。只读检查和单项目操作不显示批次顺序。

| 项目类型 | 使用的角色 | 接手方式 |
| --- | --- | --- |
| 研发 | 分析、实现、验证、协调 | 共用工程审查与交付，按阶段接手 |
| 日常及资讯 | 通用执行员 | Default，手动指派，保留独立调度 |
| 私有业务 | 项目维护员模板，每个项目沿用原身份 | 项目维护，Todo 交给当前项目负责人 |
| Kit 运维 | 独立运维维护员 | 同一维护流程，另执行全局审查要求 |

也可指定完整项目名称或 UUID。下面的示例只处理列出的项目。

```bash
./workbench multica projects --apply "项目甲" "项目乙"
```

登记面向已有专属维护员、独立仓库和七步专属流程的私有项目。原 Todo 须交给本项目的唯一负责人。工具沿用 Agent 身份、授权、环境和历史，保留原指令中的项目限制及 Todo 的接手要求。不会创建项目、迁移工单、恢复归档或更换负责人。共享流程按当前负责人动态派发，调整负责人或资源前须另行核查。工程和 Default 项目只核对有效配置。

### 撤销一个项目的 Kit 登记

适用于误登记、切换后发现新配置不适用，或决定退回原来的专属流程。临时网络中断后，如仍要完成切换，先排查中断原因，再指定原项目执行 `projects --apply` 续跑。未完成的记录不参与无参自动更新。

```bash
./workbench multica projects --restore "项目甲" --preview
./workbench multica projects --restore "项目甲"
```

第一条只读显示影响。第二条先展示变更，确认后恢复**首次登记前**的 Agent 描述、指令、工作区技能挂载和原工作流绑定。完成后移除本机该项目的登记与恢复记录，其他项目和共享对象保留。负责人、Runtime、权限、环境、Git、业务数据、历史工单和执行记录均保持原样。该操作无法撤销已跑过的任务，也不能选择任意历史版本。只输入 `projects --restore` 会显示帮助。

原始记录位于当前 CLI profile 下的 `kit-projects-<工作区>.json`，仅限本机使用。一次只能恢复一个有记录的项目，原技能和流程必须仍可用。遇到配置漂移先核查差异，若需迁移工单会停止。恢复中断后仍用原恢复命令续跑。

## 发布共享角色和技能

在运行本机 Multica daemon 的管理员终端执行 `./workbench multica apply`。同一 Multica 服务上的同一个 Workspace 只显示一行，可见工作区名称和连接它的 CLI profile。只有一个候选时直接使用，多个时按序号选择。同名时用 slug 或服务地址区分，仍无法区分时补显示标识末尾。

选定工作区后，命令依次列出工作区 Skill、Squad、Workflow 和 Agent。每类按序号对齐，可选项排在前面，`[-]` 表示跳过或受阻。每类回车接受默认选择，新建和升级默认勾选。输入 `all` 选中该类所有可选项，`none` 清空，也可以用空格或逗号分隔序号。升级显示为 `v3 → v4`，同版本或线上版本较新的对象会跳过。旧的同名 Agent 缺少 Kit 标记时，手动选「登记并升级」。已归档的 Agent 需要手动选择恢复。

已登记的 Agent 和已存在的工作区 Skill 可以供选中的配置复用。Squad 和 Workflow 引用同名但未登记的旧 Agent 时，先在 Agent 列表选择「登记并升级」。发布计划会列出由 Agent、Squad 或 Workflow 引入的新建依赖。新建 Agent 共用一个目标 Runtime。已有 Agent 默认沿用原绑定，并按该绑定同步本机 Skill 策略。只发布工作区 Skill、Squad 或 Workflow 时无需选择 Runtime。

### 切换执行机或同步本机技能

Runtime 是运行 Agent 的执行机。当前发布器只支持本机 daemon 连接到所选工作区的在线 Codex Runtime。选择 Agent 前会列出它当前的执行机和可切换目标，排除当前绑定。没有替代机时自动跳过。若只有一个替代目标，选中 Agent 后直接把该目标放入确认计划。多个目标按 Agent 分别选择。回车默认保留原绑定。

若只需重新应用原执行机上的本机技能启用与禁用策略，单独运行 `./workbench multica apply --sync-runtime-skills`，按序号选择已登记且版本相符的 Agent。此命令不发布共享配置，不切换 Runtime，也不改工作区挂载。

最终计划列出每个 Agent 的版本、原 Runtime 到目标 Runtime 的变化和 Skill 数量，确认后才写入。能显示颜色的终端会把状态词及其右侧的整行详情一起着色，灰色表示跳过，绿色表示升级，紫色表示覆盖。用 `NO_COLOR=1` 输出纯文本。

核对最终计划，输入 `y` 或 `yes` 后开始写入。回车或输入 `n` 会取消发布。发布回执按名称显示处理结果。运行 `./workbench multica apply --preview` 可以离线查看角色声明和完整 Skill 策略。

专属维护流程的登记与更新使用上面的项目命令。更新配置后，用 `multica project workflow get <项目> --output json` 读回项目实际使用的 Workflow，逐席核对接手顺序、接收者和前进／退回路线，记录部署版本和读回结果。用 `multica squad list --output json` 查 Squad UUID，随后用 `multica squad get <Squad UUID> --output json` 查负责人、说明和版本，用 `multica squad member list <Squad UUID>` 查成员及职责。换列、建卡、评论与交付按 [Multica 平台操作 Skill](../../skills/collaboration/feipi-multica-operations/SKILL.md) 执行。

建卡和维护 Description 从平台操作 Skill 根读 `templates/task.md`，短进展读 `templates/progress.md`。进入工程 Workflow 后，各席先完整读共享 Worker，再完整读本席入口和命中的 Playbook。办理工单时调用平台操作 Skill，从同一包根读本席交接模板，静默发布并读回交接后再换列。分析席维护当前任务约定。未产出的材料由对应产出席在可取回时交接，必需缺项写明负责人和恢复条件。

协调席受托在工程 Workflow 项目建卡时，默认直接建为 Todo，由 Workflow 在建卡时派发给分析席。明确只登记或延期且未指定起始状态时用 Backlog。工单间前置保留原阶段，登记原生关系。已授权但受其他外部条件阻碍时进入 Blocked，记录缺项、原阶段、接手人和恢复条件。

## 工程依赖与异常接手

四席共用[等待与接手](../../skills/collaboration/feipi-multica-operations/references/engineering-waits.md)。在 Mac 或 Linux 上从 Kit 根运行下列只读检查，沿用目标工作区的官方 CLI 和现有身份。交互时可传 `--profile`。不需要常驻服务、本地数据库或定时扫描。

```bash
python3 skills/collaboration/feipi-multica-operations/scripts/project.py handoff "$issue" --project-id "$project_id"
```

项目排查先查 `issue list --blocked`，再按卡号核对。写入依赖由平台事务校验，平台不保证发现未登记的文字约定。共享 Runtime 保持原配置。必须串行的独立试点可在核实所有试点席都绑定专用执行机后，用 `multica runtime concurrency "$dedicated_runtime_id" 1` 限制总并发。单席上限不保证跨席串行。

部署前运行 `bash skills/collaboration/feipi-multica-operations/tests/run.sh` 和 `./workbench multica apply --preview`。安装后核对四席工作区包及实际流程，隔离卡验收须覆盖无负责人、前置取消、拒绝反向依赖、失败后继、父 Run 终态及子卡真实接手。仅凭静默换列、检查提示或脚本通过不能认定已经恢复。

调度采用 [OpenAI Symphony](https://github.com/openai/symphony/blob/main/SPEC.md) 的按当前状态和执行名额重新判定，参考 [Inngest 的事件等待](https://www.inngest.com/docs/durable-execution/durable-agents/human-in-the-loop) 释放等待期间的计算资源。具体实现复用 Multica [原生关系校验](https://github.com/multica-ai/multica/blob/v0.15.0/server/migrations/746_issue_blocker_rules.up.sql)和[单卡唤醒](https://multica.ai/docs/issue-wakeups)。

[配置维护](maintenance/README.md) · [Agent 字段示例](maintenance/agent.example.jsonc)
