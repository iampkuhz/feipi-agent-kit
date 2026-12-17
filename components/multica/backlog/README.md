# 按项目扫描 Backlog

`./workbench multica backlog scan` 通过原生 Multica CLI 发现具备逐卡授权的 Backlog 卡。扫描零模型调用。默认只读，候选与停点保存到本机 SQLite，可用 `records` 离线查看。共享容量约定和合成复跑见[平台准入说明](platform/README.md)。

## 配置与试点

项目负责人把 [配置样例](project.example.json)复制到受控的本机目录，填入工作区、项目、实际绑定的 Workflow 与 Todo 分析席 UUID，以及负责复核和恢复的人员。以 `project workflow get <项目> --output json` 核对 Workflow UUID 与两端列。配置和 SQLite 保存在 checkout 外，同一项目的扫描进程共用同一路径和本机文件系统。

规则默认空。项目负责人审定可信来源和依据版本后，在 `rules` 写入规则名及对应的 `{"source":"可信来源标识","evidence":"依据版本"}`。在本项目有权登记授权的负责人逐卡设置以下元数据。历史积压也逐卡审核；试点另设 `issue_ids` 为隔离卡 UUID 清单。元数据值可被有权编辑卡片的人员修改，生产启用前需另行确认谁能授予授权及如何撤回。

| 字段 | 资格用途 |
| --- | --- |
| 配置指定的 `marker_key` | 布尔值 `true` 才进入发现范围 |
| `kit.backlog.approved` | 布尔值 `true` 代表本卡已明确审批 |
| `kit.backlog.rule` | 选择项目规则 |
| `kit.backlog.source`、`kit.backlog.evidence` | 字符串，与这条规则指定的值逐项匹配 |
| `kit.backlog.parked`、卡片起始日 | 可选。停放标记或未来起始日均跳过 |
| `kit.backlog.reopen` | 有权负责人重新开放时填新的唯一标识，并重新核对逐卡授权 |

