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

1. 重读所有受管项目及未绑定对象、流程版本、角色、权限、技能内容、运行时、订阅、进行中的 Run、旧等待和未消费事件。按实际项目逐项比较，不预设项目总数。只要旧等待仍引用原步骤摘要，保留原版与原入口。先排空或凭原消费回执证明安全，禁止修改旧请求适配新摘要。发现漂移立即停止相关批次。
2. 先单独通过 `./workbench multica apply` 选择需求管理包和需求席，核对挂载的操作包已提供认证、核权与原生提及能力。保留现有并发和私有调用范围。共享操作包、工程四席和两份 Workflow 分批复核，不得借需求席升级一并发布。工程交付键迁移和共享等待未就绪时先保留旧版。角色默认并发仅用于新建。跨项目更新前重核全体引用，不能单用版本号判定包内容。
3. 私有请求包含 workspace、phase、pilot、excluded 和 sources。phase 先用 pilot。pilot 取获准首卡 UUID，excluded 为明确暂停或保护中的卡号 UUID 数组。sources 为授权和原文的最小定位数组，每项只有 issue、comment 两个 UUID 和 revision 整数。首轮只读这张卡，需求席依定位重核原始反馈、验收试跑和后续要求。定位不是授权。禁止用其他卡替代。
4. 从已验 Kit 根执行下列入口。plan 只预览。角色、指令、技能或包未就绪时无写入参数。apply 只在管理终端、单写域和同版验收后运行。每次只处理一步，依次为 create 和 schedule。每步重取计划及其 expected，查回工作区唯一调度、项目留空、目标需求席、模式、时区、触发器数量和其他订阅摘要。暂停计划保持暂停，已有项目订阅不随它改变。不得直接执行预览里的 args。

~~~sh
./workbench multica maintenance monitor plan "$request"
./workbench multica maintenance monitor apply "$request"
./workbench multica maintenance monitor verify "$request"
~~~

请求的 approval 含 workspace、action、expected、operator、candidate、main、review、ci、exclusive_evidence 和 rollback。review 与 ci 均含 head、passed 和 evidence，review 还需独立 reviewer。candidate 为已验 head，main 为以它为第二父的合并提交。主干继续前移时沿已有发布规范补 recheck。先查真实回执，不能手填推断替代。申请的 action 和 expected 必须对应本次私有预览。缺管理终端时交还写域，只给授权操作者必要参数和脱敏差异。

5. verify 通过后由原调度执行首卡。以运行、原始判断、差异、授权、交接评论、原席接手与同阶段复跑零重复为证。只读 `monitor scan` 使用空的内存账本作诊断，不能代替真实重审或复跑。未验收前不扩围。
6. 仅在实际回执成立后把 phase 改成 workspace，保留原试点和排除范围，新增 pilot_receipt。记录 root、comment、revision、operation、batch、run、owner、evidence、另一次 replay_batch 和数值为零的 replay_count。核对原交接确由需求席发出且只有一个对应原席完成执行，复跑证据另由独立席查实。重新 plan 后只允许 expand 原计划。扩围移除试点原文定位，重读在用项目、排除项和旧订阅。事件和周期共用同一筛选器。
7. 异常先停止扩大范围。超时先查原调度及运行，不能重发创建。只有确认仍是本批次的唯一调度且无人并写，才用原生 autopilot update 对本次调度暂停，复核没有新触发。扩围异常时核实原版指令与回执后恢复原指令，保留暂停。包、角色和流程按同一前态及依赖逆序回退，核实权限、版本、路由及无关对象。不得恢复暂停订阅、删除运行历史或重置原卡。

## Delivery 迁移边界

只接受键 `delivery` 和显示名 Delivery。CLI 0.15.0 的 issue-status update 不支持改键，create 会把新列加入 Default。project workflow set 的 dry-run 与 map 只预演项目切换，覆盖不到无项目卡及历史。不能由改名、新建同名列、归档或兼容分支代替迁移。

先导出脱敏前态和计数。清点状态身份、默认和所有自定义流程及其前后边、未绑定与归档项目、全部当前卡、历史两端、停用指令、等待摘要、角色模板和历史配置。须经官方受管路径确认保留原身份与审计追溯、事件抑制、回退批次和快照边界，才能排他执行。不得直改数据库、删除审计或重写共享提交。预演须验证重复执行不变、逆向还原、进入减离开等于现存、无新增执行、无误唤醒、原等待保留。漏边、漏卡、替换负责人或旧回执混用均停止。无正式入口的部分逐项保留残留计数、影响及恢复条件，独立重审路径可以先验证。

## 回归

在 Kit 根运行 `bash skills/collaboration/feipi-multica-operations/tests/run.sh`。其中 `test_reassessment.py` 使用合成快照验证时钟、竞争、过期、未知副作用、范围、试点、旁路订阅、并发与原席，不连接真实业务。
