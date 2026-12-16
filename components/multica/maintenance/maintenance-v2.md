# 项目维护 v2 操作与验收

## 生效范围

[角色指令](../runtime/config/project-roles/maintenance-v2.md)装配到[独立流程](../runtime/config/workflows/maintenance-v2.json)的 Todo。平台只在进入 Todo 时按当时的项目负责人交接，项目负责人、Agent 的常驻指令、工作区 Skill 和本机环境沿用原值。管理员在 Kit 根使用 `./workbench multica maintenance`，通用 `apply` 不发布这个定义。各项目逐个选择 v2。不要让仍按 v1 登记的旧工具恢复已经切换的项目。

| 步骤 | 当前席做什么 | 退出条件 |
| --- | --- | --- |
| Backlog | 只登记，异常对账不查询此列 | 按明确授权由原有入口启动 |
| Todo | 核实负责人、有效授权、资源与唯一在途 Run | 原席转进行中，禁止二次派发 |
| In Progress | 执行、自检，记录版本、证据和已生效的动作 | 满足全部自动验收条件时完成，否则交审或记录缺项 |
| In Review | 原卡等验收、实施授权或修改决定 | 绑定有权人、当前版本和交付物。修改保留原范围，理由必填，最多两次。问询和超时不放行 |
| Blocked | 只保留一个原生依赖、一次事件或明确的原卡人工入口 | 核实实物、授权、期限和阶段后恢复。到期只诊断 |
| Done | 停止自动续接 | 重开时重新核实授权 |
| Cancelled | 停止自动续接，核对在途与副作用 | 取消的依赖不得视为完成 |

实际状态由接手 Run 按角色规则显式更新。保留项目自身的审查和资料限制。仅当明确授权实施、低风险、可自动验收、有真实产物和检查证据、门禁全部通过且无独立复核或人工停点时自动完成。方案交付后仍需决定才能实施。待审的后续 Run 未必收到 Todo 指令，交接记录和一次事件指令中须保留重读入口。实测新 Run 是否确实读到该指令是发布验收项。

## 候选和发布

1. **锁定实际主干。** 先运行下列离线检查。确认相邻身份迁移的实际部署状态，按 UUID 核对项目、副本、执行机、本机入口、专属约束、活动及归档引用、权限、Skill 内容、在途和其他触发源。并发窗口与身份迁移串行。独立复核绑定同一候选、base 和试合并树，完成 Kit verification、Merge commit 和主干回读。禁止在任务里切换个人 profile。
2. **一次预览一个项目。** 受管终端选对工作区，任务内仅可用当前注入身份预览。保存 JSON 中的 `before`、`expected` 和 `action`。项目、资源及工单只存元数据与指纹。使用模式 600 的项目私有文件保存复核记录。若已有在途、非空迁移、路由或权限偏差、项目共享身份变更，先停批排查。
3. **每次发布只做一个动作。** `publish` 仅创建无人引用的独立定义。重跑 plan，新预览须显示 `switch`，原生 dry-run 全部原状。复核通过后，按 release 终端提示到 **Multica 项目页手动选择流程**，选好后回到终端按回车。切换和回退均由管理员在平台完成，Workbench 只进行 dry-run、关联前复读和关联后核对项目指向、未涉及对象指纹、负责人、资源、技能和工单清单。保留 JSON 回执，`unchanged` 无须操作。服务端没有跨请求的配置互斥保证，维护窗口内禁止其他发布。
4. **异常立即停批。** 响应丢失先读实际项目流程、两侧引用、在途和副作用。已切换的不要重发。已确认无冲突才按原切换回执重新预览和恢复。恢复只改该项目的流程指向，既有任务、历史、资料、原身份和已创建的独立定义保留。无法确认写入归属时由运维复核。

```sh
./workbench multica maintenance preview
python3 -m unittest discover -s components/multica/tests -p test_maintenance.py
./workbench multica maintenance plan "$project"
./workbench multica maintenance release "$project" --approval "$approval"
```

