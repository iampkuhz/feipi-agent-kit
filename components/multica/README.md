# Multica 工作区配置

## 按项目管理

从 Kit 根目录运行。第一次先发布共享角色和操作技能，再登记项目。日常用第一条命令检查即可。

```bash
./workbench multica projects
./workbench multica apply
./workbench multica projects --apply
```

第一条在线只读，显示当前流程、负责人、目标角色及待发布依赖。第二条按组选择，输入 `none` 可跳过无关升级。第三条输入新增项目序号，空格或逗号分隔，回车只更新已登记项目。确认一次后，工具先发布未绑定的「项目维护」流程，再按顺序逐项检查、切换和回读，运维自动排在最后。全程由管理员在空闲窗口执行，异常时停止后续项目。预览和取消都不会写入。

| 项目类型 | 使用的角色 | 接手方式 |
| --- | --- | --- |
| 研发 | 分析、实现、验证、协调 | 共用工程审查与交付，按阶段接手 |
| 日常及资讯 | 通用执行员 | Default，手动指派，保留独立调度 |
| 私有业务 | 项目维护员模板，每个项目沿用原身份 | 项目维护，Todo 交给当前项目负责人 |
| Kit 运维 | 独立运维维护员 | 同一维护流程，另执行全局审查要求 |

也可指定完整项目名称或 UUID。下面的示例只处理列出的项目。恢复命令一次仅接受一个已登记项目。

```bash
./workbench multica projects --apply "项目甲" "项目乙"
./workbench multica projects --restore "项目甲"
```

登记面向已有专属维护员、独立仓库和七步专属流程的私有项目。原 Todo 须交给本项目的唯一负责人。工具沿用 Agent 身份、授权、环境和历史，保留原指令中的项目限制及 Todo 的接手要求。不会创建项目、迁移工单、恢复归档或更换负责人。共享流程按当前负责人动态派发，调整负责人或资源前须另行核查。工程和 Default 项目只核对有效配置。

工具在当前 CLI profile 下的 `kit-projects-<工作区>.json` 保存本机私有约束和原始配置。故障后先核对已完成项、失败项及前态，排空任务后指定失败的项目名称续跑。未完成的记录不参与无参自动更新，首次预检被拒不会登记。恢复中断时仍用原恢复命令。需要恢复时按上面的命令回到登记前的技能、指令和项目流程。保留原技能、流程和本机记录，不清理共享对象。遇到计划外漂移先核查差异。

## 发布共享角色和技能

在运行本机 Multica daemon 的管理员终端执行 `./workbench multica apply`。同一 Multica 服务上的同一个 Workspace 只显示一行，可见工作区名称和连接它的 CLI profile。只有一个候选时直接使用，多个时按序号选择。同名时用 slug 或服务地址区分，仍无法区分时补显示标识末尾。

选定工作区后，命令依次列出工作区 Skill、Squad、Workflow 和 Agent。每类按序号对齐，可选项排在前面，`[-]` 表示跳过或受阻。每类回车接受默认选择，新建和升级默认勾选。输入 `all` 选中该类所有可选项，`none` 清空，也可以用空格或逗号分隔序号。升级显示为 `v3 → v4`，同版本或线上版本较新的对象会跳过。旧的同名 Agent 缺少 Kit 标记时，手动选「登记并升级」。已归档的 Agent 需要手动选择恢复。

已登记的 Agent 和已存在的工作区 Skill 可以供选中的配置复用。Squad 和 Workflow 引用同名但未登记的旧 Agent 时，先在 Agent 列表选择「登记并升级」。发布计划会列出由 Agent、Squad 或 Workflow 引入的新建依赖。新建 Agent 共用一个目标 Runtime。已有 Agent 默认沿用原绑定，并按该绑定同步本机 Skill 策略。只发布工作区 Skill、Squad 或 Workflow 时无需选择 Runtime。

Agent 列表同行显示当前 Runtime 名称。用同一组序号选出需要覆盖绑定的 Agent 后，为每个 Agent 单独选择目标 Runtime。只有一个可用候选时直接显示该目标。最终计划列出每个 Agent 的版本、原 Runtime 到目标 Runtime 的变化和 Skill 数量，确认后才写入。能显示颜色的终端会把状态词及其右侧的整行详情一起着色，灰色表示跳过，绿色表示升级，紫色表示覆盖。用 `NO_COLOR=1` 输出纯文本。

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
