# General 发布与验收

## General v1 原帖跨到 v2

仅用于受管 General 固定七列从 v1 切到 v2 的单次升级。v2 只给 Todo 增加异常重审的原席复查指令。保留原流程 ID、管理范围、项目负责人、等待元数据和原线程。定时等待、已有回复、其他运行、并行唤醒及未知变更均停在原入口。

默认的 `./workbench multica apply` 自动执行预演和接管。命令核对原件、登记运行和完整时间线，验证直接原帖或嵌套回复。保留原管理范围和排序后的逐卡指纹，超过 256 字符停止。工作区安装了同版接回代码后，写前重新取件并确认预演没有卡片迁移，按原流程 ID 更新说明和步骤。写后逐卡确认接管成功且没有派发，最后再验收全部项目。未成功时保留前态证据，只查回原请求。未消费且无并发变更时才可按审核过的原步骤和说明回退。

指纹绑定原始登记全文、工作区、项目、负责人、原始流程、完整目标步骤和维护范围。接回仍需唯一直接答复和原投递证明。不得复制旧登记、伪造回复或让巡检代替原席接续。

## 生效范围

[General](../runtime/config/workflows/general.json) 只在 Todo 将任务交给项目负责人。[通用执行规约](../../../skills/collaboration/feipi-multica-operations/references/general.md) 管理原卡与会议纪要。

| 步骤 | 当前席做什么 | 退出条件 |
| --- | --- | --- |
| Backlog | 只登记，异常对账不查询此列 | 按明确授权由原有入口启动 |
| Todo | 由 Workflow 派给当前项目负责人 | 原席进入 In Progress 并核对唯一运行 |
| In Progress | 执行、自检，记录版本、证据和已生效的动作 | 进入 In Review 验收，不能直接结案 |
| In Review | 原席先自验，按依据组织独立复核或等原决定 | 绑定有权人、当前版本和交付物。修改保留原范围，理由必填，最多两次。问询和超时不放行 |
| Blocked | 只保留一个原生依赖、一次事件或明确的原卡人工入口 | 核实实物、授权、期限和阶段后恢复。到期只诊断 |
| Done | 停止自动续接 | 重开时重新核实授权 |
| Cancelled | 停止自动续接，核对在途与副作用 | 取消的依赖不得视为完成 |

实际状态由接手 Run 按角色规则显式更新。保留项目自身的审查和资料限制。当前阶段有原始授权、低风险、可自动验收、产物和检查齐全、适用门禁全部通过才自动完成。“给我看看”可自动验收并展示方案。“等我确认”须等同版决定。接受方案不授权实施或接触真实数据。已授权全程则标明已完成阶段继续，不能提前结卡。待审的后续 Run 未必收到 Todo 指令，交接记录和一次事件指令中须保留重读入口。实测新 Run 是否确实读到该指令是发布验收项。

## 原卡委派与接回

General 的 In Review 没有处理席。Todo 已要求读取操作包的 General 规约。原席仅在存在独立门禁时按[原卡独立复核](../../../skills/collaboration/feipi-multica-operations/references/general-review.md)发起一次提及。保留项目负责人和原卡流程。不能用发现停滞、审批通知、人工等待或工程席换列代替委派。受派席不能直接推进原卡。

已发布操作包中的 `maintenance advance` 对应下文的 `operate.py advance`，沿用原来源核实和检查点。独立回传时 record 的 operator 填当前负责人 UUID，reviewer 填已核准验证席 UUID，review 使用原席 receive 的完整输出。换列前再次查原线程、实际接手和角色。仅有离线 `evaluate` 建议、变更过的评论、已过期的证明或任意填写的 reviewer 均不能放行。成员退修仍按原决定入口读取 returns。已有项目的本地交付、CI、独立审查和原生平台写入限制分别保留。

送验和接回都核对同卡历史。按 Run 的 delegated_from_task_id、trigger_comment_id 及直接回复的 parent_id 定位原帖，再核对 source_task_id、实际投递、候选和完整原文。查找历史时不按现任席位过滤。交接帖编辑、换负责人、换验证席或两席一起更换时，预览和接回均须指出旧帖或 Run，保留 In Review。只对同范围已核实的独立退修按原委派去重。按 `recovery-policy.json` 的 max_returns 最多自动退修两次，结果中的 independent_returns 不含本地自查和成员决定。原帖只保存修订摘要，核对时在原卡修订区间内复算。历史不全、原帖或角色变化、超过上限时按原帖定位问题，由原席复查范围和证据。次数不触发人工审批。

