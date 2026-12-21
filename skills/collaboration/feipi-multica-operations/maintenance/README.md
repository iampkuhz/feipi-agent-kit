# 维护入口

- 单卡诊断和项目巡检共用 `scripts/project.py` 的归属校验与接手证据。运行 `python3 -B -m unittest discover -s tests -p test_project.py` 覆盖只读、原帖修订、活动缺项、分页、身份和异常。线上抽样只读核对单卡和项目总数。

- 研发版本共用 [登记与收尾](../references/engineering-release.md)。需求席与工程四席读取同一份约定。运行 `python3 -B -m unittest discover -s tests -p test_release.py` 验证分页、旧卡、静默归属、权限、同版回执、重放及 General 隔离。另验收打包后的 Workflow、真实四席运行与两卡终态。新版本登记须单写，CLI 不支持跨卡事务。常规升级只核对配置。迁移才检查相关项目的旧等待和状态键。

- General 本地源码交付走 `references/local-delivery.md` 和 `scripts/local_delivery.py`。从包根运行 `python3 -B -m unittest discover -s tests -p test_local_delivery.py`。覆盖连续新增、改名、混合目录保护与项目历史补交。合成 CLI 验证写入时机，独立 Git 仓库验证目录和提交。隔离入口、跨卡历史、并发与恢复按 [Kit 固定副本验证](../../../../components/multica/maintenance/project-history.md)复验。实机接入另验项目绑定、原卡与目标文件。

