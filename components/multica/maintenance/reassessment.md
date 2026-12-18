# 工作区异常重审与交付列迁移

## 适用边界

[Cursor 的自动化](https://cursor.com/blog/automations)用事件和时间触发 Agent。[OpenAI 的工程实践](https://openai.com/index/harness-engineering/)定期处理日常工作难以覆盖的积累问题。这里保留原生事件的时效，用每日一次的工作区重评覆盖没有新消息的异常。频率和门槛是本项目的配置，两处实践都没有保证 Multica 上的唯一派发。

在官方 Cloud 与 CLI 0.15.0 核过 [Autopilot](https://multica.ai/docs/autopilots) 和 [Issue Wakeup](https://multica.ai/docs/issue-wakeups) 的创建、更新和触发参数。前者用 run_only 承载周期工作，后者继续处理原卡的具体条件。不依赖平台自动重试，也不为重评逐卡建定时或每日开卡。CLI 的字段投影发生在客户端，只缩小送进模型的上下文。按 [LangGraph 的中断与重放约束](https://docs.langchain.com/oss/python/langgraph/interrupts)把读取、预约和副作用分开。跨设备时本机锁和账本均不能证明独占。

## 两条入口

- 原席发现人类更正、反复退修、重试耗尽或假设冲突时，按操作包的 `references/reassessment.md` 核对既有原生回复和等待。无授权或已在途时不重派。确有委派需要时退回同一工作区的需求管理员。General 读取项目负责人，工程读取四个固定 handler 和双向边。无明确原席的阻塞卡回原等待入口。
- 需求管理员从唯一工作区级 Autopilot 取得同一范围。默认香港每天 09:00，按实时项目和流程引用取在用清单。Todo、In Progress、In Review 和 Delivery 默认 24 小时，Blocked 为 48 小时。最近失败耗尽重试和同版重复退修可提前进入。上次重审后无变化也每 24 小时重评。状态事件和正文变动分别作为阶段和进展时钟的保守依据，成员讨论和变更触发复查。普通机器人留言不推迟期限。交付证据、文本暂停和实际等待仍要按原文核实，时钟只用于筛选。
- 需求席按需求管理包的 `references/reassessment.md` 运行。只核实候选，冲突只诊断。保留原始输入、受限摘录和后续决定的分别定位。过往试跑的阶段约定不能变成永久审批。纠正派生约定用描述修订基线，重读后重新批次核对。原授权、阻塞、独立验证和实际生效分开判断。不得由需求席实施或批准。
- 阶段进入事件、工作区、项目、卡号和阶段决定同一个请求号。批次号、设备、机器人留言及版本变化不会生成另一个请求。预约在本机唯一事务内完成。原席接回前核对原卡、版本、竞争者和已有效果，只有可证明独占才使用一次原生入口。未知结果、旧回执、重复预约只查原请求。多设备未排他时仅诊断。保持 `dispatch=false`，不启用全局派发。旧的本机 General 对账不执行重审派发。

## 受管发布

先在运维项目记录同版独立复核、CI、Merge commit、回退快照及证据。用当前项目私有目录的 JSON 文件，权限 0600。工作区、项目、试点、来源定位、凭据和实际回执不入仓。

1. 重读所有受管项目及未绑定对象、流程版本、角色、权限、技能内容、运行时、订阅、进行中的 Run、旧等待和未消费事件。按实际项目逐项比较，不预设项目总数。逐笔核对原始等待及其消费、发出、封存和原席运行轨迹。已恢复的历史可继续重评。未消费等待先排空或按下节保护原入口，禁止修改旧请求适配新摘要。发现漂移立即停止相关批次。
2. 先单独通过 `./workbench multica apply` 选择需求管理包和需求席，核对挂载的操作包已提供认证、核权与原生提及能力。保留现有并发和私有调用范围。共享操作包、工程四席和两份 Workflow 分批复核，不得借需求席升级一并发布。工程交付键迁移和共享等待未就绪时先保留旧版。角色默认并发仅用于新建。跨项目更新前重核全体引用，不能单用版本号判定包内容。
3. 私有请求包含 workspace、phase、pilot、excluded 和 sources。phase 先用 pilot。pilot 取获准首卡 UUID，excluded 为明确暂停或保护中的卡号 UUID 数组。sources 为授权和原文的最小定位数组，每项只有 issue、comment 两个 UUID 和 revision 整数。计划从原卡的项目、原阶段进入事件、实际席位与流程步骤生成 pilot_binding。执行时须与当时的绑定一致。首轮只读这张卡，需求席依定位重核原始反馈、验收试跑和后续要求。定位不是授权。禁止用其他卡替代。
4. 从已验 Kit 根执行下列入口。plan 只预览。角色、指令、技能或包未就绪时无写入参数。apply 只在管理终端、单写域和同版验收后运行。每次只处理一步，依次为 create 和 schedule。每步重取计划及其 expected，查回工作区唯一调度、项目留空、目标需求席、模式、时区、触发器数量和其他订阅摘要。暂停计划保持暂停，已有项目订阅不随它改变。不得直接执行预览里的 args。

~~~sh
./workbench multica maintenance monitor plan "$request"
./workbench multica maintenance monitor apply "$request"
./workbench multica maintenance monitor verify "$request"
~~~

请求的 approval 含 workspace、action、expected、operator、candidate、main、review、ci、exclusive_evidence 和 rollback。review 与 ci 均含 head、passed 和 evidence，review 还需独立 reviewer。candidate 为已验 head，main 为以它为第二父的合并提交。主干继续前移时沿已有发布规范补 recheck。先查真实回执，不能手填推断替代。申请的 action 和 expected 必须对应本次私有预览。缺管理终端时交还写域，只给授权操作者必要参数和脱敏差异。

5. verify 通过后由原调度执行首卡。以运行、原始判断、差异、授权、交接评论、原席接手与同阶段复跑零重复为证。只读 `monitor scan` 使用空的内存账本作诊断，不能代替真实重审或复跑。未验收前不扩围。
6. 仅在实际回执成立后把 phase 改成 workspace，保留原试点和排除范围，新增 pilot_receipt。记录 root、comment、revision、operation、batch、run、owner、evidence、另一次 replay_batch、replay_comment 和数值为零的 replay_count。原席完成后，需求席按需求管理包的「一次交回」复跑，在同一线程留下静默回执。replay_comment 指向该条原始评论，正文为单独一行的 /note、空行和 `Kit replay <operation> <batch> <replay_batch> <run> 0`。批次须不同。独立席按原帖、完整讨论、原阶段归属、实际运行及复跑记录交叉验证。只填零、原席不符、第二次交接、重试或合并触发均不放行。重新 plan 后只允许 expand 原计划。扩围移除试点原文定位，重读在用项目、排除项和旧订阅。事件和周期共用同一筛选器。
7. 异常先停止扩大范围。超时先查原调度及运行，不能重发创建。只有确认仍是本批次的唯一调度且无人并写，才用原生 autopilot update 对本次调度暂停，复核没有新触发。扩围异常时核实原版指令与回执后恢复原指令，保留暂停。包、角色和流程按同一前态及依赖逆序回退，核实权限、版本、路由及无关对象。不得恢复暂停订阅、删除运行历史或重置原卡。

### 创建、加时与核验

- **写前核对管理端。** 在已复核的最新主干检查原机发布锁、跨设备独占和原有发布账本。存在未决请求时，先由原受管入口核实恢复结果。不得换旧版本、另起配置目录或删除记录绕过保护。
- **共享账本和原生回执缺一不可。** 管理端在设备锁和原运维账本内预约本次请求，未集成共享发布入口时禁止上线。发送前只登记请求摘要，原生响应验明后再登记回执摘要，最后按同一目标回读。中断后原请求只查回。仅有意图、缺原生回执、原件与摘要不符或对象已替换时，两端保持停写。即使现场出现同名调度也不能补认或解锁。
- **沿用原生写入回执。** 在同一管理员配置目录和同一工作区按顺序执行。创建时保存调度 ID。加时前必须仍是该对象，且没有触发器、触发时间或运行。加时后还须核对原生触发器 ID、所属调度及首次计划时间。扩围也要沿用原对象。相同名称、指令和时区不能代替 ID。
- **原样提交定时规则。** `--cron` 传完整的 `TZ=Asia/Hong_Kong 0 9 * * *`，`--timezone` 单独传 `Asia/Hong_Kong`。两项都按声明逐字核对，包括加时回执、回读和需求席执行前检查。缺前缀、重复前缀或独立时区错误都要停写，不能按下次时间相同放行。[CLI](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/cmd/multica/cmd_autopilot.go#L911-L916) 分开发送两项，[服务端](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/autopilot.go#L1708-L1721) 计算时间，[存储](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/autopilot.sql#L215-L228) 保留原值。隔离测试须直接返回发送值。线上版本仍以现场回读为准。
- **单独刷新需求管理包。** 同日修订保留 v2。仅在已验合并主干、原机旧意图已核清、写域独占、需求席空闲且保留回退快照时，管理员执行 `./workbench multica apply --refresh-requirements-skill`。核实预览只含该包，旧摘要以 `aa5ba82f` 开头，目标以 `14c849a5` 开头。程序比对完整摘要。无共享账本、内容漂移或反向覆盖均停写。丢响应沿同一入口查回，禁止重复导入。复核四个文件及原绑定，再重新 plan，不得复用旧摘要。回退须单独复核，不以该入口强刷。
- **核对首次时间。** 按[官方调度计算](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/service/cron.go#L14-L31)取严格晚于创建时刻的首个日程。本计划固定为香港每日 09:00，恰好 09:00 创建取次日。需求席和管理端共用计算。加时返回和后续回读保留触发器创建时间与首次计划，提前、错时、跳日或证据不足时保持未决，不重发。平台计算与落库跨过边界时只查证原件。同版需求管理包也须按实际内容复核，发布前单独预览并校验，旧内容不可直接启用。
- **核实每次回读。** 每步计划、写前复查、写后回读和 verify 都比对 autopilot list、get、trigger-list 与 runs。首次写入两步的回读必须尚未触发。后续逐页核对记录属于原调度和原定时触发器，时间不得早于首次计划。只读任务复验已创建对象时，从已核实的发布回执取 after.monitor_receipt，原样加入私有请求的 monitor_receipt，不能从待验对象倒填。管理终端只认自己的持久记录。
- **先记请求，再发一次。** 管理端在 CLI 配置文件旁按工作区保存私有的 `monitor-<工作区 ID>.json`。先写 pending，写后检查全部通过才写 confirmed。即使网络超时后看不到对象也不能重发。缺失回执、原对象被替换、提前运行或运行记录不完整时，保留原文件和原生记录，停止下一步。不删除文件或换目录重试。同机文件锁不能证明跨配置目录或跨设备独占。
- **异常时核对原件。** 发布者查原请求、原生返回、完整清单、运行和订阅变动。只在确认唯一目标和排他后按第 7 步暂停本次调度，回读目标、触发器、运行及旁路订阅。暂停不撤销已发生的运行。结果无法核实的 pending 仅供查证，不能由同名对象自动补齐。保留不确定状态，交原发布者对账。

[CLI 0.15.0 的调度命令](https://github.com/multica-ai/multica/blob/2e230d5e4/server/cmd/multica/cmd_autopilot.go)由 get 与 trigger-list 分别读取同一详情接口。[原生响应](https://github.com/multica-ai/multica/blob/2e230d5e4/server/internal/handler/autopilot.go)提供对象标识、触发器归属和带总数的运行列表。两次读取能发现部分并发变化，不能提供事务隔离。沿用上文的中断重放约束，丢回执或读回不符时不自动重试。

### 试点交接与投递

CLI 0.15.0 的原卡 Run 可读到 `delivered_comment_ids`。同版的[数据库迁移](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/migrations/157_agent_task_delivered_comments.up.sql#L1-L8)区分计划合并与实际投递，[运行展示](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/packages/views/issues/components/comment-runs.ts#L131-L148)还核对后续补充。投递只能说明评论到达某次运行，无法证明发生了第二次业务执行。Cloud 服务版本仍以现场为准。

扩围按整张试点卡的运行核实。原交接须是原席完成运行的唯一触发和实际投递。其他运行即使触发源不同，只要也收到同一请求的交接、复制件或复跑说明，就保留试点范围。交接后缺少投递证据时先回查。与本次请求无关的独立投递不影响核验。

## 原帖等待跨版本接管

先让原版能独立恢复的等待沿原入口收尾。前置未完成的一次唤醒仍阻止相关发布，不为升级关闭。跨版仅接管可证明原卡、原阶段、原授权与固定工程席或 General 原项目负责人的原帖等待。General 要求原项目仍在用、绑定同一流程、仅 Todo 由负责人接手，登记席、当前负责人和受派 Agent 一致。预演及写前、写后都要重新核对。接管后首次消费只接受唯一原帖成员答复触发的单条投递。

以已验操作包根为工作目录，按其中 `references/engineering-waits.md` 运行 `python3 scripts/wait_transfer.py "$issue" "$steps"`。steps 是私有的完整目标步骤数组，使用真实席位和键。分别以当前和拟发布步骤预演，保存原始登记摘要、卡修订、原流程快照和两个输出。指令单独变化也会改变等待指纹。反复预演须相同且 dispatch 为 false。定时、嵌套、已有成员答复、部分消费、原阶段本身改键或轨迹不全时保留原入口，暂停受影响批次。

1. 独立席复核同版预演和回退后，在排他写域中重取原卡、等待、全量引用、运行与流程。仅授权发布方可通过官方 CLI 的 workflow update 单独改 description，在原说明的版本和键标记之前逐行加入精确的 marker。保留全文、现有有效指纹和原步骤，回读逐项比对。登记指纹不会消费答复。原卡文本或自报的摘要均无权放行。
2. 单独发布操作包时用当前步骤的 marker，查回完整包内容。待原席能核实接管后，再为目标步骤补登记目标 marker。若需要官方历史改键，须在受管迁移窗口中保证事件暂停、接管包就绪和目标指纹生效后才恢复接收，普通 apply 不能绕过改键门禁。每次切换前后读回预演，确认目标 installed 为真、原始记录不变、没有新增运行。普通流程发布只带入本次仍需保护的目标指纹，完成的历史无需保留旧键。
3. 预演、写入前和回读均重查原证。单键登记须查未按动作过滤的完整时间线，并用原登记运行、原帖、原阶段核实属性与修订。指纹核准后新增属性变化也会使旧等待失效。此时不更新流程，不补写凭证，保留原记录交由原席查证。两次读取不能代替排他窗口。
4. 任何漂移先停批。未消费且无并写时按快照逆序恢复原步骤、说明与包，再核对原入口和登记摘要。已经消费或换列时只查原请求与封存，禁止因回退重新发送。原帖真实新答复仍须由原席按原凭证核权，不从预演或等待时长推定批准。

## Delivery 迁移边界

只接受键 `delivery` 和显示名 Delivery。CLI 0.15.0 的 issue-status update 不支持改键，create 会把新列加入 Default。project workflow set 的 dry-run 与 map 只预演项目切换，覆盖不到无项目卡及历史。不能由改名、新建同名列、归档或兼容分支代替迁移。

先导出脱敏前态和计数。清点状态身份、默认和所有自定义流程及其前后边、未绑定与归档项目、全部当前卡、历史两端、停用指令、等待摘要、角色模板和历史配置。须经官方受管路径确认保留原身份与审计追溯、事件抑制、回退批次和快照边界，才能排他执行。不得直改数据库、删除审计或重写共享提交。预演须验证重复执行不变、逆向还原、进入减离开等于现存、无新增执行、无误唤醒、原等待保留。漏边、漏卡、替换负责人或旧回执混用均停止。无正式入口的部分逐项保留残留计数、影响及恢复条件，独立重审路径可以先验证。

## 回归

在 Kit 根运行 `bash skills/collaboration/feipi-multica-operations/tests/run.sh`。其中 `test_reassessment.py` 使用合成快照验证时钟、竞争、过期、未知副作用、范围、试点、旁路订阅、并发与原席，不连接真实业务。

单独重放本次反例时，在 `components/multica/tests` 执行 `python3 -m unittest test_wait_transfer test_reassessment`。只复制元数据而缺原运行和换列轨迹时应报告冲突。两种完整的恢复记录均可进入下一阶段重评。未消费登记在预演、切换、回退中保持原样，只有原帖有效答复可恢复一次。
