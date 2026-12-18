# 本人待决提醒

`task-notifications.py` 仅提醒本人现在能操作的请求。验收摘要仍可用 `--preview-issue` 在本地查看。In Review、机器检查、超时、标签和评论模板均不能触发自动提醒。只有已启用 `decision` 的项目且原卡仍在 Blocked、没有未解除依赖时，才核验请求。保留项目偏好和私有视图。客户端不写卡、不审批、不派发。

## 接入前提

**没有可信来源时，自动提醒为零，包括真实请求。** 在取得当前版本的独立复核和来源实测前，保留原客户端及原订阅。下方单次核验程序只做本地预览，未部署外部采集器。不得从评论声明、模型输出或仓库文件生成可信记录。

通知服务的私有配置将已核实的 Telegram 私聊与 Multica 成员 `decision_owner_id` 绑定。GitHub 审批另需同一人的数字 `github_user_id`。设置 `decision_source` 指向核验端原子替换的私有 JSON 文件，绝对路径、普通文件、当前用户所有、权限 0600。配置、来源文件及其父目录必须与任务写域隔离。同一系统用户下单靠文件权限不能鉴别写入者，无法隔离时不要启用。

核验端从原系统核对本人权限、有效请求、候选、证据、选项和影响，只给当前待办提供动作。撤回、已处理、过期或换候选时移除，暂时无法确认时用无动作标记替换。接入端以工单 UUID 为键，每卡一条记录。下表是单条记录的约定。受管快照将其存入 `records`，传统订阅仍读取原有平面格式。完整合成示例见 `../tests/test_task_notifications.py` 中的 `register` 和 GitHub 审批用例。

| 字段 | 取值与核对 |
| --- | --- |
| `workspace_id`、`project_id`、`issue_id`、`revision`、`description_revision`、`last_activity_at` | 核实请求时的原卡和版本。客户端再读原卡，版本或活动时间有变化就等重新核查。 |
| `request_id`、`candidate`、`current_candidate` | 同一动作的稳定请求 ID、请求所指候选、从原系统独立查得的当前候选。两者须相同。卡片正文前 2000 字须有完整候选标识，无关联 PR 的历史提交情形按下述正式版本与标签回执核对。 |
| `decider_id`、`chat_id`、`state`、`can_act` | 具名成员和已核实私聊须与配置一致，状态为 `pending`，本人此刻可操作为布尔值 `true`。 |
| `checked_at`、`expires_at` | 带时区的核验时间和请求截止时间。核验结果最多使用 120 秒，且在截止时立即失效。时间只能使记录失效。 |
| `comment_id`、`comment_revision`、`author_id` | 已核实的协调席顶层待决摘要和作者。仅从原卡取回同版、无回复且未解决的 `### 待你决策` 摘要。新回复需先核实是否已处理。仅下述无关联 PR 的正式晋升改用原系统回执生成摘要，不能同时提供评论字段。 |
| `source`、`source_ref`、`action`、`entry` | 必须符合下表的一种来源。链接严格匹配，不转发评论里的任意网址。 |