- 原始决定与当前结果沿 `references/decisions.md` 使用 `scripts/decision.py`。General 和工单交接消费同一套授权与摘要判定，旧工作流不自动切换。按 [Agents SDK 交接](https://openai.github.io/openai-agents-python/handoffs/) 分开模型交接和运行方回查，依 [逐项审批](https://openai.github.io/openai-agents-python/human_in_the_loop/) 绑定动作与当版证据。仅借用校验时点和作用域，SDK 不负责 Multica 身份或语义。合成回放运行 `python3 -m unittest discover -s tests -p test_handoff.py`。

- `SKILL.md` 按项目和工单操作选路，`references/operations.md` 维护七类动作的输入、原生命令及读回规则。`references/platform-reference.md` 按需指向官方文档、同版源码、版本记录及故障排查。
- `references/mentions.md` 集中维护原生引用、提及和副作用。建卡、编辑、评论、进展和交接共用 `scripts/mentions.py`，CLI 身份沿用 `scripts/project.py`。
- `scripts/project.py` 负责项目定位、只读查询及仓库协作入口。显式项目依赖 CLI 登录态，目录自动发现使用私有 Cloud 绑定。
- 工程等待按 `references/engineering-waits.md` 执行。引入动作摘要前的存量输入依赖完整流程文字。`assets/wait-input.json` 仅保存切换前已验工程定义的四段原文（`766d7d45^1` 的 `components/multica/runtime/config/workflows/engineering.json`），只供复算旧摘要，不参与执行指令装配。新登记不需要追加快照。单卡接手诊断用 `scripts/project.py handoff`，依赖防环、阶段解阻及失败唤醒沿用原生平台。
- 工程 Workflow 按 `references/engineering-delivery.md` 使用 `scripts/delivery.py`。从包根运行 `python3 -B -m unittest discover -s tests -p test_evidence.py`，核实只读来源检查与验收裁决、PR 写回和结卡分离。项目管理与仓库接入沿各自参考，常用工单入口只引入已选操作。
- `tests/run.sh` 运行项目和组件确定性回归。Cloud 端到端验收使用已授权的测试项目，验证实际评论、Run 和附件。

## 只读交接的条件核对

General 和 Engineering 共用 `references/engineering-waits.md`「核对等待条件」。参考 [OpenAI Agents SDK 的交接参数](https://openai.github.io/openai-agents-python/handoffs/#when-to-use-input_type)分开传入的期望与运行方读取的事实，参考 [LangGraph 的多中断恢复](https://docs.langchain.com/oss/python/langgraph/interrupts#handling-multiple-interrupts)按目标和事件逐项对照。仅借用输入校验与对应关系，两个框架都不能证明 Multica 已送达或业务验收通过。

CLI 0.15.0 的 [PR 参数转换](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/cmd/multica/cmd_issue_wakeup.go#L294-L306)将 `checks` 写为 `checks_finished`。按[同版条件定义](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/service/issue_wakeup_condition.go#L189-L219)保留事件或工单 UUID 与状态。按[平台范围](https://multica.ai/docs/issue-wakeups)区分直接关联集合和指定工单。项目要求事件有期限，平台允许无期限，这类规则仅显示，不能据此补发。

按[同版服务端约束](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/service/issue_wakeup.go#L155-L169)排除一次规则自带次数上限、事件混入定时设置。按[规则清单字段](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/generated/wakeup.sql.go#L1029-L1068)校验 UUID 和实际触发次数。重复规则上限为 2 时，次数 1、2 和缺失分别对应可用、耗尽和未知。平台的下次求值时间 `next_fire_at` 可以存在，不影响条件判定。

从包根运行 `python3 -B -m unittest discover -s tests -p test_project.py` 和 `python3 -B -m unittest discover -s tests -p test_task.py`。用同一规则轮换事件复验旧版丢字段，合成 CLI 核对两套入口、另一条 PR 冲突、目标错配、失效、重复读取与原生依赖。只允许项目、原卡、运行及规则查询。发布前另核绑定，发现误匹配时停用本次判定，沿原卡逐项查证，禁止重放信号。

## 跨项目交付与原帖恢复

[OpenAI Agents SDK 的主管模式](https://openai.github.io/openai-agents-python/agents/#manager-agents-as-tools)把最终判断留给原项目。[Claude Code 后台委派](https://code.claude.com/docs/en/sub-agents#tools-permissions-and-results-of-background-subagents)区分受理、权限和结果回传。这里借用分工与核实结果的做法。两者都不提供 Multica 的授权、原子建卡或自动接回保证。

本轮实测 CLI 0.15.0（2e230d5e4）。按[官方唤醒说明](https://multica.ai/docs/issue-wakeups)与同版内置 `multica-platform` 的 `references/dependencies.md`，手工和阶段依赖已有系统入口，取消和移除也需复验。现场 `issue update` 支持 `--blocked-by` 和 `--no-start`，`issue create` 无幂等键。仅在独占写域使用单项发送意图。目录锁只保护同一任务。标题、位置和版本都不能代替全量查重、原件核权与实际测试。最后一次读与写之间仍有竞态，冲突后查原记录，禁止重发或自动删卡。

本版还参照 [OpenAI Agents SDK 的逐次审批](https://openai.github.io/openai-agents-python/human_in_the_loop/)，把每个决定与具体请求对应。签出和原席消费都从有效来源反查缺项，防止删除人审项绕过未答问题。按 [Multica 评论提及](https://multica.ai/docs/mentioning-agents) 交接。CLI 0.15.0 的 `issue runs` 与 `agent tasks` 均显示单次评论委派会带 `attribution.delegated_from_task_id`，须与原帖发帖 Run 核对。提及只触发核查，不能授予权限或代签。保留原项目对实物和复验索引的核实责任。

按上述逐次审批的思路，把复核回执绑定到实际委派。CLI 0.15.0 的 `issue comment add --help` 与本卡的完整线程均表明，评论触发的 Run 须直接回复触发帖。等待线程内任一拆分标记都能阻止普通接回，只有唯一受派席在对应委派下的有效回执才可解除该项。[平台可能合并或追加投递](https://multica.ai/docs/mentioning-agents#coalescing-consecutive-comments)。因此 `live_trigger` 在发送前比对原投递和补投，不改变旧凭证的 `trigger` 格式。封存后见到追加投递则保留封存并停止换列。最后一次查询之后仍无跨请求原子保证。

按 [OpenAI Agents SDK 的中断恢复](https://openai.github.io/openai-agents-python/human_in_the_loop/#recovering-after-a-crash)与[未完成任务版本管理](https://openai.github.io/openai-agents-python/human_in_the_loop/#versioning-pending-tasks)，逐项恢复只在尚未写发送请求时沿用原消费意图。原 Run 重验同版签发链和修订，发送结果不明只对账。CLI 0.15.0 的 `issue comment list --thread` 配合 `--full` 可读取含已解决回复的完整线程。预演、发布写前和回读都按当前线程排除拆分标记，避免旧指纹放行不兼容的流程。用 `components/multica/tests/test_wait_transfer.py` 复验登记指纹后新增嵌套回执的情形。读取与流程写入无法原子完成，回读才发现冲突时须停批核实。

从包根运行 `python3 -B -m unittest discover -s tests -p test_upstream.py`。旧版存储行与新版只读行同帖、复用复验索引、嵌套交付、漏列预算、错源及复核能力停用都不得换列。General 须在原流程下先接回原阶段。变更流程摘要后签出或接回都应停止，不消费旧等待。合成 CLI 从真实等待登记函数开始，核对同席排队、目录冲突、丢回执、拒权、过期交付、真伪回复、依赖和重入。普通成员回复不能绕过已标记的拆分，重复事件只查轨迹。再运行 `bash tests/run.sh`。脚本不能判定自由文本授权、同义需求、独立委托范围或业务实物的质量。新交办只支持已核权的 General 负责人接单，其他项目沿既有授权路由。

发布前按实际主干逐文件比对受管包，包括同版变更。独立复核原卡、全部绑定、在途及未消费记录。只预演本操作包，保持 Agent、Workflow、权限、唤醒与目录绑定。先排除共享发布冲突。遇重复投递、版本不一致或等待失效立即停止。仅在没有新增消费、没有并发写入且确认安全时，按发布前快照恢复同批文件并回读。保留 `kit_order.`、原帖和全部消费凭证。旧包不识别拆分标记，有未处理的重审时先保留现场，不切换消费入口。

## 已登记等待的历史凭证

v14 的单键记录不含轨迹锚点。按 [Agents SDK 待办版本](https://openai.github.io/openai-agents-python/human_in_the_loop/#versioning-pending-tasks) 区分存量格式，按 [LangGraph 中断与重放](https://docs.langchain.com/oss/python/langgraph/interrupts#side-effects-called-before-interrupt-must-be-idempotent) 在恢复前查证副作用。只借用版本和重放原则，两个框架都不能验证 Multica 原卡授权。

存量记录的修订根据历史实现复核。以 [元数据写入](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/issue.sql#L708-L721)、[评论写入](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/comment.sql#L501-L531) 和 [定时事件](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/service/issue_wakeup.go#L1402-L1426) 为适配边界。共享键可重写且没有独立写入历史，不能从旧修订号推算所有更新合法。只自动处理可逐项解释的轨迹。删帖、截断或早期记录缺字段可能需要同卡核查。服务端行为变化时复核上述契约。

[服务端单卡更新](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/issue.go#L4288-L4299) 可核预期修订，但 [历史换列请求](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/cmd/multica/cmd_issue.go#L2490-L2528) 不传此字段。恢复限于单写者，目录锁只协调同轮进程。单测 `test_reentry_at_send_boundary` 分别注入发送前、请求中的外部换列。前者禁止发起换列，后者只能检出冲突、保留回执并拒绝重发。

从包根运行 `python3 -m unittest discover -s tests -p 'test_wait*.py'`。合成夹具 `tests/wait_v14.json` 由 Kit `f6ccab428c789b11b09a02091946d9c1c5993d57` 的 `scripts/wait.py block` 配合模拟 CLI 生成，覆盖原帖、一次性定时及登记前 r7、r82 两种修订历史。保持原摘要以检出格式漂移。回放覆盖长历史、非原生触发、同轮竞争、发送中断和重写修订。实际发布和存量接手须另核目标版本及原卡，离线结果不替代上线回读。

### 存量轨迹的修订对账

- [普通字段更新](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/issue.sql#L280-L300) 一次只推进一个工单修订，描述变化另推一个描述修订。[活动监听器](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/cmd/server/activity_listeners.go#L66-L283) 同次先记换列后记描述，可能产生多行。没有事务号时，脚本仅接收能排除同人先换列再记描述的轨迹。[协作编辑](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/cmd/server/activity_listeners.go#L476-L508)会按编辑者分记或合并记录，不能按行推算。
- [属性写入](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/issue_property.sql#L46-L74) 只在值实际变化时推进修订。[批量属性操作](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/issue_batch.go#L374-L438) 也逐键写入、按实际变化记录。[活动摘要](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/activity.go#L503-L578) 可能截断值或只展示选项名称，需要与可无损核对的原值一致。[PR 自动结卡开关](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/pr_automation.sql#L11-L21) 写独立表，计零次。
- 合成 r7 为创建、独立描述、四次换列和原帖。登记和阻塞后 r9，无关评论后 r10，新成员答复后 r11。合成 r82 在原可核实的 63 次上增加 17 次独立描述与两个有当前值可查的属性写入。这里只证明该结构可恢复，不能代替对存量卡的取证。

## 工程返修与封存

从本包根运行 `python3 -m unittest discover -s tests -p 'test_*.py'`。工程 Workflow v5 与四席 v8 使用同日修订的操作包 v15。返修入口和事件边界分别见 `references/engineering-repair.md`、`references/engineering-waits.md`。

- **身份与恢复。** `test_task.py` 以隔离 CLI 对照任务文件和直接注入。查询与原生引用直接使用官方 CLI。需要 Run 的接续才在 `scripts/project.py` 读取执行编号。保留 `test_wait_upgrade.py` 的单键原件和 `test_wait.py` 的竞争、崩溃与过期测试。
- **原卡接回。** `test_archive.py` 用脱敏的 `issue wakeup runs` 结构和合成 Actions 响应重放。一次 `time.due` 只安排原席核查。前两次无包不动，第 3 次同版成功才静默恢复，重复只查回。模拟 GitHub、Multica 服务端，未验证线上触发或实际发包。
- **退修。** `test_repair.py` 从四席与 Workflow 声明取接手人，运行返修命令，模拟平台按提及或换列派发，按状态、接手人、次数与原评论核对。保留新旧反例撤回、普通顶层等待和方案下回复等待的对照。新登记仅在评论触发时将 `reply_to` 纳入摘要，原顶层等待摘要不变。评论幂等键只覆盖同卡同阶段同动作。官方 CLI 不能原子核实在途与写入，发出前仍须独占。末次读取后如有竞争，保留回执并查原请求。
- **升级与回退。** 运维按受管流程预览同版包文件差异、四席与工程 Workflow，保持原列和项目绑定。工作流指令也参与等待指纹，先核未消费的等待、已发请求及在途 Run，排空或按旧版接管后再切换。回退先停写，保留原卡凭证与已发请求，按发布前快照恢复同批包、四席与 Workflow 并核对绑定。禁止旧脚本消费新封存或重派已发交接。

## 受管 CLI 的身份边界

支持目标为最新稳定版。此轮依据 [v0.16.1 的任务环境加载](https://github.com/multica-ai/multica/blob/c0409c2666eeb36b8f8cad3ff52a5b09aa55f31b/server/pkg/agent/task_env_file.go#L128-L171) 和 [CLI 请求入口](https://github.com/multica-ai/multica/blob/c0409c2666eeb36b8f8cad3ff52a5b09aa55f31b/server/cmd/multica/cmd_agent.go#L275-L309)。查询不读取任务文件。只有必须证明当前执行者是哪一轮时才读取 Run ID，不能用在途列表猜测自身身份。复用会话以当轮文件为准。

仅有覆盖文件、没有固定执行者或 daemon 标识时，失效文件可能让 CLI 退回个人配置。此时停止跨身份查询。已知项目与工作区时只应产生一个项目请求。普通查询应能继承未经改写的 CLI 环境。CLI 拒绝、错工作区和错 Run 均不得产生越界写入。历史等待记录保留其原格式的核对和防重放规则，与 CLI 版本选择无关。

用 `python3 -B -m unittest discover -s tests -p test_task.py` 核对包入口，调用 `tests/run.sh` 覆盖受管项目入口。将目标官方 CLI 加入 PATH 后运行 `python3 -B tests/cli_session.py`，使用临时 HOME 和环回服务核对直接注入、池化、换轮、失效和个人身份混入，不碰真实凭据。

## 双流程异常重审

事件入口和原席接回见本包根 `references/reassessment.md`。需求管理包单独交付筛选器，通用平台操作复用身份、决定、提及和等待入口。工程列统一使用 delivery，升级必须在目录、历史和旧等待迁移核实后进行。受管预演和反例见 [重审维护](../../../../components/multica/maintenance/reassessment.md)。

等待只读预演、版本接管和回退见本包根 `references/engineering-waits.md` 的「等待接管与历史核对」及 [受管重审](../../../../components/multica/maintenance/reassessment.md)。按 [LangGraph 的中断与重放要求](https://docs.langchain.com/oss/python/langgraph/interrupts#side-effects-called-before-interrupt-must-be-idempotent) 保持一次请求与回执可查。操作包沿用原始凭证前缀和授权边界，框架本身不提供平台事务。用组件 test_wait_transfer 的单键与分键夹具核实目标改变、回退只读、封存缺失和历史释放。预演与发布共用 `scripts/wait_history.py` 的 transfer_plan。测试在指纹登记后单独改变属性并推进修订，须在更新流程前查出旧单键已无法恢复，模拟写入为零。General 合成等待同时覆盖负责人、项目绑定、归档、步骤与唯一答复核对。原版可独立恢复的等待保留原入口，未满足的前置事件不能为了发布而关闭。

General 接管在每次凭证写后和换列前后都与首次观察到的投递比较。按 CLI 0.15.0 [原始投递和补充展示](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/packages/views/issues/components/comment-runs.ts#L131-L148) 分别核对两组字段，保持历史发送者的指纹格式。用组件 test_wait_transfer 在消费、派发、封存后分别追加投递，断言零换列、已写凭证不变。换列后才出现变化时只能停下查回。投递字段不能证明业务执行，CLI 最后一次读取与服务端写入之间仍无原子保障。

## 旧等待迁移

按[受管接管](../../../../components/multica/maintenance/reassessment.md#原帖等待跨版本接管)核对原动作，工程等待的原始修订前缀由发布方独立复核。单独执行 `python3 -B -m unittest discover -s components/multica/tests -p test_wait_transfer.py` 验证原件变化、接续和回退。测试命令从 Kit 根运行。

工作流说明上限为 256 个字符。接管指纹与登记修订凭据使用无填充的 URL 安全 Base64，保留完整 SHA-256。旧十六进制凭据可原样核对。管理员用 Kit 的 workflow_description 合成说明，空间不足时只省去展示文字。仍超限时保留原流程，分批处理等待，不截断凭据。

General v1 到 v2 的原帖和嵌套等待只认管理员核验并按卡固定的接管凭据。原帖或其上级评论变更、投递不唯一、归属变化均停止。沿用原席与原线程，等待新的直接答复。凭据只允许核验原登记，不代表已批准或已回复。
