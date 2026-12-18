# General 原卡独立复核

仅用于 General。负责人保留指派和最终验收职责，复核席只读验证、原线程回传。委派不转让项目权限。按本包根 `references/general.md` 核对来源和当前阶段，按 `references/mentions.md` 检查唯一接收人。受派者沿自身角色规则接手，不操作工程交付列。

## 负责人选路

1. 先复读原卡、修订、原件和更正。无独立门禁且可自验时同轮验收，不派发。明确要求等人时保留原入口，撤回只解除对应事项，保留资料、跨仓等限制。检查未完成先核原检查。Backlog、终态、其他 Workflow 均不走本入口。
2. 从适用的项目规则或本次明确委托核实独立性、允许披露的内容和验证范围。查当前角色、权限和项目限制。脚本支持已授权、绑定操作包和 `feitato-mode-verifier` 的独立 Agent。核对具体人选和本次实际实现人不得重叠。没有合格席位、原角色仅限其他项目、没有调用权限或只能交人工时，说明缺项并保留原入口。不能默认交给 Parent、扩大权限或换人试发。
3. 在 In Progress 核实交付位置和当前候选，完成自检，确认可独立取回。进入 In Review 后立即核对换列和唯一运行。交出写域，不再改候选。查明无既有委派、重试、唤醒或其他接手后，使用下列入口发本轮唯一结果评论。换列后已有其他活动或输入合并时先逐项复查，禁止为重发而来回换列。

## 交接命令

从实际任务工作目录调用本包根的 `scripts/general_review.py`，下文用 `tool` 表示其绝对路径。每一席独立从原系统组装私有 JSON `record`，填入原卡和项目 UUID（`issue`、`project`）、本次读回的整数 `revision`、验证席 UUID `reviewer`、`scope`（proposal 或 implement）、`version`、`artifact`。后两项仅用可公开的稳定标识。代码用完整 head 作 artifact，version 同时绑定目标仓库、PR、base 和试合并树。再次对照实际远端，其他产物按可复验的版本和内容指纹核对。私有原件、来源清单和业务内容不入评论。

- **委派须有依据。** 负责人按本包根 `references/decisions.md` 回查，record 保留 decider、origins，operator 填原负责人 UUID，填 `independent: true`。在适用条款或用户来源的 decisions 中单列 `action: independent`，沿用 scope、version，写明对应 reviewer、artifact，补对应 origin。此项记录已核实的项目门禁和人选。实施授权另核。sources 覆盖当前原卡成员输入，含无决定的原件。建卡人仅对原始 Description（修订 0）负责，编辑后的正文须另核成员原件。项目规则按条文原文填 sha256，按所属文件填 document_sha256，分别核实。整体工作流指纹或摘要不能单独授权。原件不可核、来源在其他渠道或线程超出可核范围时保留原阶段，按原系统查证。
- **正文只交必要信息。** message 是任务目录中的 UTF-8 文件。写可取回位置、验证边界、证据、未完成项或可复现反例。不要手写提及或加入未经授权的资料。脚本自动确定原生接收人和触发评论的 parent。核对预览，取输出的 preview 值作同一动作的 --send 参数。

```sh
python3 "$tool" request "$record" --sources "$sources" --message "$message"
python3 "$tool" request "$record" --sources "$sources" --message "$message" --send "$preview"
```

- **接收和交回。** 复核席先用 receive 核实原委派。前席仍在退出时只能只读，核对其终态后再接手。仅验证所委候选，按结果选择 pass、revise 或 unverified。接回的负责人同样执行 receive，并独立核实当前产物和每项门禁。

```sh
python3 "$tool" receive "$record"
# 以下两条仅由受派复核席执行
python3 "$tool" "$verdict" "$record" --message "$message"
python3 "$tool" "$verdict" "$record" --message "$message" --send "$preview"
```

- **提交后核回执并退出。** 核对评论、唯一目标、原卡指派和接手 Run。排队仅证明已受理。发送方不再追加评论、唤醒或指派。工具写入只用任务目录的正文文件和同阶段幂等键。CLI 不提供原子条件派发，最后一次读取之后仍可能发生变化。结果未知、合并、延后、拒绝、前席异常、版本或权限变化时查原评论、实际 Run 与副作用，禁止补发。依本包根 `references/engineering-waits.md` 的「交接异常与失败」核实唯一恢复入口。
- **结论只对本次候选有效。** 原席查原委派和直接回帖、两次来源 Run、实际投递和当前修订。pass 后按项目门禁继续，revise 回 In Progress 修订并按新候选重验，unverified 先核缺项。授权变更、额外评论、编辑、重试或候选变化均须重核。检查当前与来源 Run 的归属和投递。即使 attempt 为 1，也排除合并唤醒、重试、重跑和其他混合触发。单次委派不允许用旧回传验收另一版，需人工的决定仍查原始来源。无原生证据不放行。

## 退修与写入冲突

- 送验前和原席接回时，用验证 Run 的触发评论、原生委派来源及原席接回的直接回帖定位同卡历史。先按历史 Run 和评论 ID 找齐委派与直接回帖，再逐对核实负责人、验证席、候选及原文。不得用当前指派筛选历史。负责人和验证席同时更换或两帖同时改名也要定位原委派。缺页、重复回传、原帖编辑或角色变化时保留 In Review，按报错的原帖或 Run 查证，禁止补发、补计或清零。
- 仅同范围的已核实 revise 计入退修。receive 返回的 independent_evidence 以委派 ID 对应回帖 ID。跨 Run、换候选均保留历史。新候选重新自检，移除检查点的旧 review 后再送验。
- 原席按已有门禁核实独立退修次数，排除本地自查换列和成员决定。超过自动退修上限时停在 In Review，从报错的原帖复查历次依据、范围、实际修订及未解决项。原席核清后按原授权处理，不依据次数新增人审或自动重派。
- 换列后须核对唯一预期修订和成员原件。发现并发修改或回执不确定，报告实际状态、输入变化与已发生的副作用。原席查明后按当前要求继续，禁止重发或自动回滚。
