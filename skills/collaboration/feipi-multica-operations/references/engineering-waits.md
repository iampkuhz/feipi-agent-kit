# 工程等待与接手

仅在新增依赖、暂停、收到恢复事件或交接异常时使用。先按本 Skill 根 `references/operations.md` 的「核对身份与归属」核实项目、工作区和授权。保留当前运行身份。状态、审批与任务事实从原系统读回。

## 定位本轮

已知卡号从本 Skill 根执行，指定真实项目 UUID。后台不用个人 profile。只查询这一张卡。结果含未解除的原生关系、负责人、在途 Run、启用的显式唤醒及无在途时最近一次 Run。未列出显式唤醒不能排除系统接力。未知、缺权限或关系计数不符时先补查，不推断可以开工。

```bash
python3 scripts/project.py handoff "$issue" --project-id "$project_id"
```

排查项目内仍有前置的卡用下列原生过滤。按 `has_more` 与实际返回条数翻页。查无前置的 Blocked 卡另用 `--status blocked`，不能与 `--blocked` 混用。盘点未结卡显式传当前工作区未结束的状态键列表，含自定义状态。不传状态仍可能返回 Done。历史调查按卡号取证。

```bash
multica issue list --project "$project_id" --blocked --limit 100 --offset 0 --fields id,identifier,status,assignee_type,assignee_id,blocked_count,blocked_by --output json
```

交出执行权前按本 Skill 根 `references/decisions.md` 的「来源」保留决定出处和已完成阶段。区分等待实际产物和等待人工决定。

## 单一恢复入口

1. **确认真正缺少的交付。** 先查可用产物、同范围在途卡和既有阶段关系。正文提及、涉及同一文件或共同父卡不构成依赖。若双方需要彼此的中间结果，把可独立验收的前置成果拆成明确阶段或复用已有子卡。不要让两张卡互等整单完成。
2. **真实前置走平台关系。** 非 Backlog 优先保留当前工作阶段。核对等待卡和前置卡身份、范围和当前状态，保证等待卡有能接手的 Agent 或 Squad。缺人时按获准的角色及「指派与手工派发」静默指派，读回再核前置是否仍在。成员只收通知。已有关系复用。需要新增时单独执行下列命令，平台在写入事务内检查手工及阶段关系。禁止父子互阻。拒绝成环时保留原状态，改拆分方案，不删原边或绕道登记相同的互等唤醒。结果不明先读回，不盲重试。
3. **写后再查本卡。** 核对目标 UUID、关系来源、未结数量与接手席。前置提前结束或指派时已经解除，先核现有接手和验收，不假设静默指派补发。等待期间不为同一前置再建唤醒。最后一个前置结束、取消或移除均可能唤醒原席。复核真实交付、原有约定、其他外部等待及写域。Blocked 不会自行换列。恢复原阶段时若当前席已经接手且绑定允许，按「推进与退回」静默恢复，换席才正常换列一次。收到 `409 workflow_step_moved` 停止旧 Run 写入，查当前接手，不重试旧步骤。
4. **Backlog 区分意图。** 仅登记、暂缓的卡保持零启动。已获准接续且等单个上游的卡，不依赖系统解阻。由有权登记者在目标阶段读回后检查已有规则，按下例为协调席登记一次，写后复查规则和上游。指令固定目标、版本、恢复条件和证据入口。超时只诊断。多项条件等待最后一个可观察事件，生产者交付时核对下游并补登记剩余条件。唤醒后全部成立且没有在途接手才移至 Todo 一次。授权未覆盖则保留原停点。
5. **无卡间前置的外部等待。** 写明恢复阶段、接手人、缺项、证据来源和下一次核对条件。关联 PR 沿工程交付既有唤醒路径，其余按「单卡唤醒与续接」登记可用事件或单卡一次到期核查。Agent 在 Run 中登记的唤醒可能继承原步骤，跨步骤不复用旧绑定。不自动续订无变化的等待。

```bash
# 只执行命中路径的命令。普通依赖
multica issue update "$issue" --blocked-by "$upstream" --no-start --output json
# 已获准等待上游成功的 Backlog。期限由本次交接提供
multica issue wakeup create "$issue" --agent-id "$coordinator" --mode once \
  --until-issue "$upstream" --until-issue-state done --expires-in "$window" \
  --on-timeout wake --instruction-file ./resume.md
```

## 交还执行资源

父卡有接手人且不在 Backlog，核实平台子卡完成规则已开启。按 `issue children` 核阶段和必需子卡。未分阶段等最后一张子卡结束，已在 Todo 的后续阶段由平台放行。父卡只在需组织下一阶段或收齐子卡时合验。没有适用的恢复入口时，先补齐接手安排。

先保存可跨目录取回的候选、证据、剩余验收、当前阶段和恢复条件，按「回复与发布材料」静默交接并读回。清理本轮临时进程和锁，交出分支与目录写权。需要启动已获准子卡时，最后一步才将已登记子卡移入 Todo。父席立即返回结束 Run，不在父 Run 里等子卡。仅改 Blocked 或加 `--no-start` 不会结束 Run。

接收席按交接 Run ID 核 `issue runs "$parent" --output json` 的终态及写域释放证据，核子卡是否确已接手。仍在排队或等待目录不算完成接力。父运行尚未结束，禁止并发占用相同写域，按单卡一次核查恢复。子卡结束后原席核候选及逐项验收再合验。取消、未交付或失效证据不能放行。

