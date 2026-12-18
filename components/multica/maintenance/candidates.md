# 运维候选并行预检

在运维项目独立检出的 Kit 根运行。适用于同一仓库已经授权核对的一到两个候选。每个候选由当前 Run 的一个本地任务检查。**私有运维员由 Cloud 同时执行最多 3 个 Run。单个 Run 内仍只并行检查 2 个候选。** 每个 Run 使用原卡的独立 checkout、索引和临时目录。共享维护员仍为 1，Runtime 总量由平台独立管理。候选入口不派发、不发布、不合入。

```sh
tool=components/multica/maintenance/candidates.py
python3 -I "$tool"
python3 -I "$tool" --window
python3 -I "$tool" "$request"
python3 -I "$tool" --merge-check "$reviewed"
```

- **无参数只预览。** [项目角色声明](../runtime/config/project-roles/roles.json) 的 `max_concurrent_tasks` 只接受整数 3，缺项或其他值拒绝。`candidate_checks` 允许 1 或 2，缺项回到 1。角色指令仍为 v2。身份、项目路由和窗口共用声明，不写回 Cloud。核对旧登记时只把当前快照中的上限代入旧值 1，重算全部受保护字段的指纹。旧指纹仍不匹配、资源或负责人变化、登记未决均停止。保留历史登记，审批与发布的前态摘要仍按真实现场值计算。
- **窗口只报告当前快照。** `--window` 使用注入 CLI 查询原席身份和最近 200 个 Run。分别列出运行和排队数。`complete=false` 表示本页不足以判定全量状态。排队、已派发、等目录、运行、待处理和重试均占用窗口，包括本轮。未见在途但满页或有未知状态时返回 `unknown`。只查到已结束的完整清单才可据此观察空闲。任何结果都不自动启动、改派或写配置。按[平台 Run 状态](https://multica.ai/docs/tasks)核对实际开始时间、结束时间和评论。排队已受理，完成一次 Run 后还要核对回传和正式交付证据。
- **候选只验证本次 Git 快照。** 先按原卡、PR、Run 回执及权限核对来源，在受管检出取回提交。清单是当前用户私有的 JSON 文件，放在本轮独立临时目录。示例中的值须替换，分支写原仓库相对 `refs/heads/` 的名字。来源标签方便追溯，工具不据此认定授权、验证席身份或实际 Run 状态。

```json
{
  "base": "<main 完整 SHA>",
  "candidates": [
    {"issue":"sample-a", "run":"run-a", "branch":"candidate/a", "head":"<完整 SHA>"},
    {"issue":"sample-b", "run":"run-b", "branch":"candidate/b", "head":"<完整 SHA>"}
  ]
}
```

**按各自版本验收。** 入口在检查前后两次对照远端 main 和所有候选分支。主干或候选变动、缺对象、重复卡号、重复 Run、重复 head、同分支、合并冲突或空差异均不通过。每个裸库只借用已取回的对象，写入各自的临时对象库，不检出或运行候选代码。结束后清理该库，回执保留目录短名、UTC 时间、base、head 和试合并树。临时树用同一对提交重算。

**在同一主干上比较。** 用 [git diff --no-renames](https://git-scm.com/docs/git-diff#Documentation/git-diff.txt---no-renames) 逐一计算 `base → tree` 的差异。若主干已将旧文件改名，旧分支的修改会按试合并后的新路径计数。候选本身改名时保留删除和新增两端。`overlap_paths` 非零先等共享改动稳定。即使为零，发布前仍要按 Skill ID 核对主干的最终打包清单和内容摘要。同版号可能包含不同文件，不可用单支整包覆盖共享内容。

## 写入与恢复边界

- **只有原执行机可以提交受管发布。** 先核对原卡、Run、私有角色、Runtime 和本机 daemon，写 CLI 前再查当前任务和设备。以系统用户主目录下 `.local/share/multica/projects/multica-ops/data` 的原工作区 SQLite 账本为准。若 `FEIPI_DATA_DIR` 指向其他目录，或原账本缺失、没有 jobs 表、链接、非私有，停止写入。隔离测试使用合成旧库，实际迁机须先停旧机写入、核实未决操作并按授权迁移历史。不要创建空库或复制账本并行运行。
- **目录锁覆盖远端调用。** 在同一台设备、同一系统用户的本地文件系统上，`operate.py deliver` 和管理端的 `release`、`routes apply/rollback`、`monitor apply` 以同一目录做非阻塞互斥。两端都须查到唯一运维角色和原账本。管理端保留原管理锁。只读计划不占发布写域。锁无法约束其他版本、绕过受管入口的命令、设备重绑或外部管理操作。发现这些写入、无法排除竞争或历史不连续时停批，交由原席查回。
- **目录锁释放后仍须查账。** 管理端发送前用 `BEGIN IMMEDIATE` 在同一事务中提交 `jobs` 未决记录与 `admin_intents` 查回依据。原授权文件和参数必须保留。中断后用原入口和同一请求重新核对主干与平台实物，不能用新预览替代原请求。仅主干前进的 `recheck` 证据可以刷新。管理端创建与任务端沿用相同的版本和范围标识。匹配原预览的任务端可查回该创建。未决期间其他写入一律停止，超时、退出或暂不可见都不能解锁。
- **按实际生效的步骤恢复。** 路由逐步保存目标指纹。重入只核对最后登记的一步，远端指令已一致时可补齐本机登记。若只完成部分路由，核实这一步后停止，剩余差异须重新预览并复核。调度每次只发一个动作，查回时核对范围、包、调度数和其他订阅。给已有调度添加触发器或扩围时，还须匹配原调度 ID。账本只保存这项调度的必要计数与摘要，恢复回执的 `before` 不含指令和命令参数。
- **同一发布账本只容纳一项未决写入。** `python3 -IB components/multica/maintenance/operate.py deliver` 保留原身份、版本、权限、独立审查、CI 和重读检查。在原有 SQLite 写事务内检查其他未决意图并登记本次意图。平台调用期间或进程退出后，另一候选均不得写入。同一请求重试只核实原结果。响应不明时保留账本，核对平台实物并用原请求查回。无法确认结果时停止，禁止清空记录、轮换账本或另发请求。
- **仅撤销本次可证明未发出的请求。** 原生写入口最后核对参数、主干或授权时拒绝，且尚未调用写 CLI，才在[同一事务](https://www.sqlite.org/lang_transaction.html)中把对应未决意图转存到 `unsent`。记录操作、预览及请求指纹、动作、异常类型和 UTC 时间。原授权和复核材料的相同请求不可重放。其他候选或经重新核实的新请求仍须通过完整预检。审计失败、进程退出、历史未决、写 CLI 超时或查不到实物，均不能据此解除互斥。
- **同分支只做快进。** 先核实原卡唯一写入者和目标分支已知旧值，取回后比对。独立候选使用不同分支。禁止强推、借用索引或用自动重试覆盖冲突。新建分支时可用 [Git 指定预期空值](https://git-scm.com/docs/git-push) 拒绝抢占已有分支。丢响应时查 `ls-remote`、PR 和提交祖先关系，已交付不重发，实际值未知或已移动先保留现场。

### 合入前与恢复

按[仓库交付流程](../../../docs/workbench.md#合入与收尾)逐个合入。用原线程独立复验的完整对象填写私有文件 `reviewed`，仅含 `pr`（整数）、`base`、`head` 和 `tree`（三个完整 SHA）。不要从待验 PR 自动生成复核结论。`--merge-check` 经 GitHub CLI 只读核实同库 PR、试合并树的两个父提交、必需检查、主干严格规则、豁免清单及远端引用。该入口不能证明复核人身份或授予写权限。

[GitHub 合并接口](https://docs.github.com/en/rest/pulls/pulls#merge-a-pull-request) 只约束 head。这里还要求候选包含已审 base，且远端实际执行[严格状态检查](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)。只使用仓规的即时 Merge commit 和 `--match-head-commit`。并行候选中一个先合入后，另一个必须更新并重新审查。禁止绕过规则，规则缺失、存在豁免、管理变更或可能强制改写引用时停止。请求失败或回执不明只查原 PR，校验合入提交的两个父提交、树和远端 main 祖先关系。未核实不得重发、另开 PR 或认定交付。

## 依据与复验

[OpenAI Symphony §8.2–8.3](https://github.com/openai/symphony/blob/main/SPEC.md#83-concurrency-control) 分别限制总量和阶段，并排除已接手任务。这里分开 Runtime、Agent 和单次调用的候选数。具体并发值按项目授权，沿用原生排队和补位，不引入轮询。[OpenAI 的隔离验证实践](https://openai.com/index/harness-engineering/) 为每个改动隔离应用和观测环境。这里只需使用 [Git merge-tree](https://git-scm.com/docs/git-merge-tree) 和差异检查，裸库隔离范围限于 Git，不提供任意代码执行沙箱。

[LangGraph 的中断恢复说明](https://docs.langchain.com/oss/python/langgraph/interrupts#side-effects-called-before-interrupt-must-be-idempotent) 指出写入后中断可能在恢复时重复副作用。本工具只掌握本机调用边界，已经尝试发送就沿用原请求查回，不假定平台支持幂等重试。

**已确认的回退步骤不能重发。** 按[检查点恢复原则](https://docs.langchain.com/oss/python/langgraph/checkpointers#why-use-checkpointers)，[路由回退](general.md#运维日常和资讯)只续做未完成的负责人变更。清除前在原账本比对切入预览、成功回执和写前登记。若已切回默认流程，另查同一项目已确认的回退步骤、原回执指纹和新复核证据。清除操作按该步骤去重。可用外部切回默认流程、原有负责人、受保护字段漂移、复核证据不变和清除后同一负责人被重新设置验证拒绝路径。历史登记缺少绑定时保留原状。

**回退只认当前切入。** [OpenAI Agents SDK 长期审批](https://openai.github.io/openai-agents-python/human_in_the_loop/#long-running-approvals)建议将决定绑定到具体待处理请求并协调消费。这里在同机原账本的 [SQLite 事务](https://www.sqlite.org/lang_transaction.html)内登记回退复核和未决操作，首次确认结果时同步记录剩余步骤或关闭本轮。可在两次切入之间改变负责人，分别在预览前后换回第一轮回执，验证两者均在写前拒绝。即使两轮负责人相同，也要核对切入编号。该机制只协调受管入口，不能将远端变更与本地记账合成一个事务。

复验基线 `1aae768d`，CLI 与 daemon 0.15.0，Python 3.11.18，Git 2.56.1，GitHub CLI 2.107.0。Cloud 服务端版本未据 CLI 推定。在仓库根运行 `bash skills/collaboration/feipi-multica-operations/tests/run.sh`。重点核对两个合成卡在试合并处会合、两份独立检出争写同一远端分支、严格门禁缺失、分账本与异设备拒绝、旧登记仅上限变化、主干改名和写前拒绝。用零未决的合成库分别让管理端、任务端先发，模拟收到请求后超时、进程退出和延迟可见。实物可见前保持一条未决，查回后再调用仍只发送一次。合成 Run 标识不计为 Cloud 并发证据。

**回退先停用新入口。** 发现错误放行、写入漂移或账本未决即停批，保留当前回执。核实无在途、无残留请求、无其他变更冲突后才按仓规回退本次代码。代码回退后旧版对实际 3 会报差异，不得将旧值写回 Cloud。复验原角色、权限、技能、工作流和两个校验入口。真实发布仍须另核权、核对全部引用及触发源、空闲窗口与同版独立复核。