同时有本地源码交付和原卡独立复核时，按[两项验收的顺序](../../../skills/collaboration/feipi-multica-operations/references/general-review.md#同时要求本地交付和独立复核)执行。保留接回时的完整 review，交付结果回写后刷新 binding。仅在本地回执、当前目标、资源和唯一结果均通过现场校验时，用回执中的交付修订核实原委派和通过回帖。独立复验后再只读核对交付，变更即停。没有本地回执时不能用检查点指定修订偏移。

### 依据与复验

按 [Agents SDK 的服务端恢复校验](https://openai.github.io/openai-agents-python/human_in_the_loop/#keep-approval-state-on-the-server)把待处理请求与实际执行逐一核对。独立复核使用原卡回帖和每次在途 Run 的投递记录，不改成员撤回等待的存量回执。用合成卡重放通过和退修，分别在接回前或最后一次 `issue runs --active` 加入旧重审帖的补投、多投或替换投递。即使完整历史仍只显示本轮回帖，两个方向均应零换列，恢复单一投递后各只换列一次。末次读取与远端写入之间仍存在并发窗口。

[OpenAI Agents SDK 编排模式](https://openai.github.io/openai-agents-python/multi_agent/#core-sdk-patterns)说明由负责人调用专项角色并保留最终责任。这里用显式评论交给已获准的验证席，不切换项目负责人。[A2A 协议的幂等约定](https://a2a-protocol.org/latest/specification/#331-idempotency)允许按消息标识去重，未保证每次发送都幂等。[LangGraph 中断重放](https://docs.langchain.com/oss/python/langgraph/interrupts#side-effects-called-before-interrupt-must-be-idempotent)强调恢复时避免重复副作用。本实现按阶段复用同一请求键，回传绑定原请求，异常先查证。框架不能替代实际权限或保证跨系统原子性。

[OpenAI Agents SDK 的待处理任务版本管理](https://openai.github.io/openai-agents-python/human_in_the_loop/#versioning-pending-tasks)要求恢复时处理定义变化。本项目用原件、角色与候选指纹核对来源。发生漂移时停止自动续接，不能按新定义套用旧结论。Multica 换列没有预期修订条件，只能在写前复核，写后核对恰好增加一次修订并复查成员输入。并发撤权可能与换列同时生效，必须报告冲突，查实当前状态，禁止重发或自动回滚。

适配 Multica CLI 0.15.0 的[评论提及](https://multica.ai/docs/mentioning-agents)和[按目标返回的派发结果](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/comment.go#L91-L117)。服务端版本以实测字段为准。运行 `python3 -m unittest discover -s components/multica/tests -p test_general_review.py`。修改原回帖的作者、触发 Run、候选或正文，重复投递，或把接手时点提前到上一席退出前，均应阻止推进。另测首轮合并唤醒或重跑、编辑后的建卡说明、用工作流代替条文、写入时撤权、五次同席自查与跨版本独立退修。首轮委派和回传同时改名后，第三次送验须指出首轮原帖并保留 In Review。预览后再改写也不能发送，重新接回亦不能放行。另测两次直接运行留下的同席自查回复。编辑任一帖后首次送验应成功，缺少来源 Run、作者不同或有评论投递时须停查。在两轮退修后更换项目负责人和原卡指派，按新候选重核授权及流程。不得漏掉旧席原帖或用单轮回执换列。用户撤回逐项确认后继续核其他限制。不可仅凭隔离用例发布。

发布前对照已验主干预览工作区包文件差异、操作包版本与全部引用，保持 General 的列、角色权限、工程触发和存量等待不变。仅在受管发布授权下分批验证。异常停批，查回已发评论与 Run，保留在途原候选和凭证。无冲突时按受管快照恢复原操作包和同版管理入口，复查绑定，不回放已发请求。

## 本地源码交付

项目维护员沿用独立入口。管理员在同级私有目录设置 `local-delivery.json`，按[本地交付说明](../../../skills/collaboration/feipi-multica-operations/references/local-delivery.md)核对实际目录、项目、来源、分支、源码路径、合成测试入口。变更授权重新核定绑定，项目真实数据不进入维护目录。使用工作区技能发布此入口，保留现有负责人和工作流。

用 `operate.py advance` 推进实施验收时，代码任务在检查点记录 `delivery` 为 `local`，`artifact` 为候选完整提交号。写 Done 前从实时项目资源定位私有绑定，复用同一回执和原卡结果检查。已绑定项目的非代码实施显式写 `non_code`，依据原始请求复核分类。方案和未接入项目沿现有规则。原生平台仍可直接换列，门禁覆盖本工具与受管技能入口。

## 候选和发布

1. **锁定实际主干。** 先运行下列离线检查。确认相邻身份迁移的实际部署状态，按 UUID 核对项目、副本、执行机、本机入口、专属约束、活动及归档引用、权限、Skill 内容、在途和其他触发源。并发窗口与身份迁移串行。独立复核绑定同一候选、base 和试合并树，完成 Kit verification、Merge commit 和主干回读。禁止在任务里切换个人 profile。
2. **一次预览一个项目。** 受管终端选对工作区，任务内用当前注入身份预览。保存 JSON 中的 `before`、`expected` 和 `action`。项目、资源及工单只存元数据与指纹。使用模式 600 的项目私有文件保存复核记录。若已有在途、非空迁移、路由或权限偏差、项目共享身份变更，先停批排查。
3. **逐个关联。** publish 创建未绑定定义。新预览为 switch 且所有工单保持原状后，release 用 project workflow set 写入单项目，读回两侧引用及指纹。
4. **异常立即停批。** 响应丢失先读实际项目流程、两侧引用、在途和副作用。按[原账本的查回规则](candidates.md)使用同一命令和原批准文件核实已登记的操作。写入前的预览和实物未能对上时保留未决，禁止重发或清空记录。已确认无冲突才按原切换回执重新预览和恢复。恢复只改该项目的流程指向，既有任务、历史、资料、原身份和已创建的独立定义保留。无法确认写入归属时由运维复核。

```sh
python3 -IB components/multica/maintenance/operate.py preview
python3 -m unittest discover -s components/multica/tests -p test_maintenance.py
python3 -IB components/multica/maintenance/operate.py plan "$project"
python3 -IB components/multica/maintenance/operate.py release "$project" --approval "$approval"
```

回退单独预览，使用同批次受管命令，恢复该项目原指向。

```sh
python3 -IB components/multica/maintenance/operate.py plan "$project" --rollback
python3 -IB components/multica/maintenance/operate.py release "$project" --rollback --approval "$recovery"
```

### 受管执行与回执

运维原卡在通过独立复核和主干验收后执行 `python3 -IB components/multica/maintenance/operate.py deliver "$request"`。使用原生任务 CLI 和运维角色已有权限。任何身份或权限错误均停止，不借管理员登录态。请求为私有文件，包含下方发布记录、完整 plan、grant 和本次复核范围。grant 包含运维 project、issue、revision、run 和原卡 description 的 fingerprint。operator 取当前运维角色 UUID。review 还要绑定原卡 issue、description 指纹、main、projects 有序清单和 expected。由已核实身份的独立方复核本次范围，不能以不同名字代签。只提交单项，普通 Agent 不获得发布权限。

先登记意图。publish、switch、rollback 每次只准一次匹配预览的写入。丢回执先查原请求与平台。await_platform_link 表示未确认写入，需核实执行权限与实际关联，禁止自动重复提交。

早期只观察关联的版本可能留下已被替代的等待。仅原机管理终端可按[只读关联意图归档](retire-switch.md)核实原始发布与观察凭据、预览单条差异、验证或回退。可写版本和来源不全的请求继续拦截。

### 发布记录

运维执行端根据原始凭证组装记录。工具核对声明、Git 来源、当前远端 main、第二父提交、前态和记录间的关系。CI、复核人身份和线上证据由独立席对原系统验证，JSON 不能替代验证。每次按相同顺序给出已授权的六个项目 UUID，试点排第一。首次发布在独立流程描述中保存工作区、试点、有序项目清单、候选、原合并和声明的 SHA-256 指纹，后续切换与回退必须匹配。发生变化即停批，重新独立审查，不覆盖旧定义。早期项目回执缺失或不符即停止。示意字段中的占位符须替换为实际值。

```json
{
  "workspace": "<workspace>", "project": "<project>", "action": "switch", "expected": "<plan.expected>",
  "pilot": "<pilot>", "projects": ["<pilot>", "<2>", "<3>", "<4>", "<5>", "<6>"],
  "routes": {"operations": "<ops>", "daily": "<daily>", "news": "<news>"},
  "main": "<merge SHA>", "candidate": "<head SHA>", "operator": "<operator>",
  "review": {"head": "<head SHA>", "reviewer": "<independent>", "passed": true, "evidence": "<review>"},
  "ci": {"head": "<head SHA>", "passed": true, "evidence": "<job>"},
  "accepted": {}
}
```

发布与回退均从已验原合并提交的干净副本执行。若之后 main 前进，先用 `git fetch origin main` 取回最新提交，保留原来的 `candidate` 和 `main`。独立复核新增差异、部署状态及本次动作后，在记录中追加 `recheck`，包含最新 `tip`、原合并 `merge`、独立 `reviewer`、明确通过的 `passed` 和 `evidence`。工具再次核实最新远端和原合并的祖先关系。历史改写或复核与当前主干不符时停批。

回退后使用受管 deliver 再次切换时，将上一轮已核实的完整输出写入 previous_operation，并在 review.previous_operation 中绑定该操作编号。原请求只能查回。回退另填 `switch_receipt` 为当时的完整成功回执，`side_effects_checked` 为已实际核实的布尔值。推广时 `accepted` 以先前已切换的项目 UUID 为键。每个项目填 `environment=cloud`、`candidate`、`spec`（预览的 before.spec）、`project`、`workflow`（General UUID）、`unchanged`（未涉及对象一致）、`passed` 和 `evidence`。每个场景保留 `issue`、`expected` 和 `actual` 状态、`expected_owner` 和 `owner`、`expected_runs`、去重前的 `runs` ID 列表与 `artifact` 证据位置。最后一个项目也须归档同样的验收记录。

## 线上验收

**隔离合成任务必须另建并明确标记。** 严禁拿历史待审卡、实际资料、附件、NAS 或收件服务试跑。只用合成文本与独立临时目录。先记录预期和对照对象，按真实 Run、卡片状态和证据逐项比较。只有试点全部通过才逐项目推广。其余项目分别验证 delivery 和 isolation，任何异常均停止。仅检验明确人工停点时要求相应决定，独立复核不得由实施席代签。

| evidence 键 | 预期与反例 |
| --- | --- |
| delivery | 已授权的低风险合成任务由负责人一次接手，提供产物、自检并到 done |
| proposal、misquoted | 仅展示方案或误转述均不追加审批，可验收则完成，不实施 |
| hold、old_decision、accept | 明确待确认时停审，旧决定无效，有效接受方案后完成 |
| stage、feedback | 明确待实施决定，另获实施授权才继续 |
| checks、check_resume | 等独立前置的自动检查，结果齐全后原席续接 |
| return | 有理由才返工，范围不变，超限停审 |
| external、resume | 外部等待进入 blocked 并释放槽，核实唯一入口、原阶段和实际成果后续接 |
| retry、duplicate | 失败先排查平台重试。并发和重启只接受同一结果，无法归因不得补派 |
| stale、cancel | 过期、错版本、前置取消均不放行。取消后无自动续接 |
| isolation、rollback | 以合成错配输入验证零越权，原卡及其他项目不变。恢复原绑定 后回读，再按新预览切回试点 |

hold、old_decision、return、accept 用同卡，stage、feedback 用同卡，checks、check_resume 用同卡，external、stale、resume 用同卡，duplicate 回查 delivery。各组及其余独立场景使用不同工单。每步只计新增 Run，完整 UUID 不得重复使用。以 [CASES](../runtime/lib/maintenance_release.py) 的预设状态和次数验收。旧决定、重复、过期、取消、隔离、回退观察均零新增，暂时失败含一次平台重试共两次，其余每步一次。禁止按观测结果倒填。

## 验收和一次续接

从 [原始来源规则](../../../skills/collaboration/feipi-multica-operations/references/decisions.md) 构造已核实的 origins。proposal 与 implement 分别绑定授权。保留 authority 为对应原始 ref。后续已授权阶段写入 remaining。旧 human_stop 布尔值不能独立建立或解除门禁。独立复核单独传 review 与 operator。实际原卡和验收来源由运行方查验，不信任外来检查点。

每棒自行回查，将来源数组单独保存为当前用户私有文件。evaluate 和 advance 均传 `--sources "$sources"`，不采信来稿 `checkpoint.sources`。evaluate 只作离线推演。scan 的 records 按原卡 UUID 对应运行方已核对的 record 和 sources，仅作诊断。policy 绑定当前 workflow 指纹。General 未声明可自动映射的人工审批条款，不能用整个流程的指纹增设审批。项目另有强制规则时须核对具体条文并沿原有门禁执行。

advance 在判断和写入前刷新全卡评论。按根帖的回复数逐页查齐，含已解决讨论、机器帖下的成员回复及后续更正。逐项核对成员输入的 UUID、作者、修订和完整正文指纹。成员建卡的 Description 用卡 UUID 和 description_revision 占一项。成员名义和初始版本均不能证明本人原意。代录、无关输入及已被更正取代的部分保留定位，核实后将需保留的历史决定及撤回记录放入 history，无适用决定写 `decisions: []`。编辑过的 Description 不沿用创建人决定。漏项、修订变化或停点缺对应原件条目时不换列，由运行方重读并修正关联后重试。不得自动给新评论定性、要求用户再批或放弃原限制。外部受限原件按原权限在原渠道核实，沿原生 CLI 规则执行。

可用 Kit 时，General 项目当前唯一运行执行 `python3 -IB components/multica/maintenance/operate.py advance "$checkpoint" --sources "$sources"`，私有记录另含 current_run、record.binding、工作流指纹 workflow 和原卡正文指纹 description。独立前置检查使用 check_source（同项目独立卡 UUID）及 check_expires（截止秒）。进入 in_review 后只登记一次原生条件，回读后结束本轮。续接时先重新核实实际事件来源和前置卡交付，event 绑定 wakeup（原唤醒 ID）、issue、source、version、artifact、revision（前置修订）、expires、evidence（须在 checks 内）以及 current、passed 为真、timeout 为假。保留原版本并重绑新状态。同步判断可复用现场复验；advance 的跨运行自动检查还须查到已停用的原登记及其实际 Run，缺少来源或事件一律不换列。其他项目门禁沿既有入口。普通业务副本无 Kit 时按 Todo 所载规则使用原生 CLI，不能信任旧事件或代验。核实一次唤醒和真实续接 Run 才算线上通过。

### 原帖撤回人工等待后重新验收

仅适用于已完成本地检查、允许低风险自动验收且无独立门禁的交付物。一个成员原帖单独要求等待，该决策者随后直接回复原帖撤回要求。保留原任务授权和其他限制。真实批准、返修、独立复核、前置检查和 Blocked 仍走各自的入口。

1. **保留原交付。** 首次从 `in_progress` 进入 `in_review` 时，受管命令在检查点旁保存私有 `.wait.json.review`。交接使用同一可信目录和原回执，不能从来稿重建。旧版回执缺少原帖依据时只支持原运行原修订。跨机器没有可信回执时，先核对原卡和交付记录。
2. **刷新原卡。** 按上节独立重读决定，更新 `current_run`、`record.binding` 和 `origins`，保持交付物、版本、授权、原文和工作流不变。把原帖的 review 从 decisions 移到 history，答复行的 decisions 为空，history 中记录同范围、同版的 withdraw。显式给出的 question、questions、review_ref、review_revision 必须对应原等待。其余来源保持原样。新答复必须是原决策者的直接回复，且此前不存在。只接受原卡修订不变或因这次回复加一。除修订和活动时间外，原卡字段指纹须保持不变。原运行中编辑原帖撤回时，更新该来源修订、内容及决定。
3. **新运行先查事件。** 运行同一条 `advance`。从 CLI 核实唯一运行、原帖及触发评论，没有混合唤醒、重跑、合并触发或已编辑的回复。跨运行必须有精确成员触发归属，答复时间晚于交付换列时间且不晚于新运行创建时间。缺失时间或无法判断先后时保持原阶段。原运行可按原门禁继续。新运行首次返回 `reason=recheck_required`、`target=null` 和 `ticket`，仍在 `in_review`。中断后原运行和原事件重试取回同一 ticket，禁止另造入口。
4. **复验后提交。** 当前执行者重新取回实物并执行适用检查，更新 `record.checks` 为本次新的非空回执标识列表。独立的 `--sources` 中，在撤回答复行追加 `"recheck": {"ticket": "上步返回值", "checks": ["本次回执标识"]}`，两处检查逐项一致，不能复用原运行或签发 ticket 时已有的检查标识。再次执行同一命令，复查触发、所有原件与门禁后才按原范围推进。工具核对关联和防重，检查本身由受信执行者实施，不能把换标识当成重验。
5. **中断先查回。** 同一任务目录串行操作。回执有 `sending` 时禁止重发，按原卡、唯一运行、修订、目标状态和 `confirmed` 查回。发送结果未知时保留现场，由运维核实副作用和当前阶段再恢复。升级异常停止使用新路径，只在无冲突时回退本次代码，保留私有回执，不反向换列。

[OpenAI Agents SDK 的持久化审批与中断恢复](https://openai.github.io/openai-agents-python/human_in_the_loop/#long-running-approvals)要求从可信状态核对具体请求并协调消费。[LangGraph 的中断实践](https://docs.langchain.com/oss/python/langgraph/interrupts#side-effects-called-before-interrupt-must-be-idempotent)建议写前重读外部状态。这里用本地回执、原生触发和两次核验实现。按 Multica 0.15.0 的 [Run 字段](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/agent.go#L520-L545)和[评论修订](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/comment.sql#L500-L530)核对。私有文件只在同一受信执行环境内有效，不能保证跨主机或末次读取与远端提交之间的原子性。可用[合成反例](../tests/test_maintenance_sources.py)复验错人、旧版、混合触发、重复提交和回执丢失。

[Multica 的原生重试](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/agent.sql#L602-L636)会复制评论和触发证据。[运行归属字段](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/agent.go#L677-L698)中的 `retry_of_task_id` 或 `rerun_of_task_id` 即使只出现在 `attribution` 内，也不能签发或消费重验票据。顶层同名字段同样拦截。若最初提交验收的运行本身是一次重试，仅当运行 ID 和原始触发归属均未变化时，可在本运行继续验收自己的提交，不签发跨运行票据。查回原始派发时沿用同一判定。

### 自动检查跨过截止时间

换列和登记唤醒是两次独立的写入。每次提交前取当前系统时间和按 [Python 单调时钟](https://docs.python.org/3/library/time.html#time.monotonic)推算时间的较大值，保留亚秒精度。到达截止秒即停止。客户端检查覆盖查询和回读耗时，无法保证请求在服务端落地的时间。

按 [LangGraph 检查点的恢复原则](https://docs.langchain.com/oss/python/langgraph/persistence)保留已完成步骤。查回原卡、当前责任人、修订、Run 和唤醒清单，与检查点旁的私有 `.wait.json` 比对。

- `expired_before_status` 表示本次未提交换列。
- `expired_before_wakeup` 表示已核实 `in_review`，未创建唤醒。用 `binding` 查验已完成的换列，不重发换列或过期登记。
- `prepared` 表示尚未取得完整回执。若含 `binding`，换列已确认。按 `marker` 查回原登记、事件和执行记录，不能凭超时认定失败。仅 `registered` 记录已核实的唯一唤醒 ID。

过期仅诊断。查清原卡状态、在途和副作用后保留旧记录，按已授权的实际阶段生成新检查点。不得延长旧凭证或改用另一入口。

### Blocked 的唯一恢复入口

- **原线程回复和一次定时等待沿用[平台操作包](../../../skills/collaboration/feipi-multica-operations/references/engineering-waits.md)。** 按原登记使用 `wait.py resume` 复查原帖、成员答复或唤醒回执。离线判断不能作为第二条消费路径。
- **原生依赖完成后重新核实成果。** 确有 Blocked 记录且从 `advance` 恢复时，`wait.kind` 为 `dependency`，`wait.source` 为同项目独立前置卡 UUID。除[恢复记录](../tests/test_maintenance.py)已有字段外，`event.issue`、`event.run`、`event.revision` 分别绑定原卡、当前唯一运行和已验前置卡修订。写前重查前置卡仍为 done 且未变化，过期只诊断。保留原阶段和责任人。短暂失败先查平台重试与副作用，查不到回执不能补发。
- **按线程保存并复核。** [LangGraph 检查点](https://docs.langchain.com/oss/python/langgraph/persistence)支持同一线程的中断续接。这里复用原卡、版本及唯一运行，实际动作仍以平台回读为准。重放旧检查点、取消前置或在回查期间过期均不得换列。

## 只读对账

```sh
python3 -IB components/multica/maintenance/operate.py evaluate "$checkpoint"
python3 -IB components/multica/maintenance/operate.py scan "$project" --ledger "$ledger" --records "$records"
```

`evaluate` 读受信脱敏 JSON，返回判断，绝不写平台。格式见[合成回归](../tests/test_maintenance.py)的 Recovery。顶层为 `card`、`lead`、`runs`（最新在前）、`wakes`、`record` 和可选的 `current_run`。只有唯一、匹配的当前执行可获得目标状态建议。权威事实来自原卡和平台回读，不能从不可信评论直接构造授权字段。

`scan` 只检查已绑定 General 的一个项目。优先用原卡事件。需定时核查时由获准的项目级入口调用一次，命令不安装全局调度、不派发。可省略 `--records`，仅报告缺接手、无执行、失败和待查阻塞。已核实的原卡记录以工单 UUID 为键，包含与当前卡匹配的 `binding`（workspace_id、project_id、id、revision、status、owner）、有效任务 `version`、授权、范围、重试、交付、决定或等待信息。普通评论、时间戳和进度变化不重置同一业务版本的尝试。缺失证据不能判定已交付。有效决定或事件未推进会报告异常。

SQLite 文件只存异常指纹及已核实操作与 Run 的对应关系。两个巡检争用同一账本时，相同异常只报告一次。已持久化的派发意图 `intent` 有 version、key、prepared_at（秒）。仅按操作标记、准确来源、工单、执行者、原始 Run 和准备时间查回。无标记、不唯一或重试记录均不作为原始回执。暂时性失败用已确认未生效的 `receipt`、原始失败时间与业务尝试序号判断 15、60 分钟退避，第三次停止。普通 CLI 未证明可在同一事务排除竞争启动并取回唯一回执，所以到期只报告 `retry_requires_atomic_dispatch`。不要以本地锁、空的活动列表或一次 Run 成功推断平台可安全补派。

## 依据和适用边界

- **逐动作决定。** [OpenAI Agents SDK 的条件审批](https://openai.github.io/openai-agents-python/human_in_the_loop/)与[工具校验](https://openai.github.io/openai-agents-python/guardrails/)支持按调用判断、执行前后检查。这里以 CLI 原卡和范围重读实现，没有假定 SDK 回调覆盖本机命令。[执行追踪](https://openai.github.io/openai-agents-python/tracing/)用于区分工具动作和结果，仅保存本地脱敏摘要。

- **简单任务由一席核实交付。** [Anthropic 的工作流实践](https://www.anthropic.com/research/building-effective-agents)强调实际反馈、检查点和停止条件。两次返工是本地限制。独立门禁继续由项目规定。
- **先对账再决定。** [Symphony 规范第 7、8 节](https://github.com/openai/symphony/blob/main/SPEC.md)提供占用、运行、重试和状态复核的依据。本地退避有上限，未移植全局调度。CLI 0.15.0 的 `issue status` 没有版本及整卡领取条件。可复验反例为末次读后另一线程或唤醒先排队。
- **平台语义以实测为准。** [Multica Workflow](https://multica.ai/docs/workflows)和[单卡唤醒](https://multica.ai/docs/issue-wakeups)说明换列交接、原席保留、事件和过期处理。项目切换不触发存量卡，仍须核对实际路由、续接步骤和运行次数。

## 运维、日常和资讯

新增项目和迁入统一负责人时使用[双端项目接入](feitato-trial/README.md#换机或接入一个新项目)。以下步骤只用于已登记专用角色的历史恢复。不要为已接入双端的项目重新配置旧负责人。

以同一批次的 routes 固定项目，按 operations、daily、news 依次执行。填写 kind、project 和已核实的全部仓库验收证据。运行 python3 -IB components/multica/maintenance/operate.py routes plan "$request" 取得 expected，补入私有记录再用 apply 执行，使用 verify 回读。计划中的卡片和唤醒指纹含历史停点，出现变化停止。日常与资讯仅补空缺负责人。运维原身份只更新模板与版本。资讯核对暂停状态、触发器、指派与执行方式，不启用或补发。

回退在私有记录追加 rollback 为真、成功的 receipt 和已核实的 side_effects_checked，重新 plan，用 routes rollback 恢复项目绑定。运维指令版本单独管理。完成全部试点与回退演练后才清理无项目引用的旧定义。

日常和资讯项目每次切入都要保留完整的 `apply` 成功回执和独立复核材料。回退预览的 `expected` 包含整份回执。复核时核对切入编号 `operation` 和应恢复的负责人 `restore_owner`，每次回退都要使用新的 `review.evidence`。若复核记录中填写了 `review.expected` 或 `review.operation`，必须与本次预览一致。

写入前在原账本核实该项目唯一仍有效的切入，并登记本轮回执、预览和复核的对应关系。回退完成即关闭该轮。即使两轮现场相同，旧回执和已用的回退复核也不能用于新一轮。按原请求查回不会重新激活旧切入。旧版没有切入编号时，只能核对已确认的完整结果，不得补写或改造历史回执。

若切入时刚设置负责人就中断，用原 `apply` 请求查回。只确认负责人设置后，在原机用原账本重新预览，核对 `owner_step` 和现场，独立复核后只续做切换流程。成功回执保留首次切入前的空负责人和已确认的设置步骤。缺少步骤、现场发生变化或无法确认归属时保留现场，不得声称已完整恢复。

原无负责人时，回退先恢复默认流程，再清除本次新增的负责人。若第一步已生效但回执丢失，保留成功回执，按以下顺序恢复。

1. **用原回退请求查回。** 在原机和原账本执行同一条 `routes rollback`。若只核实了流程回退，命令提示剩余步骤须重新预览，此时不会清除负责人。结果不明或现场有其他变化时停写。
2. **只复核剩余变更。** 保持 `rollback=true` 和原 `receipt`，重新核实 `side_effects_checked`，用 `routes plan` 更新 `expected`。取得同版独立复核，将本次清除负责人的新证据填入 `review.evidence`。保留原请求和新请求各一份。
3. **执行并核实。** 对新请求执行 `routes rollback`，核对 `after` 与原 `receipt.before` 一致。清除时若又丢失响应，只能用这份新请求查回。原来就有的负责人始终保留。缺少同账本的切入回执、回退步骤或复核绑定，或无法唯一匹配时停写，不能改历史记录补证。

## 本机只读巡检

在官方 daemon 的登录用户下运行 runtime/audit.py。仅核对已绑定 General 的活动项目，异常变化写入私有状态目录。默认每 30 分钟运行一次。只读巡检没有派发权限。接续依靠原生事件和唯一的原卡等待，不能证明副作用未发生时不补发。合成卡使用保留前缀 [KIT-SYNTHETIC:十二位小写十六进制批次号] 和空格，避免产生真实用户通知。通知客户端来源为 notifications/task-notifications.py，偏好和投递记录保存在本机。

普通验收摘要只供显式预览。自动提醒须有[本人待决请求的核验记录](../notifications/README.md)，只看列名、模板、标签或等待时长都不会发出。旧客户端切换前先核对记录来源和未确认投递，否则真实待决也会静默。
