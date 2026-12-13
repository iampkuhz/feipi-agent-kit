# 按项目扫描 Backlog

`./workbench multica backlog scan` 通过原生 Multica CLI 发现具备逐卡授权的 Backlog 卡。扫描零模型调用，工单与 Run 保持原状。候选与停点保存到本机 SQLite，可用 `records` 离线查看。当前换列能力停在 `conditional_transition_unverified`。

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

缺审批、规则或来源不匹配、存在未结束依赖、有负责人或活动 Run、Workflow 不匹配均留下对应停点。时间以项目时区判断，默认 UTC。扫描按创建时间升序和服务端分页读取，对每项重读卡片资格。CLI v0.15.0 对相同创建时间以工单 ID 打破平局。并发编辑可能使 offset 分页漏过一项，下轮从首页重查。 [列表排序源码](https://github.com/multica-ai/multica/blob/v0.15.0/server/internal/handler/issue.go#L1913-L1943)

## 启停和记录

负责人将 `enabled` 改为 `true` 后，可手动执行一轮。默认每轮最多登记 5 张符合准入条件的新候选，已有记录及其他停点不消耗名额。`batch_limit` 可调。`--at` 可传带时区的 ISO 8601 时间，供隔离验收复验跨日边界。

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

接通自动换列仍需平台提供一次受支持的原子操作。它要在提交时核对 Backlog、有效版本、授权、依赖和活动 Run，按操作键去重，并返回可在请求中断后查回的结果与分析 Run。拿到入口后，须用逐卡授权的隔离卡实测并发、撤权与回执不明，成功只经 `backlog → todo` 交分析席。保持每次操作仅使用这一个 Workflow 启动入口。

启用前用逐卡授权的隔离样本验证最后一次读取后的人工启动、Wakeup、待启动或延迟 Run、依赖重新打开和撤权。每组对照须读回卡片保持 Backlog、业务 Run 新增为 0。成功路径再复验 Todo 唯一接力和进程中断后原 Run 可归因。`scan` 目前只登记候选及停点，业务尝试为 0。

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

`queued` 回执、缺少 Run、以及看到的 Backlog 状态都不足以确认请求未执行。业务重试待写入门禁通过后接通，届时只有确认未执行、复查合规且故障可恢复才重试。从失败确认起分别退避 15、60 分钟，默认最多尝试 3 次。停放、缺审批、外部依赖或次数用尽时等待相关输入变化或有权负责人明确重新开放。

## 本地复验

```bash
python3 -m unittest discover -s components/multica/tests -p test_backlog.py
```

测试经公开命令覆盖禁用、准入、活动 Run、分页上限与跨轮发现、版本变更、并发扫描、重启和读回变化。回执测试覆盖读失败后用同一意图继续、已换列但缺 Run、归因冲突和并发核对。测试替身只接受 Multica 读取命令。需要实测项目身份时，另用隔离卡比较扫描前后的状态和实际 Run 列表。
