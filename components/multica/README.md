# Multica 工作区配置

## 生产发布验收

管理员在连接目标工作区的设备、与远程 main 一致的干净 Kit 主干运行一次命令。多个工作区时先按名称与 ID 选定一个。

```bash
./workbench multica apply
```

在发布范围中按回车或选 1，先查看全部在用项目的计划。有变更时输入 `y` 或 `yes` 才会写入，回车、拒绝或输入中断均取消。确认后复查主干与配置，若有变化则停止。无变更时直接继续验收。

首次安装、手动选择组件或更换执行机时选 2，见[按组件发布](#发布共享角色和技能)。这个范围按选择写入并回读，不代表全量验收通过。

全量升级的五个阶段如下。

1. **盘点。** 以实际工作流和角色身份识别全部在用项目，逐文件核对工作区受管包，列出工作流、角色、并发、小队和本机项目入口差异。清点原卡、执行、唤醒和调度。由工作流决定能否归版。
2. **分批更新。** 操作包单独发布，查回实际文件与回执后再更新依赖项。只更新原角色的版本、指令、开场提示和声明的并发值。保留未声明的现场值及原执行机、权限和绑定。未确认角色、未知同版改动、额外文件、超容量、状态迁移与不兼容的等待会阻断相关批次。可独立执行的批次继续。原卡、工作区或主干在发布中变化时停止写入。
3. **独立验收。** 在平台重读工作流、版本、状态和处理人、共享角色与工程小队、技能绑定、文件哈希、执行机、本机策略和项目脚本，复核历史等待。
4. **功能测试。** 逐项目调用只读路由，工程项目允许归版，普通项目须拒绝。写入用例在隔离环境回放，覆盖父卡复用、回填、关闭、Delivery、原帖、嵌套回复与重复事件。隔离结果单列，不推断真实业务已发布。
5. **重新盘点。** 从线上重新获取计划。新增、更新、删除、状态迁移、未核实和阻断必须全部为零。只有最后的汇总成功才算完成。没有差异也要跑完整条路径。

### 分步放行和诊断

全量升级只在写入前确认一次，随后自动执行余下阶段。需要在阶段之间停下时，按顺序使用下表。只执行已放行的阶段。不要从第一步开始重放已经生效的写入。

| 阶段 | 单独命令 | 完成条件 |
| --- | --- | --- |
| Plan | `./workbench multica plan` | 返回主干提交和本次计划摘要，允许存在可处理差异，未核实与阻断为零 |
| Apply | `./workbench multica apply --deploy-plan "$digest"` | 用已确认的完整摘要重新比对，漂移时停止。每批回读，保留私有前态与结果，停在验收前 |
| Verify | `./workbench multica verify` | 从生产独立取件，所有在用项目逐一通过 |
| Test | `./workbench multica test` | 线上只读路由和隔离回放分别通过，原卡、原运行与调度无变化 |
| 最终 Plan | `./workbench multica plan --final` | 独立重新盘点，任何残留差异均返回非零 |

#### 阅读计划

`./workbench multica plan` 只读访问工作区，表格只列待变更的对象。四席版本和动作完全相同时合并展示，总计仍按四个角色计算。黄色表示升级，青色表示同版更新，绿色表示新增。未变项在展开时显示为浅灰色。阻断项单独报错并返回非零。终端每秒刷新当前进度。每个阶段结束时立即保留一行计数和耗时，剩余阶段在下一行继续刷新。重定向时进度按阶段和每十秒写入标准错误，标准输出保留无色计划。设置 `NO_COLOR=1` 可关闭颜色。

- `./workbench multica plan --timing` 为本次扫描列出阶段耗时、工作区 CLI 调用及重试次数。计数包含重试，不含启动时的工作区发现、Git 和本机 HTTP 查询。并行阶段的耗时有重叠，总耗时取实际经过时间。
- `./workbench multica plan --verbose` 展开对象、范围、原执行、唤醒和完整摘要。普通输出显示前 12 位供辨认。
- `./workbench multica plan --history` 只读取本机最近 20 条成功盘点，可叠加 `--timing` 和 `--verbose`。分步部署前用 `./workbench multica plan --history --verbose` 按工作区、主干和短摘要找回已确认的完整摘要，不必重跑。历史位于 `~/.local/state/feipi-workbench/multica-plan/`，只记工作区名称、摘要、范围数量与计时，不含卡片正文、执行标识或凭据。历史不参与授权或比对。候选预演不记入正式历史。

每个项目的一份资源清单同时用于路由、指纹和本机入口。小队版本与成员核对共用同一批取件。标准库线程池并行处理独立项目、包及卡片，等待登记较多的卡片优先。General 的首组原件只用一次，确认时重新读取。初查与复查独立分页获取全量工单，逐张未关闭卡核对运行和唤醒。写入仍按依赖顺序执行。

计划摘要绑定工作区、远程主干、配置、角色、本机入口、包清单以及受保护记录。依赖事件的下次探测时间由服务端滚动维护。定时唤醒按原时间核对。部署仅在有变更时于本机 profile 旁创建私有回执目录。不要把其中的配置或原始记录发布到仓库。

命令返回非零时按输出核对原对象和未确认回执。处理阻断后重跑同一命令，已一致的配置跳过写入。命令不会自动回退已完成的批次。工作区没有在用项目、仅展示项目或证据不全不能通过。需要排查时可单独使用 `apply --plan` 查看线上差异、`verify` 核对配置、`apply --preview` 查看本地声明。首次装配、选装和换绑在 `apply` 中选 2。完成后再次运行 `apply`，选 1 做全量升级与验收。

同版包自动更新须有原工作区同 ID、同修订和同清单的发布回执。需求定义和需求管理包继续按各自来源与摘要约束处理。在途运行或等待涉及已挂载包时，只允许仅版本行变化，或发布代码中经审查的操作包完整摘要组合。其他版本保留现场并报告差异。General 原帖迁移规则见[原帖兼容](maintenance/general.md#general-v1-原帖跨到-v2)。

回归运行 `python3 -B -m unittest discover -s components/multica/tests -p 'test_release*.py'`。

## 官方 Cloud 和本机 daemon

本机只负责连接与执行。Kit 的 [General](runtime/config/workflows/general.json) 是唯一通用声明。[工程流程](runtime/config/workflows/engineering.json) 由四席依次处理，交付列显示为 Delivery。交付列只接受键 `delivery`，原有目录和历史由受管迁移单独核验。通用任务在原卡进入 In Review 验收。整理会议纪要时使用会议标识查重，按约定归档并读回，再在原卡结案。

用 [路由声明](runtime/config/routes.json) 核对角色与资源，用 [自动化声明](runtime/config/automations.json) 监测既有暂停任务。私有项目清单和凭据留在工作区执行机。发布、异常恢复、巡检与回退见[操作手册](maintenance/general.md)。

在另一台设备并用时看[独立试跑](maintenance/device.md)。用 `./workbench multica device` 预览，按需加入工程四席。原设备角色继续处理原卡。

## 跨项目受理需求

在 Chat 选 **Multica Requirements Manager**（需求管理员）。可在输入框的「+」指定项目，或直接写项目全名、项目链接或工单编号。开场提示只填入草稿，可以编辑后再发。

| 你可以这样说 | 预期结果 |
| --- | --- |
| 这个参数还有必要吗？先聊聊。 | 只读核对，分开写现状和建议。 |
| 把这个想法先记下来，不开工。 | 查重，无重复时仅登记。 |
| 补充刚才那张卡，原件要保留，不用启动。 | 定位唯一原卡，静默补充，不另派。 |
| 推进这张卡，先给方案，不要实施。 | 写明停点，再按当前项目流程提交，核对接手人和执行记录。 |

在 Kit 根运行 `./workbench multica apply` 并选 2，选中需求管理员及缺失依赖，核对最终计划后确认。该角色不加入工程小队或任何工作流，无须逐个项目登记。只为安装此入口时，清空无关选项，保留既有角色和流程。部署后在新聊天中验证，不能用快速建卡的默认指派代替项目接手。

[需求管理](../../skills/collaboration/feipi-multica-manage-requirements/SKILL.md)负责受理和提交，按需调用[需求定义](../../skills/collaboration/feipi-requirements-define-scope/SKILL.md)整理内容，交给[平台操作](../../skills/collaboration/feipi-multica-operations/SKILL.md)写入并读回。需求管理员可以查阅相关资料，具体实施和交付仍由原项目负责。

两个新包的 `install-scope: project` 使用户级批量安装跳过它们，避免从本机默认带给其他 Agent。工作区挂载仍由本角色声明控制。通用需求定义也可以单独安装在其他项目中。

撤回入口前，先查实际新增对象、引用和运行。确认可停用时归档本次新增的 Agent。两个新包仅在没有其他消费者且获准删除时清理，保留共用的平台操作包和原卡历史。回退 Git 提交不会改动线上对象。

## 研发版本

需求管理员按实际工程流程和已确认的目标版本归类。仅登记时不会开工。未确定版本的需求先保留在原卡，独立补丁正常交付。General 和其他审查流程即使项目名带「研发」也不启用。

同版复用未指派的 Backlog 父卡和唯一发布子卡。只更新执行子卡。发布席核实必需交付、独立验收、实际发布及安装结果后，在同一轮补齐父卡并关闭。可选项独立保留。登记和验收见[研发版本规约](../../skills/collaboration/feipi-multica-operations/references/engineering-release.md)。受管发布先核对完整包和实际绑定，再按工程流程升级门禁启用。

## 让多个项目共用一个维护员

仓库项目使用 project-maintainer，运维沿用独立的 multica-operator，日常与资讯复用 General Task Executor。只有 Todo 触发项目负责人。发布 Agent 与工作区技能用 ./workbench multica apply。接管原流程时通过 maintenance plan、release 和 routes 进行预览和单项目切换。

私有仓库在项目中登记授权范围、验收要求与独立副本。用 ./workbench multica projects --prepare 加项目全名安装该项目的 project-run。只让合成工单验证接手与目录，不改历史指派。

### 查看现状

`./workbench multica projects` 只读显示所有项目，也可列出多个全名或 ID。核对失败返回非零。表格展示平台当前配置，不能表示某个项目应当选择什么角色。

| 结果 | 含义 |
| --- | --- |
| 一致 | 已核对受管的角色、指令、技能和流程。共享项目维护员还检查本机独立入口，运维角色保留原有身份和保护字段检查。 |
| 手动指派 | 默认流程没有自动接手动作，不预设执行员。 |
| 仅展示 | 显示平台当前选择，不假定外部角色或自定义流程由 Kit 管理。 |
| 待发布或具体错误 | 核对工作区声明或该项目本机资源。角色定义用 apply 发布，项目关联按手册分批处理。 |

工程项目以实际 Workflow 的四个接手席位为准。同一工作区的标准角色可以使用不同的本机 daemon 连接。逐个 profile 重新读取服务地址、设备身份和执行机清单。设备或服务更换后，旧清单失效。独立设备流程只核对带对应设备标记的角色和 Runtime，允许该设备在另一台机器上。若项目使用本机目录，资源所在的 daemon 须与执行机相符。核对只读取设备标识，不打开项目目录。

- **待核对时先看差异明细。** 区分未绑定、不可见、离线、设备不符和无法查询。Cloud 与本机 daemon 均报告执行机版本时会比对两者。独立远端设备依据 Cloud 在线状态、设备标记和资源核对，不能据此推断任务已经运行。
- **工作区技能查到文件级别。** 核对启用状态、名称和 ID，并按发布时的文件集比较 Cloud 的 SHA-256 摘要，包含版本文件和同版修订。每个不同的技能在本次命令中只取一次元数据。不读取线上正文，不回写发布回执。本机技能启禁策略仍走单独的同步流程。
- **并发上限只报告差异。** 声明有值时显示现场覆盖，未指定时保留平台选择。独立设备角色按上限 1 核对。核对不会发布配置或切换绑定。

原来的 `projects --apply` 和 `projects --restore` 会改写项目关联，现已停用。旧快照保留在本机，不再用于选择业务项目负责人。迁移、验收和回退见[维护手册](maintenance/README.md#共享维护员的项目环境)。

## 发布共享角色和技能

在运行本机 Multica daemon 的管理员终端执行 `./workbench multica apply` 并选 2。同一 Multica 服务上的同一个 Workspace 只显示一行，可见工作区名称和连接它的 CLI profile。只有一个候选时直接使用，多个时按序号选择。同名时用 slug 或服务地址区分，仍无法区分时补显示标识末尾。

进入按组件选择的范围后，命令依次列出工作区 Skill、Squad、Workflow 和 Agent。每类按序号对齐，可选项排在前面，`[-]` 表示跳过或受阻。每类回车接受默认选择，新建、升级和查回默认勾选。输入 `all` 选中该类所有可选项，`none` 清空，也可以用空格或逗号分隔序号。升级显示为 `v3 → v4`，线上较新时不降级。工作区 Skill 同版本还要核对实际内容。旧的同名 Agent 缺少 Kit 标记时，手动选「登记并升级」。已归档的 Agent 需要手动选择恢复。

已登记且未归档的 Agent 和核对一致的工作区 Skill 可以复用。选中的 Squad 或 Workflow 缺少可用角色时，命令会列出该项所缺的 Agent、版本和原因。请先核实同名角色的归属，尤其是来自其他用途的 Agent。

- **补齐依赖。** 确认所列角色都应由 Kit 管理后输入 `add`。最终确认发布后会更新这些角色的配置和技能，并恢复其中已归档的角色。重名冲突等不可选项须先解决，再重新运行命令。
- **跳过当前项。** 输入 `skip` 只跳过提示中的 Squad 或 Workflow，其他已选项会保留。核对跳过清单和剩余变更后，再决定是否部分发布。
- **取消整次发布。** 在缺少角色的提示处按回车即可取消，不会写入。若只想登记其中几个角色，重新运行命令，在 Agent 列表按序号选择。

发布计划会列出自动补入的新建依赖和手动补选的角色。新建 Agent 共用一个目标 Runtime。已有 Agent 默认沿用原绑定，并按该绑定同步本机 Skill 策略。只发布工作区 Skill、Squad 或 Workflow 时无需选择 Runtime。

### 核对工作区 Skill 和查回导入

1. **先看实际发布包。** 计划显示文件数和 SHA-256 清单摘要前 12 位。摘要覆盖打包后的路径、入口和全部 UTF-8 附件，包含空文件。版本只决定升级方向。同版有差异时先核对来源。操作包从已验主干运行 `./workbench multica apply --refresh-platform-skill` 显式刷新，线上独有文件仍会拦截覆盖。需求管理包 v2 的研发归版、首个计划窗口与跨阶段耗尽修订单独使用 `./workbench multica apply --refresh-requirements-skill`，只接受原包到指定目标的完整摘要，不能合批或反向覆盖。
2. **确认后重新比对。** 源包或工作区对象变化会中止写入。导入回执与 `skill get --with-content` 的实际内容须一致。准备绑定的依赖会再次读回，未选中的旧版本也不能直接挂载。已确认的包逐个保留回执。相同服务、工作区、对象、更新时间和本地摘要才可复用，只有版本号的旧回执须重新读取内容。写前核对时，若发现远端内容失配或无法确认原对象，命令会撤下该包的成功回执，下次预览重新取件。
3. **中断后从原环境查回。** 保留原 profile 旁的 `kit-skill-releases-<工作区>.json`。回到同一服务、工作区和已验 Kit 提交，重开 `./workbench multica apply` 并选 2。若上次结果与目标一致，单选「查回」并取消其他变更，确认后只补本地回执。若同时选了其他包的导入，命令会在这些导入结束后再按预览时的 ID 核对待查包。对象、修订和内容仍一致才补回执，即使没有选择 Agent 也要核对。查回不能证明是谁写入了相同内容。随后另核对仍需处理的角色和绑定。
4. **查不回就停。** 对照原对象 ID、修订、实际文件和提交前留存的前态。对象消失、改名、被替换或内容不同，保留待查记录，先核实写入结果和并发变化。不要删回执重试。只有证实请求未落地或已安全恢复，并确认没有并发变更后，才由发布方归档该项待查记录、重新预览。必要时按原受管流程恢复已验前态，逐包和逐项绑定复核。CLI 导入不支持按预期修订原子覆盖，本机锁无法阻止其他终端写入 Cloud。

**升级任何已有 Workflow 前，先核实操作包。** General 由项目负责人接手，工程流程可能复用四席。即使没选 Agent 或看不到关联项目，也要核对 `feipi-multica-operations`。首次创建仍可单独预建 General。设备工程流程升级前也要复核同一操作包，已有可见关联时继续按原规则暂停。

Multica 0.15.0 的[流程接口只返回可见项目](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/issue_workflow.go#L152-L182)，[管理员也受私有项目成员资格限制](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/projectaccess/projectaccess.go#L5-L9)。列表和详情的项目集合必须一致，字段缺失或关联变化时先查回原流程。两端都返回 `project_ids=[]` 也无法证明流程无人使用。

- **缺包时先单独发布。** 新包会有新 ID，须核对接手人已启用该包，再重新预览流程。已有包可以先单独升级或查回，允许合批时也须明确选择。流程不会代选新包、改绑负责人或强制覆盖。线上版本较高时核实 Kit 来源，不降级。同版差异按上文先核对来源。
- **确认后和每次更新前都要取件。** 例如只有 v15 时，单独将已有 General 升到 v2 会停止。单独发布 v16 后，再选 General 应只更新原 ID 一次。复跑无变更。覆盖完整文件清单、对象 ID 和修订，不能用相同时间戳的旧回执放行。中途漂移即停批，先查已完成的步骤，不重放整批。

这里借鉴 [OpenAI Skills 的版本可用性检查](https://developers.openai.com/api/docs/guides/tools-skills#wait-for-an-uploaded-version)。该接口面向托管 shell。Kit 在 Multica CLI 0.15.0 下用工作区实包与本地发布清单核对，无法把远端读取与流程更新合成一个原子操作。实际接手人的启用绑定仍按上文用 `./workbench multica projects` 核实。

**有未消费的原帖需要接管时，操作包单独发布或查回。** 不与其他包、席位或流程合批。写回执前重读原操作包、流程列表和详情，按当前步骤、指纹与项目关联重新核对原帖。待查记录只保存接管条件的摘要。指纹撤销、关联变化或无法读回时保留待查，不重发。恢复时须先核实原接管条件。随后单独切换流程时也会重新取件，避免只凭旧回执放行。

### 切换执行机或同步本机技能

Runtime 是运行 Agent 的执行机。当前发布器只支持本机 daemon 连接到所选工作区的在线 Codex Runtime。选择 Agent 前会列出它当前的执行机和可切换目标，排除当前绑定。没有替代机时自动跳过。若只有一个替代目标，选中 Agent 后直接把该目标放入确认计划。多个目标按 Agent 分别选择。回车默认保留原绑定。

若只需重新应用原执行机上的本机技能启用与禁用策略，单独运行 `./workbench multica apply --sync-runtime-skills`，按序号选择已登记且版本相符的 Agent。此命令不发布共享配置，不切换 Runtime，也不改工作区挂载。

最终计划列出每个 Agent 的版本、原 Runtime 到目标 Runtime 的变化和 Skill 数量，确认后才写入。能显示颜色的终端会把状态词及其右侧的整行详情一起着色，灰色表示跳过，绿色表示升级，紫色表示覆盖。用 `NO_COLOR=1` 输出纯文本。

核对最终计划，输入 `y` 或 `yes` 后开始写入。回车或输入 `n` 会取消发布。发布回执按名称显示处理结果。运行 `./workbench multica apply --preview` 可以离线查看角色声明和完整 Skill 策略。

按受管入口发布，保留前态与回执。更新配置后，用 `multica project workflow get <项目> --output json` 读回项目实际使用的 Workflow，逐席核对接手顺序、接收者和前进／退回路线，记录部署版本和读回结果。用 `multica squad list --output json` 查 Squad UUID，随后用 `multica squad get <Squad UUID> --output json` 查负责人、说明和版本，用 `multica squad member list <Squad UUID>` 查成员及职责。换列、建卡、评论与交付按 [Multica 平台操作 Skill](../../skills/collaboration/feipi-multica-operations/SKILL.md) 执行。

建卡和维护 Description 从平台操作 Skill 根读 `templates/task.md`，短进展读 `templates/progress.md`。进入工程 Workflow 后，各席先完整读共享 Worker，再完整读本席入口和命中的 Playbook。办理工单时调用平台操作 Skill，从同一包根读本席交接模板，静默发布并读回交接后再换列。分析席维护当前任务约定。未产出的材料由对应产出席在可取回时交接，必需缺项写明负责人和恢复条件。

协调席受托在工程 Workflow 项目建卡时，默认直接建为 Todo，由 Workflow 在建卡时派发给分析席。明确只登记或延期且未指定起始状态时用 Backlog。工单间前置保留原阶段，登记原生关系。已授权但受其他外部条件阻碍时进入 Blocked，记录缺项、原阶段、接手人和恢复条件。

### 旧工程流程升级到 v4

已有工程流程的交付键、显示名、四席或前后边不符时，发布在首次写入前停止。禁止用改名或归档代替全量迁移。迁移和异常重审见[受管重审](maintenance/reassessment.md)。

**上次只切换了 Runtime 时，先读回再重试。** 在已获发布授权的工作区核对各 Agent 的实际绑定、状态目录、Workflow ID、版本、关联项目和在途工单。保留原配置和本次回执。运行 `./workbench multica apply` 并选 2，仅选择仍待升级的工程流程及需要新建的 General。跳过已完成的项，切换 Runtime 时回车保留绑定。核对计划后再确认。若改名已经成功，脚本可复用原键继续升级。离线 `--preview` 只检查本地声明。

**核对项目关联。** 核对原 ID 下的 v4、`in_review → 原键 → done`、退回 `in_review`、四席和项目关联，确认 General 只创建一次。脚本用工作流列表和详情比对更新前后的可见项目集合，忽略顺序。若字段缺失或集合不一致，先用同一身份查回，暂停后续发布。空集也可能源于可见性查询失败，不能据此认定解绑或自动重绑。若工程流程已升至 v4，续跑创建 General 前也会检查工程流程的可见项目。

**回退条件。** 遇到目录冲突、共享引用或读回不符就停止发布，核实变更来源。仅在授权范围内、确认无人并发修改且无新增依赖后，按原 ID 还原本批改过的流程和显示名并复核。不要删除旧键、重建流程或移动工单来重试。脚本回退不会撤销已写入的平台配置。

## 工程依赖与异常接手

四席共用[等待与接手](../../skills/collaboration/feipi-multica-operations/references/engineering-waits.md)。在 Mac 或 Linux 上从 Kit 根运行下列只读检查，沿用目标工作区的官方 CLI 和现有身份。交互时可传 `--profile`。不需要常驻服务、本地数据库或定时扫描。

```bash
python3 skills/collaboration/feipi-multica-operations/scripts/project.py handoff "$issue" --project-id "$project_id"
```

项目排查先查 `issue list --blocked`，再按卡号核对。写入依赖由平台事务校验，平台不保证发现未登记的文字约定。共享 Runtime 保持原配置。必须串行的独立试点可在核实所有试点席都绑定专用执行机后，用 `multica runtime concurrency "$dedicated_runtime_id" 1` 限制总并发。单席上限不保证跨席串行。

部署前运行 `bash skills/collaboration/feipi-multica-operations/tests/run.sh` 和 `./workbench multica apply --preview`。安装后核对四席工作区包及实际流程，隔离卡验收须覆盖无负责人、前置取消、拒绝反向依赖、失败后继、父 Run 终态及子卡真实接手。仅凭静默换列、检查提示或脚本通过不能认定已经恢复。

调度采用 [OpenAI Symphony](https://github.com/openai/symphony/blob/main/SPEC.md) 的按当前状态和执行名额重新判定，参考 [Inngest 的事件等待](https://www.inngest.com/docs/durable-execution/durable-agents/human-in-the-loop) 释放等待期间的计算资源。具体实现复用 Multica [原生关系校验](https://github.com/multica-ai/multica/blob/v0.15.0/server/migrations/746_issue_blocker_rules.up.sql)和[单卡唤醒](https://multica.ai/docs/issue-wakeups)。

[配置维护](maintenance/README.md) · [Agent 字段示例](maintenance/agent.example.jsonc)

## 本机独立采集（macOS）

管理员在登录图形会话的 Mac 上从 Kit 根执行 `./workbench multica collection`。它在当前用户的 `~/.local/share/multica/collection` 安装独立副本，并登记只处理终态文件的 `local.multica.collection`。用已连接 daemon 的官方 CLI 确认工作区和发起人，不保存令牌。无需变更云端角色、现有工作流或在途测量。其他执行机不复制本机绑定。

启动席只在新任务有独立采集授权、卡已指派本人且无其他接回入口时使用。先把程序、候选及输入放在本机持久私有目录，脱离本次检出和临时目录。前台命令负责逐样本验证、必要的存活检测和清理，异常立即非零退出。只使用合成或获准数据，禁止把凭据放入命令或路径。下面传原卡和原评论的完整 UUID。无原评论时省略 `--parent`。超时应覆盖测量、准备和清理。

```sh
/usr/bin/python3 -IB "$HOME/.local/share/multica/collection/collect.py" start \
  --issue "$issue" --parent "$comment" --workdir "$dir" --timeout "$seconds" \
  -- /usr/bin/python3 -IB "$dir/measure.py"
```

- **登记后退出。** 原席用任务 CLI 登记唯一的单次到期规则。按输出保存原 Run、候选、目录、规则和时限，释放工程写域，立即结束本轮。不挂起 Agent、不反复查询、不开第二条定时器。未拿到启动回执先查原目录和原规则。采集进程由 launchd 单次启动，独立 HOME，不继承任务环境。程序须使用绝对路径或系统 PATH，不得自行脱离进程组。
- **完成和异常共用原规则。** 正常退出、失败、超时都在 `jobs/<原 Run UUID>/` 写入 `result.json`。用户侧通知程序只在发起人、工作区、项目、工单、原席、阶段、原 Run、规则和期限吻合时调用一次 `issue wakeup trigger`。不运行队列指定的命令。回执不明只查回。用户离线、停电或无法触发时，由原规则在超时后五分钟接回。主动取消时同时停用原规则，按归属清理本次作业，不能把已取消或缺失的样本计入成功。若采集先于启动席结束，本机保留终态，按递增间隔只读核实交接，最迟到兜底前一分钟。触发前最后一次读与服务端写入之间仍可能有竞争。
- **接手先核验。** 读 `job.json`、`started.json`、`result.json` 和 `delivery.json`，只按需查私有 `output.log`。确认原候选、采集证据、停机和权限后再复算。退出码只说明进程结果。中断或数据不足时报告缺项，不自动续跑。缺少回执时按原 Run 核实 `local.multica.collection.<原 Run UUID>` 是否已停止，保留现场。只有确认未启动或已停止、原规则失效且无在途接手，才可把中断目录移到 jobs 之外归档，再按授权重新测量。
- **隔离验收。** 从 Kit 根运行 `python3 -B -m unittest discover -s components/multica/tests -p 'test_collection*.py'`。有图形会话时用唯一标签实测启动端退出、独立采集和本机通知。Cloud 通过合成 CLI 回放，另核真实平台回执。停用本机入口前先核完全部在途作业，在用户终端执行 `launchctl bootout "gui/$(id -u)/local.multica.collection"`，移走本服务的 LaunchAgent 文件，保留历史结果。