## 交接异常与失败

正常换列后回读实际状态、接手人和 Run，不叠加指派或提及。没有接手时核对当前 Workflow、席位、执行机和目录。原生重试或后继仍在就复用。需要跟进已知 Run 的失败且没有同源规则时，由获准的交接方按下例订阅一次。核实目标席和步骤绑定，不能依靠运行自己订阅自己的失败。已失败的 Run 注册时也可能立即触发。

```bash
multica issue wakeup create "$issue" --event task.failed --task-id "$run_id" \
  --agent-id "$coordinator" --mode once --expires-in "$window" --instruction-file ./diagnose.md
```

诊断指令锁定失败 Run、候选与原阶段。协调席复读最后结果和现有重试。重试耗尽时按根因修复执行环境、补齐可取回材料或由分析席修订冲突验收。新证据齐备、范围未变且没有后继时，沿正确步骤按原授权续接一次。同一候选、同一原因无新证据不得循环投递。失败不自动转人工审批。

## 外部等待的原卡记录

仅在 General 和工程流程中使用。平台有依赖关系、已有有效回复入口或已有唤醒时复用，普通 CI 不进 Blocked。确认本席对原状态有写权限。先用静默交接写清缺项、证据来源与核实条件，回复路径使用此评论 UUID。不要将凭据值写在卡上。定时路径把来源换为受信资源标识，并提供有时区的核查时间。操作包根执行以下命令，按场景选一条。

~~~sh
python3 scripts/wait.py block "$issue" --source "$thread" --reason "$missing"
python3 scripts/wait.py block "$issue" --source "$resource" --reason "$missing" --at "$time"
~~~

从原卡等待评论的 Reply 收答复，普通成员评论已触发当前 Agent。定时检查仅绑定一次。重读原文、交接和实际证据，核实仍适用于同一版本、来源和授权，才允许传入已核实标记。来源或触发信息不符时先查实际效果，严禁重复注册或强推换列。核查时间到达本身不能证明完成。

~~~sh
python3 scripts/wait.py resume "$issue" --evidence "$thread" --reply "$answer" --verified
python3 scripts/wait.py resume "$issue" --evidence "$resource" --verified
~~~

### 恢复中断时查回原卡

在操作包根用本轮任务 CLI 核对同一张卡。仅查看当前等待所需字段，不公开记录中的来源或缺项。

~~~sh
"$MULTICA_CLI_PATH" issue get "$issue" --output json
"$MULTICA_CLI_PATH" issue metadata list "$issue" --output json
"$MULTICA_CLI_PATH" issue timeline "$issue" --action created,status_changed,assignee_changed --tail 3 --output json
"$MULTICA_CLI_PATH" issue runs "$issue" --active --output json
~~~

- **先重新验证来源和交付。** 从 `kit_external_wait.<登记 ID>` 按登记前修订号取最新登记，按 `kit_wait.<digest 前 20 位>.` 查同一等待的凭证。原线程只能使用同一条有效成员答复，定时入口核对一次性唤醒和实际触发的 Run。不得将超时、旧答复、取消前置或其他入口当作已交付。仍有原生前置时按「单一恢复入口」办理。
- **只有消费意图时可续做。** `consumed` 记录首次核实凭证的 Run，`proof` 绑定该版证据。仍在 Blocked 且没有 `dispatch` 时，原席在唯一在途 Run 重核同版授权和实物，按上一节原参数重跑对应的 `resume` 命令。未写入消费意图时仍须满足首次恢复条件。
- **已有换列请求时只查结果。** `ticket` 关联消费意图和请求 `dispatch`，`sealed` 记录唯一通过修订核对的请求 ID。出现请求后禁止再次发送。原卡状态、原席换列轨迹及凭证一致时，同一命令返回 `read_only=true` 和换列事件 `transition`。使用首次恢复或查回结果继续原阶段验收，不重复执行已交付动作。常规交付仍经过 In Review。
- **无法确认时保留记录。** 已有请求但仍在 Blocked、事件过期、易主、并发冲突或旧版缺少轨迹锚点时停止自动恢复。核对原 Run 和时间线，禁止补发换列、清空记录或再建唤醒。仅在原卡能确认缺项和实际落地后，按「单一恢复入口」继续处理。

登记、消费、请求和发送凭证分别用新键保存，迟到的竞争者不能改写原请求。登记后未确认进入 Blocked 时，核对原记录，禁止在相同阶段重复登记。确认先前恢复并重新核实新缺项后，可在新的阶段轨迹上登记新等待。只认可唯一通过核对的发送凭证。元数据容量不足时停写，保留证据，不自动删除旧键。

同一任务目录内用系统文件锁互斥。其他评论、系统唤醒或自动化触发的 Run 不得冒充中断续做。CLI 0.15.0 的元数据和换列写入不支持指定预期修订，也无法原子读取运行、规则和原卡。消费、请求、发送凭证、换列和返回前均核实证据、唯一运行、原卡和定时有效期。原定时 Run 必须保留唤醒标识。各项末次读回之后仍可能发生外部写入或到期，已落地的标记保留查证，禁止并行人工换列。查回只证明已观察到该次换列，后续动作须重新核对当时的原卡、授权、指派、依赖和唯一运行。遇到 `workflow_step_moved` 或换列回读不符时停止，复查原卡，不自动重发或回滚。