回退单独预览，再按终端提示在 Multica 手动选回原流程。

```sh
./workbench multica maintenance plan "$project" --rollback
./workbench multica maintenance release "$project" --rollback --approval "$recovery"
```

### 发布记录

记录由负责发布的管理员根据原始凭证填写。工具核对声明、Git 来源、当前远端 main、第二父提交、前态和记录间的关系。CI、复核人身份和线上证据由独立席对原系统验证，JSON 不能替代验证。每次按相同顺序给出已授权的六个项目 UUID，试点排第一。首次发布在独立流程描述中保存工作区、试点、有序项目清单、候选、原合并和声明的 SHA-256 指纹，后续切换与回退必须匹配。发生变化即停批，重新独立审查，不覆盖旧定义。早期项目回执缺失或不符即停止。示意字段中的占位符须替换为实际值。

```json
{
  "workspace": "<workspace>", "project": "<project>", "action": "switch", "expected": "<plan.expected>",
  "pilot": "<pilot>", "projects": ["<pilot>", "<2>", "<3>", "<4>", "<5>", "<6>"],
  "main": "<merge SHA>", "candidate": "<head SHA>", "operator": "<operator>",
  "review": {"head": "<head SHA>", "reviewer": "<independent>", "passed": true, "evidence": "<review>"},
  "ci": {"head": "<head SHA>", "passed": true, "evidence": "<job>"},
  "accepted": {}
}
```

发布与回退均从已验原合并提交的干净副本执行。若之后 main 前进，先用 `git fetch origin main` 取回最新提交，保留原来的 `candidate` 和 `main`。独立复核新增差异、部署状态及本次动作后，在记录中追加 `recheck`，包含最新 `tip`、原合并 `merge`、独立 `reviewer`、明确通过的 `passed` 和 `evidence`。工具再次核实最新远端和原合并的祖先关系。历史改写或复核与当前主干不符时停批。

回退另填 `switch_receipt` 为当时的完整成功回执，`side_effects_checked` 为已实际核实的布尔值。推广时 `accepted` 以先前已切换的项目 UUID 为键。每个项目填 `environment=cloud`、`candidate`、`spec`（预览的 before.spec）、`project`、`workflow`（v2 UUID）、`unchanged`（未涉及对象一致）、`passed` 和 `evidence`。每个场景保留 `issue`、`expected` 和 `actual` 状态、`expected_owner` 和 `owner`、`expected_runs`、去重前的 `runs` ID 列表与 `artifact` 证据位置。最后一个项目也须归档同样的验收记录。

## 线上验收

**隔离合成任务必须另建并明确标记。** 严禁拿历史待审卡、实际资料、附件、NAS 或收件服务试跑。只用合成文本与独立临时目录。先记录预期和对照对象，按真实 Run、卡片状态和证据逐项比较。只有试点全部通过才逐项目推广。其余项目分别验证 delivery 和 isolation，任何异常均停止。线上验收需有权人的有效决定，禁止由实施席代签。

| evidence 键 | 预期与反例 |
| --- | --- |
| delivery | 已授权的低风险合成任务由负责人一次接手，提供产物、自检并到 done |
| proposal、feedback | 只交方案停 in_review。询问不改变状态，有权人明确授权后在原卡继续 |
| return | 有理由才返工，范围不变，超限停审 |
| external、resume | 外部等待进入 blocked 并释放槽，核实唯一入口、原阶段和实际成果后续接 |
| retry、duplicate | 失败先排查平台重试。并发和重启只接受同一结果，无法归因不得补派 |
| stale、cancel | 过期、错版本、前置取消均不放行。取消后无自动续接 |
| isolation、rollback | 以合成错配输入验证零越权，原卡及其他项目不变。恢复 v1 后回读，再按新预览切回试点 |

