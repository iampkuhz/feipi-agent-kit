# 本人待决提醒

`task-notifications.py` 仅提醒本人现在能操作的请求。验收摘要仍可用 `--preview-issue` 在本地查看。In Review、机器检查、超时、标签和评论模板均不能触发自动提醒。只有已启用 `decision` 的项目且原卡仍在 Blocked、没有未解除依赖时，才核验请求。保留项目偏好和私有视图。客户端不写卡、不审批、不派发。

## 接入前提

**没有可信来源时，自动提醒为零，包括真实请求。** 在取得当前版本的独立复核和来源实测前，保留原客户端及原订阅。下方单次核验程序只做本地预览，未部署外部采集器。不得从评论声明、模型输出或仓库文件生成可信记录。

通知服务的私有配置将已核实的 Telegram 私聊与 Multica 成员 `decision_owner_id` 绑定。GitHub 审批另需同一人的数字 `github_user_id`。设置 `decision_source` 指向核验端原子替换的私有 JSON 文件，绝对路径、普通文件、当前用户所有、权限 0600。配置、来源文件及其父目录必须与任务写域隔离。同一系统用户下单靠文件权限不能鉴别写入者，无法隔离时不要启用。

核验端从原系统核对本人权限、有效请求、候选、证据、选项和影响，仅输出当前待办。撤回、已处理、过期、换候选或无法确认时立即移除。接入端以工单 UUID 为键，每卡一条记录。完整合成示例见 `../tests/test_task_notifications.py` 中的 `register` 和 GitHub 审批用例。

| 字段 | 取值与核对 |
| --- | --- |
| `workspace_id`、`project_id`、`issue_id`、`revision`、`description_revision`、`last_activity_at` | 核实请求时的原卡和版本。客户端再读原卡，版本或活动时间有变化就等重新核查。 |
| `request_id`、`candidate`、`current_candidate` | 同一动作的稳定请求 ID、请求所指候选、从原系统独立查得的当前候选。两者须相同。卡片正文前 2000 字须出现完整候选标识。 |
| `decider_id`、`chat_id`、`state`、`can_act` | 具名成员和已核实私聊须与配置一致，状态为 `pending`，本人此刻可操作为布尔值 `true`。 |
| `checked_at`、`expires_at` | 带时区的核验时间和请求截止时间。核验结果最多使用 120 秒，且在截止时立即失效。时间只能使记录失效。 |
| `comment_id`、`comment_revision`、`author_id` | 已核实的协调席顶层待决摘要和作者。仅从原卡取回同版、无回复且未解决的 `### 待你决策` 摘要。新回复需先核实是否已处理。 |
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

## 单次核验 GitHub 待部署请求

在已核实的 Kit checkout 中运行。参数只选择已有私有视图和原卡。程序不接收授权文件，也不创建绑定。无须安装服务。

```sh
python3 -IB components/multica/notifications/verify-deployment.py --view "$VIEW_ID" --issue "$ISSUE_ID"
```