缺审批、规则或来源不匹配、存在未结束依赖、有负责人或活动 Run、Workflow 不匹配均留下对应停点。扫描对照 `blocked_count` 与 `blocked_by` 中尚未关闭的依赖。明细缺失、无效或与计数矛盾时记录 `dependency_snapshot_inconsistent` 并跳过。时间以项目时区判断，默认 UTC。扫描按创建时间升序和服务端分页读取，对每项重读卡片资格。CLI v0.15.0 对相同创建时间以工单 ID 打破平局。并发编辑可能使 offset 分页漏过一项，下轮从首页重查。 [列表排序源码](https://github.com/multica-ai/multica/blob/v0.15.0/server/internal/handler/issue.go#L1913-L1943)

## 启停和记录

负责人将 `enabled` 改为 `true` 后，可手动执行一轮。只读候选、新派发尝试、到期业务重试和同键补送共享 `batch_limit` 名额，默认每轮 5 张。跳过的卡和已有回执的读回不占名额。`--at` 可传带时区的 ISO 8601 时间，供隔离验收复验跨日和退避边界。具名 `cli_profile` 以原生 `--profile` 用于扫描、回执和派发。省略时沿用 CLI 默认，自动派发必须具名。调度进程须运行在该 profile 的授权成员环境中。 [CLI profile](https://multica.ai/docs/cli#profiles-and-configuration)

```bash
./workbench multica backlog scan --config /path/to/project.json
./workbench multica backlog records --config /path/to/project.json
```

在本机调度器中每 15 分钟执行同一条 `scan` 命令，可按项目修改调度频率。以下为使用 cron 的配置样例。用运行人已核对的 Multica 登录与可执行文件，配置任务退出码及 stderr 的收集。

```cron
*/15 * * * * MULTICA_CLI_PATH=/path/to/multica /path/to/kit/workbench multica backlog scan --config /path/to/project.json
```

停用时把 `enabled` 改回 `false` 并停掉定时任务。后续扫描直接退出，已有 SQLite 记录可继续查看。`records` 按卡、有效版本和原因列出首次观察、负责人、恢复条件及证据。有效版本包含标题、正文、明示日期、父卡或阶段、依赖状态、授权、依据、规则和显式重开标识。普通评论、巡检回执及更新时间未参与计算。同一个观察由 SQLite 唯一键和事务去重。中断后重新运行会跳过已登记的同版本同原因记录。

## 派发与恢复门禁

Multica CLI 0.15.0 的状态命令没有 `expected_revision` 参数。原生条件更新在工单版本变化时拒绝过期请求，已在隔离卡上验证人工修改和撤权。版本条件的保护范围限于该工单行。隔离对照中，Wakeup 创建在途 Run 后版本仍相同，携带旧版本与 `suppress_run` 的请求仍将卡片移到 Todo。源码中的入队判断发生在工单更新后，对已排队任务的去重按目标分析席执行。 [状态命令源码](https://github.com/multica-ai/multica/blob/v0.15.0/server/cmd/multica/cmd_issue.go#L2354-L2391) · [条件更新与入队](https://github.com/multica-ai/multica/blob/v0.15.0/server/internal/handler/issue.go#L4575-L4635) · [派发判断](https://github.com/multica-ai/multica/blob/v0.15.0/server/internal/service/issue_trigger.go#L175-L201)

自动换列需要平台提供原子准入。新派发与同键补送都先读取目标分析席和执行机的限额与占用，逐卡核对版本、依赖和授权，检查整卡在途工作、有效唤醒和重叠写域。服务端在同一事务重验条件、占用共享名额、换列并写入原生 Run 回执。成功只经 `backlog → todo` 交分析席。

`dispatch_enabled` 默认关闭。当前 Kit Cloud 使用只读入口。启用前须以获准隔离卡实测平台能力，覆盖跨项目独立状态库争用、最后一次读取后的人工启动、有效 Wakeup、待启动或延迟 Run、重叠写域、依赖重开和撤权。容量不可核或已满时，`records` 保留拒绝原因。有明确准入拒绝的提交不消耗业务重试次数，下一轮按最新容量复核。

派发前 SQLite 原子登记工作区、项目、工单、有效版本、唯一操作标记、原始提交内容和目标 Runtime。`records --attempts` 可读回状态、原始 `runtime_id`、Run ID、尝试序号、下次时间及同键补送是否已领取（`replay_used`）。每轮先核对待定回执。找到原始 Run 后直接绑定。补送要求 `kit-backlog-admission-v1` 返回匹配 `issue_id` 和 `marker` 的 `unknown / receipt_missing` 且无 Run ID。工单状态、版本、时间线、Run、原始 Runtime 绑定和当前准入全部核对通过后，可用原标记、原提交内容和原 Runtime 补送一次。旧协议仅可凭匹配的成功回执查回实际 Run。扫描输出以 `new_replays` 单独计数，原业务尝试序号保持不变。

回执或资格仍有疑问时保留原键和 `pending`。Runtime 换绑记录为 `runtime_changed`，补送等待原绑定恢复并再次通过准入。历史领取缺少原始 Runtime 时记录 `original_runtime_unavailable`。补送额度用完或历史领取缺少原始提交内容或 Runtime 时，只读回原回执，由项目负责人核对停点。匹配本次提交的 `rejected` 需要可识别原因且无 Run ID，相关资格或有效版本变化后再评估。新键业务重试要求首次提交返回匹配本次的 `retryable_not_applied / transaction_rolled_back` 且无 Run ID。升级后，每卡最后一次因未核实回执安排重试或进入终态的操作，恢复为原键待核对。默认 `retry_delays_minutes` 为 `[15, 60]`，总业务尝试数为退避项数加一，最后一次仍失败记为 `exhausted`。

### 核对已知派发意图

`reconcile` 供操作人对已有标记的隔离探针或派发意图查回原 Run。它只读取 Multica，结果持久化到同一 SQLite。停用扫描后仍可显式调用。输入是原操作记录中的目标卡 UUID、以 `handoff_note` 原样提交的无敏感信息标记、任务有效版本 SHA-256、原预期工单版本和准备时间。使用原操作数据可在重启后复核同一标记。

```json
{
  "issue_id": "00000000-0000-0000-0000-000000000001",
  "marker": "backlog-op-example",
  "version": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "expected_revision": 1,
  "prepared_at": "2026-12-13T17:00:00Z"
}
```

```bash
./workbench multica backlog reconcile --config /path/to/project.json --intent /path/to/intent.json
./workbench multica backlog records --config /path/to/project.json --receipts
```

以工作区、项目和操作标记去重。同一标记绑定一份意图。使用时间线确认原生 Backlog → Todo 交接，并从完整 Run 回执核对工单、分析席、直接指派来源、首次尝试及完整标记。匹配唯一时保存原 Run ID。`run_confirmed` 代表平台曾派发，Run 本身的业务结果可通过其 ID 查询。

| 结果 | 后续动作 |
| --- | --- |
| `todo_without_confirmed_run` | 已见 Todo 或相关换列，等原始派发回执 |
| `ambiguous` | 有多个匹配 Run 或交接，按操作标记核查来源 |
| `issue_changed`、`scope_changed` | 复核人工变更、项目范围和卡片资格 |
| `outcome_unknown`、`read_unavailable` | 保留意图，待权威回执或读权限恢复后再次核对 |

`queued` 回执、缺少 Run、以及看到的 Backlog 状态都不足以确认请求未执行。来源仍存疑时等待权威回执。停放、缺审批、外部依赖或次数用尽时等待相关输入变化或有权负责人明确重新开放。

## 本地复验

```bash
python3 -m unittest discover -s components/multica/tests -p test_backlog.py
```

测试经公开命令覆盖禁用、准入、活动 Run、分页、并发扫描、重启和回执恢复。合成平台同时模拟读回与提交，覆盖依赖计数矛盾、同一版本内依赖重开、异卡异键回执及有界重放。实测项目身份须用获准隔离卡比较扫描前后的状态和实际 Run 列表。