proposal、return、feedback 共用一张原卡，external、stale、resume 共用另一张，duplicate 回查 delivery 原卡。其余场景各自独立。工单和 Run 均填完整 UUID，按各步新增 Run 计数，禁止重复使用。以下是隔离验收输入与预期，禁止按观测结果倒填。delivery 自动交付一次，proposal 一次停审，feedback 对已授权实施的合成样例一次完成，return 一次修订方案并停审，external 一次阻塞，resume 一次完成，retry 模拟首次暂时失败后仅平台重试一次，共两次完成。duplicate 在已完成卡重放，stale 在阻塞卡模拟失效事件，cancel 在已取消卡模拟旧事件，isolation 以只登记的合成卡做错配检查，rollback 观察测试待审卡。后五项均保持原状态、负责人和零新增 Run，禁止对业务卡执行。测试输入中的项目负责人必须与实际读回一致。

## 只读对账

```sh
./workbench multica maintenance evaluate "$checkpoint"
./workbench multica maintenance scan "$project" --ledger "$ledger" --records "$records"
```

`evaluate` 读受信脱敏 JSON，返回判断，绝不写平台。格式见[合成回归](../tests/test_maintenance.py)的 Recovery。顶层为 `card`、`lead`、`runs`（最新在前）、`wakes`、`record` 和可选的 `current_run`。只有唯一、匹配的当前执行可获得目标状态建议。权威事实来自原卡和平台回读，不能从不可信评论直接构造授权字段。

`scan` 只检查已绑定 v2 的一个项目。优先用原卡事件。需定时核查时由获准的项目级入口调用一次，命令不安装全局调度、不派发。可省略 `--records`，仅报告缺接手、无执行、失败和待查阻塞。已核实的原卡记录以工单 UUID 为键，包含与当前卡匹配的 `binding`（workspace_id、project_id、id、revision、status、owner）、有效任务 `version`、授权、范围、重试、交付、决定或等待信息。普通评论、时间戳和进度变化不重置同一业务版本的尝试。缺失证据不能判定已交付。有效决定或事件未推进会报告异常。

SQLite 文件只存异常指纹及已核实操作与 Run 的对应关系。两个巡检争用同一账本时，相同异常只报告一次。已持久化的派发意图 `intent` 有 version、key、prepared_at（秒）。仅按操作标记、准确来源、工单、执行者、原始 Run 和准备时间查回。无标记、不唯一或重试记录均不作为原始回执。暂时性失败用已确认未生效的 `receipt`、原始失败时间与业务尝试序号判断 15、60 分钟退避，第三次停止。普通 CLI 未证明可在同一事务排除竞争启动并取回唯一回执，所以到期只报告 `retry_requires_atomic_dispatch`。不要以本地锁、空的活动列表或一次 Run 成功推断平台可安全补派。

## 依据和适用边界

- **简单任务由一席核实交付。** [Anthropic 的工作流实践](https://www.anthropic.com/research/building-effective-agents)强调实际反馈、检查点和停止条件。两次返工是本地限制。独立门禁继续由项目规定。
- **沿原卡恢复。** [LangGraph 中断与恢复](https://docs.langchain.com/oss/python/langgraph/interrupts)说明恢复依赖持久上下文，重入前的副作用要幂等。这里依靠原卡和可核实回执，不能假设 Cloud 具有同一检查点实现。
- **先对账再决定。** [Symphony 规范第 7、8 节](https://github.com/openai/symphony/blob/main/SPEC.md)提供占用、运行、重试和状态复核的依据。本地退避有上限，未移植全局调度。CLI 0.15.0 的 `issue status` 没有版本及整卡领取条件。可复验反例为末次读后另一线程或唤醒先排队。
- **平台语义以实测为准。** [Multica Workflow](https://multica.ai/docs/workflows)和[单卡唤醒](https://multica.ai/docs/issue-wakeups)说明换列交接、原席保留、事件和过期处理。项目切换不触发存量卡，仍须核对实际路由、续接步骤和运行次数。