1. **核对范围与主体。** 使用本次任务的官方 CLI 回读当前成员、私有视图归属、项目和原卡。按 Multica 0.15.0 的[身份绑定逻辑](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/github_user_identity.go#L374-L387)和[资料返回字段](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/auth.go#L131)，只从服务端生成的 `github_noreply_email` 提取数字 ID，连同 `github_login` 交叉核对 [GitHub 当前主体](https://docs.github.com/en/rest/users/users#get-the-authenticated-user)。不采信同名登录、可编辑 Git 邮箱或工单中的账号声明。字段缺失时仍能核对仓库和运行，但无本人预览。
2. **定位已有发行。** 使用项目绑定的仓库和原卡已有的 `git.release.authorization` 记录，核对 `release-tag-authorization.v1` 的工单 ID、仓库、标签、目标 SHA 和环境。无该记录时，手动晋升可使用原生关联的唯一已合入 PR。要求平台快照有效，回查 [GitHub PR](https://docs.github.com/en/rest/pulls/pulls#get-a-pull-request) 确认合入目标仓库的 main，且首屏只有一个完整候选 SHA 和一个正式版本标签，二者都与原系统一致。两条路径都核对首屏完整 SHA 的唯一性和版本标签冲突，包括 Markdown 强调的候选。首屏前 2000 字内的标识须完整连续，边缘后续字符只用于排除截断误认。旧标签推送可以省略工作流 ID，显式提供时必须是正整数。手动晋升必须提供该 ID。去除常见行内格式的结果只能排除冲突，不会把拼接的提交或标签当作证据。此检查不等同于完整渲染 Markdown。没有可靠关联就报告缺项。存在冲突时不切换来源。不读取置顶 JSON，不要求补写批准。标签、评论、外部等待和元数据中的 `approved` 均不能证明审核资格。
3. **回查原系统。** 隔离环境仅向本进程注入专用 GitHub 只读用户身份 `FEIPI_GITHUB_PREVIEW_TOKEN`。标签和 Actions 核查分别使用 Contents、Actions 读取能力。仅在已有 Pull requests 读取能力时才能走关联 PR 路径。缺少权限时停止对应核查，不借用主机登录态，不向命令行、CLI 子进程或文件提供身份。回查[标签引用](https://docs.github.com/en/rest/git/refs#get-a-reference)及[附注标签](https://docs.github.com/en/rest/git/tags#get-a-tag)，按完整 SHA 和事件搜索[等待运行](https://docs.github.com/en/rest/actions/workflow-runs#list-workflow-runs-for-a-repository)。列表必须完整且唯一匹配。复查仓库、运行尝试及[待部署请求](https://docs.github.com/en/rest/actions/workflow-runs#get-pending-deployments-for-a-workflow-run)的环境、具名审核人和当前可操作性。
   - **标签推送。** 保留 `push` 与准确标签匹配的路径。普通 CI 或手动封存不能代替标签发行。
   - **公开晋升。** [手动事件](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch)可以指向分支或标签。当前仅在 `release-public` 额外识别 `.github/workflows/release.yml`，要求 `workflow_dispatch`、一致的工作流 ID、`vX.Y.Z` 标签、运行名 `正式发行晋升 · vX.Y.Z` 和对应环境回执。主分支的私有构建及 `release-internal` 预检即使同提交也不进入预览。两条定位路径都核对相同标签的推送，若两类事件都有匹配项则保持静默。工作流约定改变后需重新核验。
4. **核实历史依赖。** [上游实现](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/issue_blocker.go#L111-L133)将隐藏的未结关系计入 `blocked_count`，而 `blocked_by` 可含已关闭记录。两端都要求计数为整数零。核验端在回执的 `dependency_revisions` 中记录每个前置的修订。消费端保留来源和直接查询中较新的修订。逐条回读前置卡，核对归属、编号、修订、成功状态以及指向本卡的反向关系。仅接受 `closed=true` 且前置卡状态和类别均为 `done`。跨项目时两项目须同属当前工作区、可见、未归档，且绑定同一工作流。预览核验还要求两者都在私有视图项目范围内。取消、重复卡及归属或结果不明时保持静默。检查不自动验收业务交付或恢复运行。
5. **联调消费端。** 通过客户端原有要求核对卡片首屏 SHA 和当前负责席的最新顶层待决摘要。摘要只供展示。项目临时目录内以 `preview-only` 为假通道建立基线，接收前再次核对两端，重读一次验证去重。GitHub 待部署接口未提供固定失效时间，本地证据最多保留 120 秒，撤回或换版立即失效。退出时删除临时记录。每次调用独立，不写线上来源、订阅或持久回执。

成功仅输出动作入口、候选和次数，退出码为 0。未核实时次数为 0，退出码为 2。`checks` 仅报告已查到的条件，缺项表示未查到。`isolated_github_input` 只代表进程收到专用输入，不能证明环境已隔离。无绑定时由受管身份维护方核实已有 OAuth 关联，缺少隔离环境时只做本地诊断及以下合成复验。不要在卡片中粘贴身份资料或令牌。

**离线复验。** 运行 `python3 -IB components/multica/tests/test_verify_deployment.py` 和 `python3 -IB components/multica/tests/test_task_notifications.py`。合成接口覆盖本人、他人、过期、换候选、机器等待、撤回、已完成前置与隐藏未结关系。程序不安装服务、不发消息、不提交审批。
