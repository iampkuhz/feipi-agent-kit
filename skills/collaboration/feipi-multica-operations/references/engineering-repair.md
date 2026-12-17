# 工程退修与重规划

工程卡验证未通过时使用。继续执行原项目的独立验收、隐私及发布门禁。先按本包根 `references/operations.md` 的「核对身份与归属」和「查询工单与执行」核原卡、线程、在途和候选。按 `references/mentions.md` 核对副作用。涉及外部等待、并发或交接异常时，先读同目录 `engineering-waits.md` 并运行 `scripts/project.py handoff`。真实依赖优先，缺实物时不能伪造失败样例。

## 只办本席的一次交接

1. **验证席记录反例。** 在 In Review 亲自复现，核实输入、待满足的验收条件、预期与实际。原例通过但相邻路径仍失败时保留两项结果，附原交接 ID。给出最小可复取输入和证据，仓库回归用版本和路径，敏感材料只给已获准的索引。填 `reject`，静默发布并按 back_status_key 退实现一次。
2. **实现席重放并判断。** 读原帖、旧版交接和历次复验，先在被退候选重跑原例与本次反例。比较触发条件和违反的同一条验收要求。不同要求、同症状不同原因或一次可修的缺陷正常返修。保留回归，交新候选时填 `resubmit`，逐项给修前与修后结果、分流理由和下一席复验点，按 next_status_key 交独立验证。不得因次数升级。
3. **确需重划修复范围才请求。** 原例已过但相邻路径违反同一条件（`adjacent`），或同一项交接责任反复失效（`handoff`），查明共同缺口和需要重定的边界。只有两次反例及复跑证据支持、仍在既定授权内，才填 `request`。例如解除关联已同步，改名却只更新一端，需查所有双向更新入口。仅名称格式有误按不同缺陷处理。验收目标或授权本身要变时沿原路退分析。
4. **协调席只做受托重规划。** 由实现席一次定向提及接手。按 Intake 只读核实原卡、两份反例和本次授权。用 `plan` 写修复范围、不可改动项、逐例复验要求与返回路径，直接答复请求并只提及原实现席一次。两次提及均保持 in_progress 和原负责人。禁止写通过回执、改指派、借 Delivery 启动、代修、代验或结卡。
5. **实现席按答复接回。** 查原请求与触发回复，先核查发出席 Run 已结束、写域已交还和候选未变化，再执行方案，按第 2 步送回复验。验证席独立重跑所有保留样例和同条件相邻路径。只有逐项通过才走原交付门禁。

`request`、`plan` 和按方案 `resubmit` 时都要复核新旧两份反例。协调席沿原请求核对，实现席从方案追到原请求。分页结果可能滞后。核对依据和发布回执时，用 `"$MULTICA_CLI_PATH" issue comment list "$issue_id" --thread "$comment_id" --full --output json` 读取当前修订，不加 `--tail`。发出前发现任一依据被修订或撤回，停在 In Progress 查明变化，不发帖、不派发。

若退修中途等待实物，在原席按 `references/engineering-waits.md` 静默恢复后，同一 Run 可用 `resubmit` 送验。脚本核对最近一次退修后的阻塞、恢复与该 Run 的消费和发送凭证。成员直接答复触发恢复时，`--parent` 使用该答复 UUID。脚本重读等待帖与答复，并按登记时的触发评论找回协调席方案。旧格式、连续多次等待或中断续做时先按原卡记录查回，禁止把无法确认的换列当成新退修。

## 发布与接力

按当前交接模板备齐内容。已获准的工程步骤用本包 `scripts/repair.py` 一次执行「回复与发布材料」和「推进与退回」，或「指派与手工派发」的只唤醒路径。命令写原卡并触发下一席，禁止额外发评论、换列或另建唤醒。完整 UUID 来自原卡。工作目录下准备 UTF-8 JSON，每个字段为非空字符串。版本填可取回的候选，远端给完整 head，证据附 PR、实际 base、试合并树和验收方法。原文可分别在 evidence、replay、reason、scope 或 retest 中补足。需附件、旧卡缺结构化记录或多线程合并触发时，保留相同反例字段，按操作包的原生逐线程交接规则办理，先核是否已有接手。

| 动作 | JSON 字段 |
| --- | --- |
| reject | `candidate condition input expected actual evidence`。condition 沿用原卡同一验收条目的稳定标识。 |
| request | `candidate failure previous mode replay reason`。failure 和 previous 分别是本次及可对照的旧 reject 评论 UUID，mode 只选上述一种。 |
| plan | `candidate scope retest`。candidate 为被退版本。 |
| resubmit | `candidate failure replay evidence`。candidate 为新版本，failure 指本次 reject。 |

~~~sh
python3 "$SKILL_DIR/scripts/repair.py" "$action" "$issue_id" ./record.json
~~~

评论触发时追加 `--parent "$trigger_comment_id"`。只在本席独占且已交还写域后运行，发出后立即结束本轮。脚本用原阶段轨迹与动作生成幂等键，核实唯一在途、席位、原文及同版来源，按工作流接收人解析提及。回执中的 state 仅证明观察到的接手状态，排队不代表已执行。接收席按实际 Run 和原始材料独立核对语义。任何超时、并发、换版、评论修订或接手不符均停止写入，按 `references/engineering-waits.md`「交接异常与失败」查原线程、Run 和规则。未排除已发送时禁止补派。
