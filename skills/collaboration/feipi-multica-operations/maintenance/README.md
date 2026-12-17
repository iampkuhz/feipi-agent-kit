# 维护入口

- General 本地源码交付走 `references/local-delivery.md` 和 `scripts/local_delivery.py`。从包根运行 `python3 -B -m unittest discover -s tests -p test_local_delivery.py`。覆盖连续新增、改名、混合目录保护与项目历史补交。合成 CLI 验证写入时机，独立 Git 仓库验证目录和提交。实机接入另验项目绑定、原卡与目标文件。

- 原始决定与当前结果沿 `references/decisions.md` 使用 `scripts/decision.py`。General 和工单交接消费同一套授权与摘要判定，旧工作流不自动切换。按 [Agents SDK 交接](https://openai.github.io/openai-agents-python/handoffs/) 分开模型交接和运行方回查，依 [逐项审批](https://openai.github.io/openai-agents-python/human_in_the_loop/) 绑定动作与当版证据。仅借用校验时点和作用域，SDK 不负责 Multica 身份或语义。合成回放运行 `python3 -m unittest discover -s tests -p test_handoff.py`。

- `SKILL.md` 按项目和工单操作选路，`references/operations.md` 维护七类动作的输入、原生命令及读回规则。`references/platform-reference.md` 按需指向官方文档、同版源码、版本记录及故障排查。
- `references/mentions.md` 集中维护原生引用、提及和副作用。建卡、编辑、评论、进展和交接共用 `scripts/mentions.py`，CLI 身份沿用 `scripts/project.py`。
- `scripts/project.py` 负责项目定位、只读查询及仓库协作入口。显式项目依赖 CLI 登录态，目录自动发现使用私有 Cloud 绑定。
- 工程等待按 `references/engineering-waits.md` 执行。单卡接手诊断用 `scripts/project.py handoff`，依赖防环、阶段解阻及失败唤醒沿用原生平台。
- 工程 Workflow 按 `references/engineering-delivery.md` 显式选用 `scripts/delivery.py` 的工程复合动作。项目管理与仓库接入沿各自参考，常用工单入口只引入已选操作。
- `tests/run.sh` 运行项目和组件确定性回归。Cloud 端到端验收使用已授权的测试项目，验证实际评论、Run 和附件。

## 外部等待兼容性

v14 的单键记录不含轨迹锚点。按 [Agents SDK 待办版本](https://openai.github.io/openai-agents-python/human_in_the_loop/#versioning-pending-tasks) 区分存量格式，按 [LangGraph 中断与重放](https://docs.langchain.com/oss/python/langgraph/interrupts#side-effects-called-before-interrupt-must-be-idempotent) 在恢复前查证副作用。只借用版本和重放原则，两个框架都不能验证 Multica 原卡授权。

以 CLI [0.15.0 元数据写入](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/issue.sql#L708-L721)、[评论写入](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/comment.sql#L501-L531) 和 [定时事件](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/service/issue_wakeup.go#L1402-L1426) 为适配边界。共享键可重写且没有独立写入历史，不能从旧修订号推算所有更新合法。只自动处理可逐项解释的轨迹。删帖、截断或早期记录缺字段可能需要同卡核查。服务端行为变化时复核上述契约。

[服务端单卡更新](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/issue.go#L4288-L4299) 可核预期修订，但 [CLI 0.15.0 换列](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/cmd/multica/cmd_issue.go#L2490-L2528) 不传此字段。恢复限于单写者，目录锁只协调同轮进程。单测 `test_reentry_at_send_boundary` 分别注入发送前、请求中的外部换列。前者禁止发起换列，后者只能检出冲突、保留回执并拒绝重发。

从包根运行 `python3 -m unittest discover -s tests -p 'test_wait*.py'`。合成夹具 `tests/wait_v14.json` 由 Kit `f6ccab428c789b11b09a02091946d9c1c5993d57` 的 `scripts/wait.py block` 配合模拟 CLI 生成，覆盖原帖、一次性定时及登记前 r7、r82 两种修订历史。保持原摘要以检出格式漂移。回放覆盖长历史、非原生触发、同轮竞争、发送中断和重写修订。实际发布和存量接手须另核目标版本及原卡，离线结果不替代上线回读。

### 0.15.0 修订对账

- [普通字段更新](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/issue.sql#L280-L300) 一次只推进一个工单修订，描述变化另推一个描述修订。[活动监听器](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/cmd/server/activity_listeners.go#L66-L283) 同次先记换列后记描述，可能产生多行。没有事务号时，脚本仅接收能排除同人先换列再记描述的轨迹。[协作编辑](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/cmd/server/activity_listeners.go#L476-L508)会按编辑者分记或合并记录，不能按行推算。
- [属性写入](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/issue_property.sql#L46-L74) 只在值实际变化时推进修订。[批量属性操作](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/issue_batch.go#L374-L438) 也逐键写入、按实际变化记录。[活动摘要](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/internal/handler/activity.go#L503-L578) 可能截断值或只展示选项名称，需要与可无损核对的原值一致。[PR 自动结卡开关](https://github.com/multica-ai/multica/blob/2e230d5e40549caa4ccafa71fb444274dfaccfbd/server/pkg/db/queries/pr_automation.sql#L11-L21) 写独立表，计零次。
- 合成 r7 为创建、独立描述、四次换列和原帖。登记和阻塞后 r9，无关评论后 r10，新成员答复后 r11。合成 r82 在原可核实的 63 次上增加 17 次独立描述与两个有当前值可查的属性写入。这里只证明该结构可恢复，不能代替对存量卡的取证。
