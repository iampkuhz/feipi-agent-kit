# 本人待决提醒

`task-notifications.py` 仅提醒本人现在能操作的请求。验收摘要仍可用 `--preview-issue` 在本地查看。In Review、机器检查、超时、标签和评论模板均不能触发自动提醒。只有已启用 `decision` 的项目且原卡仍在 Blocked、没有未解除依赖时，才核验请求。保留项目偏好和私有视图。客户端不写卡、不审批、不派发。

## 接入前提

**没有可信来源时，自动提醒为零，包括真实请求。** 在取得当前版本的独立复核和来源实测前，保留原客户端及原订阅。这里仅提供消费端，未部署外部采集器。不得从评论声明、模型输出或仓库文件生成可信记录。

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

按 [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/human_in_the_loop/#keep-approval-state-on-the-server) 将可信身份与展示文本分开，按 [LangGraph](https://docs.langchain.com/oss/python/langgraph/interrupts#when-approval-lives-outside-the-graph) 在重试前重新核对当前请求。外部状态在核验与送达之间仍可能变化，实际审批始终由原系统控制。

同一状态文件由进程锁保护。按工作区、项目、工单、请求、动作、候选和决定人留存摘要指纹。投递前先记 `unknown`，成功记录消息 ID。明确拒收才退避重核。断线或进程中断保留 `unknown`，先按原渠道核对，无法确认时不补发。旧批次隔离在 `legacy_pending`，已知历史评论沿用去重。不得清空状态强制重试，跨机独立状态文件不保证去重。

**单条拒收只暂停该指纹。** 客户端将消息格式或大小拒收（400、413、422）记入 `retries`，继续核验同批其他请求。整批处理后仍报告拒收，已成功项保留独立回执。下一轮仅重试已过退避时间且重新核对仍有效的请求。

**通道拒收暂停整批。** 401、403 和限流等沿用全局 `retry_at`。依照 [Telegram Bot API](https://core.telegram.org/bots/api#responseparameters) 的 `retry_after` 等待，至少 60 秒。按[同一聊天的发送频率建议](https://core.telegram.org/bots/faq#my-bot-is-hitting-limits-how-do-i-avoid-this)，同批尝试之间保留间隔。请求超时和服务端错误保持结果未知，不能凭退避时间推断未送达。

上线前用隔离状态和模拟投递运行 `python3 -m unittest discover -s components/multica/tests -p test_task_notifications.py`。对比切换前后的有效请求、误报、重复、来源延迟与权限。出现差异就停止切换，保留新旧回执。恢复旧版本前先核对未发送批次和已送达请求，防止旧队列重放。