| 来源与动作 | 原始证据及直达入口 |
| --- | --- |
| `binding_user_record` / `owner_choice` | 本人在原卡明确保留的决定。用 `source_ref` 和 `source_revision` 回查原始成员评论及修订，入口为工作区内该卡的 HTTPS 链接。原文含义和授权范围由受信核验端确认。 |
| `live_protection_rule` / `github_deployment` | 核验端回查 [GitHub 待部署](https://docs.github.com/en/rest/actions/workflow-runs#list-pending-deployments-for-a-workflow-run) 和本次运行。`run` 含 `repository`、`id`、`run_attempt`、`head_sha`、`status=waiting`、空 `conclusion`、`environment_id`、登录主体 `user_id`、该环境具名用户 `reviewer_user_ids` 及 `current_user_can_approve=true`。团队资格不能代替具名核对。`source_ref` 用冒号依次连接仓库全名、运行号、尝试号和环境 ID。入口固定到该次 Actions 运行的 `attempts/N`。 |

## 投递与恢复

**已经看到更新的卡片时，旧修订不能重新产生动作。** 客户端按工作区和原卡 ID 持久保存最高修订。每一页读到的修订都参与核对。后页失败时保留新修订，先前完整快照仍作为游标。原卡、前置卡、协调席摘要和本人原始决定分别按对象核对，普通等待、暂时离队、全局退避中也保留已确认的更新。即使下一次只读到旧副本，或卡片短暂离开队列，也不能重发旧请求。不依赖列表状态或项目归属来登记同工作区、同卡、本人通道的来源指纹。首次建立基线或列表仍显示旧项目时也登记，动作前仍须与列表和实时原卡的项目分别核对。成功读取完整来源时已消失或明确撤回的请求按指纹与修订失效。首次迟到的有效请求仍可正常处理。来源读取失败时停止该次处理。新请求或更高修订仍须重新核实资格和去重回执。预览只在本次临时目录内保留这一记录。

按 [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/human_in_the_loop/#keep-approval-state-on-the-server) 将可信身份与展示文本分开，按 [LangGraph](https://docs.langchain.com/oss/python/langgraph/interrupts#when-approval-lives-outside-the-graph) 在重试前重新核对当前请求。外部状态在核验与送达之间仍可能变化，实际审批始终由原系统控制。

同一状态文件由进程锁保护。按工作区、项目、工单、请求、动作、候选和决定人留存摘要指纹。投递前先记 `unknown`，成功记录消息 ID。明确拒收才退避重核。断线或进程中断保留 `unknown`，先按原渠道核对，无法确认时不补发。旧批次隔离在 `legacy_pending`，已知历史评论沿用去重。不得清空状态强制重试，跨机独立状态文件不保证去重。

**单条拒收只暂停该指纹。** 客户端将消息格式或大小拒收（400、413、422）记入 `retries`，继续核验同批其他请求。整批处理后仍报告拒收，已成功项保留独立回执。下一轮仅重试已过退避时间且重新核对仍有效的请求。

**通道拒收暂停整批。** 401、403 和限流等沿用全局 `retry_at`。依照 [Telegram Bot API](https://core.telegram.org/bots/api#responseparameters) 的 `retry_after` 等待，至少 60 秒。按[同一聊天的发送频率建议](https://core.telegram.org/bots/faq#my-bot-is-hitting-limits-how-do-i-avoid-this)，同批尝试之间保留间隔。请求超时和服务端错误保持结果未知，不能凭退避时间推断未送达。

上线前用隔离状态和模拟投递运行 `python3 -m unittest discover -s components/multica/tests -p test_task_notifications.py`。对比切换前后的有效请求、误报、重复、来源延迟与权限。出现差异就停止切换，保留新旧回执。恢复旧版本前先核对未发送批次和已送达请求，防止旧队列重放。

## 发行提醒的证据与边界

本次漏报暴露了两个问题。原来的缩短样例丢失了发行卡的段落结构。实现又用单行措辞同时判断历史记录和发行候选，软换行可能改变结论。现在把原卡的查找线索与原系统的事实分开。四项检查都通过才允许生成入口。

| 检查 | 可信依据 | 缺失或冲突时 |
| --- | --- | --- |
| 范围和来源 | 本轮任务身份、私有视图、原卡、项目绑定、GitHub 仓库 ID 及启用的正式工作流 | 来源不唯一或查询不完整，停止定位。正文链接不决定查询地址 |
| 候选关联 | 已有发行记录或已合入的原生关联 PR。缺少两者时，仅在下述限定条件下按版本查标签，标签最终提交必须等于正式运行的 `head_sha` | 不从历史 SHA 选候选。原卡有冲突、用途不明或标签移动，返回 `unverified` |
| 本人资格 | 服务端跨端身份绑定、隔离只读 GitHub 用户、同一环境的具名审核人及当前 `current_user_can_approve`，投递前核私有接收绑定 | 身份不可核交运维。已证实非本人或不可操作则撤下。正文、标题、URL、审批措辞均不能授予资格 |
| 当前尝试 | 等待列表与运行详情一致的仓库、运行、尝试、环境及待部署请求。发送前重新核实，客户端持久化最高尝试号及回执 | 旧尝试、已撤回、已处理、过期证据均不投递。暂时读失败保留故障标记 |

**何时需要上游补充定位。** 多仓、多版本、多个未分清用途的提交、缺少可见版本或关联项、替换候选、非约定工作流，均不能靠补写一段自然语言解决。由发行系统提供与原卡绑定的 `git.release.authorization`（下述版本、仓库、标签、完整提交和环境），或在适用时提供唯一可回查的已合入 PR。还须让原卡首屏明确展示唯一当前提交，并消除冲突。字段损坏先修来源，已有冲突不能降级绕过。一个版本可能对应多张卡时，接入端须先用可信映射选定原卡，不能把全部 Blocked 卡逐一猜配。检查无法证明关联时，运维接收缺项，用户端保持静默。

## 单次核验 GitHub 待部署请求

在已核实的 Kit checkout 中运行。参数只选择已有私有视图和原卡。程序不接收授权文件，也不创建绑定。无须安装服务。

```sh
python3 -IB components/multica/notifications/verify-deployment.py --check-access
python3 -IB components/multica/notifications/verify-deployment.py --view "$VIEW_ID" --issue "$ISSUE_ID"
```

1. **核对范围与主体。** 使用本次任务的官方 CLI 回读当前成员、私有视图归属、项目和原卡。按 Multica 0.15.0 的[身份绑定逻辑](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/github_user_identity.go#L374-L387)和[资料返回字段](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/auth.go#L131)，只从服务端生成的 `github_noreply_email` 提取数字 ID，连同 `github_login` 交叉核对 [GitHub 当前主体](https://docs.github.com/en/rest/users/users#get-the-authenticated-user)。不采信同名登录、可编辑 Git 邮箱或工单中的账号声明。字段缺失时仍能核对仓库和运行，但无本人预览。
2. **定位已有发行。** 使用项目绑定的仓库和原卡已有的 `git.release.authorization` 记录，核对 `release-tag-authorization.v1` 的工单 ID、仓库、标签、目标 SHA 和环境。无该记录时，手动晋升可使用原生关联的唯一已合入 PR。要求平台快照有效，回查 [GitHub PR](https://docs.github.com/en/rest/pulls/pulls#get-a-pull-request) 确认合入目标仓库的 main，且首屏只有一个完整候选 SHA 和一个正式版本标签，二者都与原系统一致。这两条路径均核对首屏完整 SHA 的唯一性和版本标签冲突，包括 Markdown 强调的候选。首屏前 2000 字内的标识须完整连续，边缘后续字符只用于排除截断误认。旧标签推送可以省略工作流 ID，显式提供时必须是正整数。手动晋升必须提供该 ID。去除常见行内格式的结果只能排除冲突，不会把拼接的提交或标签当作证据。此检查不等同于完整渲染 Markdown。没有可靠关联就报告缺项。存在冲突时不切换来源。不读取置顶 JSON，不要求补写批准。标签、评论、外部等待和元数据中的 `approved` 均不能证明审核资格。
   - **没有发行字段且原生 PR 清单确实为空。** 仅核对受管入口选中的原卡。项目只能有一个 GitHub 仓库资源。用 [GitHub 仓库](https://docs.github.com/en/rest/repos/repos#get-a-repository)核实全名、数字 ID 和可用状态，按固定文件名获取[当前工作流](https://docs.github.com/en/rest/actions/workflows#get-a-workflow)，要求路径和启用状态匹配。用指定原卡首屏唯一可见的正式版本 `vX.Y.Z` 和项目仓库定位 [GitHub 标签引用](https://docs.github.com/en/rest/git/refs#get-a-reference)。核对精确的 `refs/tags/版本` 和目标类型。附注标签还要按对象 SHA [解引用](https://docs.github.com/en/rest/git/tags#get-a-tag)，核对对象、标签名和最终提交。用这个提交筛选正式运行，要求标签、工作流、仓库、运行详情、环境和本人权限全都一致。
   - **先数出现次数，再判定用途。** 两端用 [Python 的有序匹配和原文位置](https://docs.python.org/3.11/library/re.html#re.finditer)保留首屏每个完整 SHA 的起止位置。重复出现即停止核验，不能按值去重后走单候选路径。该约束也适用于发行记录和关联 PR。去格式后新增的相同 SHA 只能否决。正文只能限制查询范围，不能提供身份或授权。
   - **单项先核对整条记录。** 预览和投递重读首屏，检查提交两侧及版本前的用途。标明为历史的单项，即使与正式标签同值或附带候选字段，也不能作当前提交。无发行记录且无 PR 时，首屏去除排版后须完整符合版本与 SHA 的组合（可换序），或含这两个值和一个明确的候选字段，如 `候选提交` 或 `Candidate SHA`。字段用 [Python 完整匹配](https://docs.python.org/3.11/library/re.html#re.fullmatch)核对。附带链接只能修饰明确字段。其他叙述无法确定用途时返回 `unverified`，由运维回查结构化定位。已有结构化定位可以附带说明，仍须排除历史和关联项冲突。
   - **多项单独核对版本归属。** 增加提交不能把历史版本或关联项中的旧标签变成发行版。多个 SHA 只接受明确的历史清单，或至少两个标签不同、各自带有链接外完整 SHA 的关联项。仅有“对应”字样不足以证明用途。同名关联项、用途不明的混排或标签目标落在历史清单内，均停止核验。最终发行提交可未写入原卡，核验端从正式标签取回并记录 `run.tag_commit`。客户端重读同修订的原卡，复核相同约束。
   - **换行不能解除冲突。** [CommonMark 软换行](https://spec.commonmark.org/0.31.2/#soft-line-breaks)可以渲染为空格。核验端和客户端在首屏内按语句核对候选声明。历史清单后可以继续写普通操作说明。若其他语句又将关联项指定为本次候选，例如“其中后者为当前候选”，即使分行也停止核验。这里只识别受支持的历史格式、常见指代和候选措辞，无法推断任意自然语言的含义。遇到 `unverified` 由运维回查原系统。
   - **只取链接外的明文。** 按 [CommonMark 行内链接](https://spec.commonmark.org/0.31.2/#inline-link)区分可见正文与链接目标、标题。两端都跳过完整的单行链接，保留前后正文及后续普通行。HTML 属性、元素内部、注释、链接标签、URL 和标题不能提供版本或提交。遇到未解析的链接或可跨行的[引用定义](https://spec.commonmark.org/0.31.2/#link-reference-definitions)，保守跳过该行及同段余文。原文仍可否决冲突。支持范围限于上述格式，无法判定的关联项由运维核实。链接不会被访问，也不会替代仓库标签、实际运行和本人资格核查。
3. **回查原系统。** 隔离环境仅向本进程注入专用 GitHub 只读用户身份 `FEIPI_GITHUB_PREVIEW_TOKEN`。标签和 Actions 核查分别使用 Contents、Actions 读取能力。仅在已有 Pull requests 读取能力时才能走关联 PR 路径。缺少权限时停止对应核查，不借用主机登录态，不向命令行、CLI 子进程或文件提供身份。回查[标签引用](https://docs.github.com/en/rest/git/refs#get-a-reference)及[附注标签](https://docs.github.com/en/rest/git/tags#get-a-tag)，按完整 SHA 和事件搜索[等待运行](https://docs.github.com/en/rest/actions/workflow-runs#list-workflow-runs-for-a-repository)。列表必须完整且唯一匹配。复查仓库、运行尝试及[待部署请求](https://docs.github.com/en/rest/actions/workflow-runs#get-pending-deployments-for-a-workflow-run)的环境、具名审核人和当前可操作性。
   - **标签推送。** 保留 `push` 与准确标签匹配的路径。普通 CI 或手动封存不能代替标签发行。
   - **公开晋升。** [手动事件](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch)可以指向分支或标签。当前仅在 `release-public` 额外识别 `.github/workflows/release.yml`，要求 `workflow_dispatch`、一致的工作流 ID、`vX.Y.Z` 标签、运行名 `正式发行晋升 · vX.Y.Z` 和对应环境回执。主分支的私有构建及 `release-internal` 预检即使同提交也不进入预览。所有公开晋升都核对相同标签的推送，若两类事件都有匹配项则保持静默。工作流约定改变后需重新核验。
4. **核实历史依赖。** [上游实现](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/issue_blocker.go#L111-L133)将隐藏的未结关系计入 `blocked_count`，而 `blocked_by` 可含已关闭记录。两端都要求计数为整数零。核验端在回执的 `dependency_revisions` 中记录每个前置的修订。消费端保留来源和直接查询中较新的修订。逐条回读前置卡，核对归属、编号、修订、成功状态以及指向本卡的反向关系。仅接受 `closed=true` 且前置卡状态和类别均为 `done`。跨项目时两项目须同属当前工作区、可见、未归档，且绑定同一工作流。预览核验还要求两者都在私有视图项目范围内。取消、重复卡及归属或结果不明时保持静默。检查不自动验收业务交付或恢复运行。
5. **联调消费端。** 核对首屏版本和候选依据。原发行字段与关联 PR 路径沿用负责席最新顶层待决摘要。无 PR 的公开晋升用 `presentation=project_workflow`，按已核实的仓库和版本生成固定摘要。摘要只供展示。项目临时目录内以 `preview-only` 为假通道建立基线，接收前再次核对两端，重读一次验证去重。GitHub 待部署接口未提供固定失效时间，本地证据最多保留 120 秒，撤回或换版立即失效。退出时删除临时记录。每次调用独立，不写线上来源、订阅或持久回执。

## 运维自检与接入

**先核实身份。** 上述第一条命令只读当前资料，绑定存在时再查 GitHub 当前用户。成功返回 `identity_verified`，仍需第二条命令核实单卡权限。两条命令都只用任务身份。没有专用输入时不尝试本机登录。不要把令牌或个人资料粘贴到工单。`isolated_github_input` 只表示收到输入，无法证明运行环境已经隔离。

| 单卡结果 | 含义与处理 |
| --- | --- |
| `preview=true`，退出码 0 | 本轮假通道确认一个准确入口。审批仍在 GitHub 办理。 |
| `state=inactive`，退出码 2 | 仅此卡当前不满足条件，例如离开 Blocked、运行已结束、非本人或无可操作环境。撤下对应入口。 |
| `state=unverified`，退出码 2 | 核验不完整。按 `scope`、`checks.stage`、`reason` 和 `recovery` 由运维恢复后重查。不得据此宣称无人待审。 |

## 受管来源与订阅切换

**先核对现有入口。** Multica CLI 0.15.0 下，`verify-deployment.py` 的命令行只读单卡。`publish-deployment.py` 的 `refresh` 由隔离管理端单次调用，在锁内调用同版 `probe`，将该卡合入私有来源。同版 `task-notifications.py` 从来源读回，复查原卡并用自己的回执去重。这三者都不改 Multica 私有视图。视图的项目范围用于核权，卡片是否出现在筛选结果里需要另查。私有文件、预览及假通道均不能证明线上展示或送达。

从 Kit 根目录运行。第一条只比较已登记脚本和同目录两个程序的内容，第二条由隔离账户使用已有的非密绑定检查私有存储。两条均不启动订阅。未配置时只做第一条及离线联验。

```sh
tool=components/multica/notifications/publish-deployment.py
python3 -IB "$tool" --check-client "$REGISTERED_CLIENT"
python3 -IB "$tool" --check-store "$MANAGED_BINDING"
python3 -IB -m unittest discover -s components/multica/tests -p test_publish_deployment.py
```

**隔离是外部条件。** 接收端与发布端共用独立的非特权服务账户。由管理端核对程序、配置与回执均不向任务开放写入，任务不能使用服务账户。绑定中的 `decision_scope.task_root` 须指向管理端已确认的实际任务根。程序检查该目录属主与服务账户不同，在任务上下文内拒绝接入。路径必须由受信配置提供，不能从事件读取。目录属主、权限位和脚本比对无法证明 ACL、挂载、运行身份和配置来源均隔离。同用户、来源可被任务替换或隔离不明时保持停用。测试只模拟不同的任务目录属主，使用真实文件锁和文件权限。

| 受管输入 | 约束 |
| --- | --- |
| 非密绑定 | 复用现有 `enabled`、`workspace_id`、`decision_owner_id`、`github_user_id`、`telegram_chat_id` 和 `notification_policy`，不得带通道令牌。禁用、缺项或项目未开启 `decision` 时不查上游。 |
| `decision_scope` | `view_id` 是本人已有私有视图，`projects` 为该视图准确项目 ID 数组，`task_root` 为已核实的绝对路径。保持顺序和绑定稳定。 |
| `decision_source` | 全新独占目录内的 `deployments.json` 绝对路径。订阅者使用相同绑定和同目录固定的 `receipts.json` 作为 `--state`。配置另存于受保护目录。目录 0700，文件 0600，不接受链接、他人所有或不安全的上级路径。 |
| `read` 与 `get` | 管理端按 `probe` 的函数签名提供已核实的只读查询。前者只用官方 CLI 原身份，后者只用隔离的 GitHub 只读主体。无受信传输时停用。严禁把任务生成的 JSON、预览回显或用户提交的函数作为来源。 |

管理端在受控进程中加载经验证的代码。下例的 `config`、`issue_id` 和两个查询函数均由管理端提供。事件只选择原卡，不提供待决内容。没有默认实发入口，不安装监听服务。

```python
from importlib.util import module_from_spec, spec_from_file_location

spec = spec_from_file_location("publisher", "components/multica/notifications/publish-deployment.py")
publisher = module_from_spec(spec)
spec.loader.exec_module(publisher)
# 首次隔离装配时只运行一次 publisher.initialize(config)，已有目录禁止重建。
preview = publisher.refresh(config, issue_id, read, get)
view_result = publisher.view_status(config, issue_id, read)
# 只在已获准切换的隔离管理端执行，重新查两端，不接受 preview 作为写入数据。
result = publisher.refresh(config, issue_id, read, get, publish=True)
```

**独立核对视图。** `view_status` 使用官方 CLI 的 `view issues` 及游标，按工作区、项目、原卡和修订返回 `listed` 或 `absent`。读取失败、版本不同或分页不完整返回 `unverified`。筛选命中只说明本次查询可见，不证明界面已渲染、本人已读或通知已送达。

**核对发布结果。** 默认预览只使用临时记录，不改变来源和回执。`published` 仅表示已写入并读回来源。核验端按 [OpenAI Agents SDK 的可信端状态原则](https://openai.github.io/openai-agents-python/human_in_the_loop/#keep-approval-state-on-the-server)限定接收人和原请求，分别核实 [GitHub 当前主体](https://docs.github.com/en/rest/users/users#get-the-authenticated-user)和[本次待部署资格](https://docs.github.com/en/rest/actions/workflow-runs#get-pending-deployments-for-a-workflow-run)。SDK 不为本地文件或身份背书。只有原系统能受理审批。

| 单卡结果 | 私有来源及运维判断 |
| --- | --- |
| `pending` | `records` 中仅替换本卡，保留其他卡。客户端再核对当前版本、有效期与本人权限证据，发送前落盘 `unknown`，确认后写 `sent`。两者都禁止自动重发。 |
| `inactive` | 移除本卡动作，保留撤回指纹和该卡的修订、项目、核验时间。仅有同版且未过期的反证才算已核实空集。该结论只覆盖已查卡。 |
| `unverified` | 来源仅给本卡保留 `workspace_id`、`issue_id`、`state`、`checked_at`。运维按返回的阶段、原因及恢复方法排查。旧版本晚到、身份不符或查询失败均无点击入口。新建空目录和过期证据也不能证明无人待审。 |

**中断和并发。** 在单机本地文件系统中，发布和订阅共用稳定目录上的 [flock](https://docs.python.org/3.11/library/fcntl.html#fcntl.flock)。每次先用无动作标记替换本卡，再核对两端。最高修订、运行尝试、故障时间和已撤回指纹随快照在同目录用 [os.replace](https://docs.python.org/3.11/library/os.html#os.replace) 原子替换。异常时先核对原文件和回执，再重新查询。中断前若标记已落盘，旧入口保持隐藏。恢复后只有从未投递、仍有效且新证据晚于故障的请求能首次提醒。锁仅约束协作进程，不能解决跨机并写、整盘恢复旧快照或核验后外部撤回。不能确认投递结果时先由原通道对账。

**在下一次查询前保存进度。** 同一仓库和运行的 [GitHub 尝试号](https://docs.github.com/en/actions/reference/workflows-and-actions/variables)随重跑递增。[运行列表和详情](https://docs.github.com/en/rest/actions/workflow-runs)分开读取。核对列表中的唯一匹配项及仓库后，先持久化尝试号，再读取详情。详情中的新尝试也先保存，再核对两次证据是否一致。遇到旧尝试只能拒绝，较高尝试仍要通过原有全部核验。撤回时将旧请求指纹记录到本次确认撤回的修订。每次落盘前核对绑定、来源和回执，写后读回。最终替换前退出时，这些进度随无动作标记保留。按 [OpenAI Agents SDK 的崩溃恢复建议](https://openai.github.io/openai-agents-python/human_in_the_loop/#recovering-after-a-crash)沿用稳定请求指纹，进度记录不代替投递回执。

**连续确认撤回。** [GitHub 待部署查询](https://docs.github.com/en/rest/actions/workflow-runs#get-pending-deployments-for-a-workflow-run)返回当前等待的环境，历史由受管端保存。`history.withdrawn` 按请求指纹记录撤回修订，`history.inactive_revisions` 按卡记录最后一次确认无动作的修订。活动请求已移除时，后续确认仍更新后者。重放已撤回的指纹时，修订必须高于两项记录的最大值，并重新核实全部条件。新指纹仍可在同一修订通过核验。预览、查询失败、其他卡的变化都不能推进本卡的撤回修订。历史只用于拦截旧请求，不能代替有时效的空集证明。

**跨进程反例。** 运行发布测试中的 `Restart`。两卡各有未投递的第 2 次尝试。A 的第 4 次尝试出现在列表后，分别模拟详情查询失败、查询前退出和发布替换前退出。另对照直接在 r6 撤回、r5 再到 r6、连续至 r7，以及重复读取、查询故障和最终替换前退出。重启后检查磁盘上的原指纹和最终确认修订，先给出迟到的 A3 或已撤回的 A2，再给出当前的 A4 并重复读取。三轮假通道投递须为 1、1、0，依次只含 B2 和 A4。

**切换与回退。** 先核对现有订阅、客户端和未决回执，保留原版及脱敏指纹。旧版客户端若与核验、发布程序不匹配，禁止把新来源指给它。隔离装配后先用假通道建立消费基线，核对双卡、单卡撤回、故障恢复和重启去重。获准切换前停止旧消费，重读版本与配置，核清已送达、结果不明及旧队列，无法证明不重放时保持停用。由既有管理端成套选择同版程序、绑定和专用文件，再按卡重新核验。误报、漏报、重复或配置漂移时停写停发，保留新旧回执。仅在无并发变更且对账通过时恢复原程序与原订阅，禁止将新格式交给旧程序、回填旧快照或清空回执。此变更不自动迁移任何旧配置。

## 共同验收

实现席与独立席从各自取回的同版代码运行下列命令。仅使用合成应答和持久化假通道。独立席还须从授权的原系统只读核对来源、实际版面和试合并树。离线通过不代表已接入或已实投，不重开已处理的审批。

```sh
python3 -IB components/multica/tests/test_verify_deployment.py
python3 -IB -m unittest discover -s components/multica/tests -p test_publish_deployment.py
python3 -IB components/multica/tests/test_task_notifications.py
```

**夹具与变形。** `components/multica/tests/fixtures/release-card-r4.txt` 保留原始 32 行、3,364 个字符、换行、格式及标识相对位置。方框替换业务文本，链接、版本和完整 SHA 均为合成值。第 3 行第一个版本始于偏移 12。第 12 行共 448 字符，关联项始于偏移 19、166，SHA 始于 118、265，偏移 307 起仍有操作说明。偏移从零起算。首屏之外保留后续版本位置。不要裁短原件或对它自动折行。

| 回归组 | 预期 |
| --- | --- |
| 无 PR、无发行字段、两条历史关联、正式标签指向第三个提交 | 首次、重复、撤回、回放分别为 1、0、0、0，入口只指向当前尝试 |
| 完整夹具两处历史 SHA 在 A、B、C 中任选，A 为标签目标 | 九种组合中仅 B/C、C/B 预览一条且只投递一次。B/A、A/A 等其余七种均 `unverified`，新记录和旧回执分别在独立假通道验证零投递 |
| 重复的历史清单、单个历史项、历史与候选同值、重复项中夹有 Markdown | 均无入口。对照单个明确且与正式标签一致的候选应只提醒一次 |
| 历史、历史提交、历史记录、历史版本或链接关联项，与版本、SHA 作全部六种排列，分别用空格、LF、CRLF 分隔 | 90 例均在定位阶段停止，零 GitHub 查询。新记录、同修订旧单候选和旧历史快照各用独立假通道，全部零投递 |
| 版本本身属于历史或关联项，另附历史清单或两条链接记录 | 不升级为当前发行。对照明确的单候选和完整 r4 正常投递且去重 |
| 链接前后、提交前后、尾文及同段换行 | 标识完整时定位不变，隐藏标题、URL 和 HTML 属性不能提供证据 |
| 混合候选、无归属的“对应”、追加旧版本、指代声明逐字换行 | 预览和消费均为零。用途不明由运维回查上游结构化定位 |
| 仓库或工作流不符、身份缺失、异人、无具名资格、机器等待、过期 | 不提供动作。核验失败与明确不可操作分别返回 `unverified`、`inactive` |
| 新尝试、撤回、迟到的旧尝试 | 1、0、0 |
| 接入故障、旧快照、重新双端核实、重复读取 | 0、0、1、0。已发送请求恢复后仍不重发 |
