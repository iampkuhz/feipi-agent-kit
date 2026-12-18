# 跨项目交付缺项

只处理有原始授权的交付。原项目保留验收、资料与最终决定。下列路径从本 Skill 根解析，任务内的 Multica 命令沿用注入的 CLI。脚本不会授予跨项目权限。禁止到上游目录代修、代验或借用个人凭据。

## 逐项核查

1. **先区分四种缺项。** 按 `references/decisions.md`「来源」回查原卡、后续更正、项目规则与原帖。缺实现用 `implementation`，已有实现缺实测用 `evidence`，真实外部条件用 `external`，明确要求人决定才用 `human`。Agent 写下的等待理由只用于定位。每项保留原据、负责项目和接手人、所需版本、产物、解除条件。授权受限就拆出可独立验收的合成用例。
2. **先找生产者。** 按 `references/operations.md`「查询工单与执行」查目标项目完整清单、相关评论、同范围别名和关闭记录。只读核对负责人、Workflow、权限、目录、原生依赖、唤醒及实际 Run。现成实物先验。已有返修卡只复用，排队、等待目录或回执未明均不得补派。相互需要中间结果时拆出可单独交付的前置，禁止两卡互等整单。
3. **分别推进。** 明确可交办的一项立即按下节办理。项目不唯一、缺权限或入口不支持时，保留其余项进度。把原卡、已查候选、最小合成输入、版本、验收条件、所缺权限和唯一返回位置交给已获授权的项目路由或需求管理员。不转发原件或资料权限，不默认等 Parent。只在已核实允许委托且无人接手时按 `references/operations.md`「指派与手工派发」交接一次。

私有 JSON `record` 含原卡和项目 UUID（`issue`、`project`）与 `gaps` 数组。每项填唯一稳定 `key`、`kind`、依据定位 `basis`、责任项目 `project`、负责人 `owner`、`version`、`artifact`、`condition`，有生产卡填其 `issue`。各项按 `references/decisions.md`「回查与核验」填 `decider`、`origins` 及适用的 `decision`，scope 固定为责任项目 UUID 加斜杠和 key。独立回查的 `sources` 覆盖每一项的授权、限制、项目门禁与当前全部成员输入。成员原始描述用原卡 UUID 和修订 0，评论用各自 UUID 和修订。原文未核实、原卡描述修订作者不明或受限来源不能可靠关联时，脚本停写。未核实的判断不得填为授权。

~~~sh
python3 scripts/upstream.py plan "$record" --sources "$sources"
~~~

`reuse` 只复用在途。遇 `check_dependencies`、`check_route`、`closed`、`missing_receipt` 或 `unverified` 查该卡缺少的关系、实物或权限。遇 `check_authority` 先核原据。`external` 保留真实外部条件，`original_reply` 保留原决定入口。`check_reply` 还须核对原帖直接答复。只有 `locate_producer` 且查重确无同范围卡才可新交办。

## 单项交办

仅限有权在目标 General 项目建卡并触发 Todo 的原席。目标项目负责人必须可用。按 `templates/task.md`、`references/mentions.md` 准备无提及的脱敏交接正文，写明授权定位、合成复现、版本、解除条件、结果返回位置和资料边界。原件不能外发时只写允许共享的索引与摘要。填本项 `title`，在已核原据的同 scope、version 下记录 `dispatch` 动作和对应 origin。该动作另含 `owner`、`artifact` 与最终正文 UTF-8 的 `sha256`。不得由实施许可推断有跨项目派发权。

~~~sh
python3 scripts/producer.py "$record" "$key" --body "$body" --sources "$sources"
python3 scripts/producer.py "$record" "$key" --body "$body" --sources "$sources" --send "$preview"
~~~

先核完整清单再核预览。标题匹配只能辅助查重。确认本席独占交办，作用域、权限、内容及目录无漂移才用同轮 preview。写前在原卡留请求指纹，再单独建一张 Todo，由目标项目路由。出现 `reconcile` 或失败时按请求与目标项目清单查回。核对原卡与生产卡、实际接手、修订和 Run，禁止重发、改 key 绕过或另加提及。未启动则查明原因。接收席在新 Run 独立核对本项目绑定、租约、入口与资料授权，同一 Agent 也必须切换到正确项目。交出当前写域和执行槽，禁止占槽等同席接手。

## 谁负责接回

- **普通前置沿原生解阻。** 保留原阶段，按 `references/engineering-waits.md`「单一恢复入口」登记真实单向关系。已有依赖、阶段或有效事件时复用。不要再加定时、提及或成员等待。最后一项完工、取消或移除都要逐项重查。只解除已复验项，原项目重新执行原验收。真实外部缺项另存，不能与依赖同时持有换列权。
- **已有外部等待保留原证。** 原帖仍有真实人工决定时只认原决定人针对同版具体问题的直接答复。纯人工或定时按 `references/engineering-waits.md`「外部等待的原卡记录」核对。发现机器缺项误记为等人时先独立交办，不加依赖争抢原等待，也不直接用普通成员回复解除混合等待。生产者把交付证据留在生产卡，沿已有授权接手或原有重审入口核对。不得借发布工作流绕过原等待。
- **核实每份交付。** 生产席在本项目交付根评论中逐项写入下节的结构化凭证。转述、嵌套回复、旧版片段、取消或 Done 都不能证明条件成立。真实外部条件须由责任方出具可验证交付。没有可核凭证时，沿原件追查实物，保留原等待，禁止代写、改帖或重派。

## 每项交付与复验

生产席核对交办项的范围、版本、产物和条件。每项通过后，在交付根帖单列一行 `Kit delivery v1 ` 加紧凑 JSON。同一范围只写一次。用脱敏的生产证据索引填 `evidence`。示例如下，实际值用原卡交接中的精确字段。

~~~text
Kit delivery v1 {"artifact":"read-123","condition":"只读入口一致","evidence":"read-result","scope":"tools/tool","status":"passed","version":"v2"}
~~~

原项目从原位置复核实物，重跑原例并查门禁。为每项分别填 `receipt`，包括生产卡当前整数 `revision`、根评论 UUID `comment`、原帖全文 UTF-8 的 `sha256`、该行的 `evidence` 和本项目本项复验索引 `retest`。同一份复验报告须定位到不同的具体用例。出现 `shared_retest` 先查重复使用的索引。以下为两席分别使用的离线函数，导入路径为本包的 `scripts`。生产席只用交接允许共享的字段。原席与独立席各自核对后计算 `binding`，禁止把私有清单发给生产席。

~~~python
from upstream import delivery_line, receipt_binding

# 生产席生成交付行
line = delivery_line(gap, evidence)

# 原席和独立席各用已核实的 gap 与 receipt
receipt["binding"] = receipt_binding(gap, receipt)
~~~

指纹将复验绑定到生产卡、修订、整帖及单项凭证。它只用于发现错配。脚本不能代验实物或判断自由文本语义。只读入口实测不能代替共享存储验收或预算决定。

## 同版原帖纠偏

限未消费、非嵌套、无其他触发或未结依赖的同版原帖。General 先在登记时的原流程核实和接回，核对消费回执后才考虑改流程。直接更换流程会改变摘要，签出前或签出后发现变化均停写。跨版本接管须另按受管迁移路径核实，不沿用本入口的标记。旧格式、跨版本、原文无法绑定、证据有冲突或没有已授权独立重审席时保留原证，说明缺项。禁止为恢复而先升级流程、重贴原文、伪造成员答复或自行放行。

~~~sh
python3 scripts/upstream.py audit "$record" --sources "$sources"
python3 scripts/upstream.py restore "$record" --sources "$sources"
~~~

1. **重审只核错分。** 填 `reviewer` 为已核权的复核席 UUID。原席可只读预演。确需独立重审时，原席核实唯一入口，在登记后按 `references/mentions.md` 直接回复原等待根帖，委托一次并交出执行槽。由已获本卡委托的独立需求管理员或验证席核实全部原件、登记、逐项判定、复验与后续更正。复核席须与原席及生产席不同，运行时已绑定，操作包与对应复核能力均实际启用。独立席用自身身份执行 audit，必须核实清单无遗漏，不能从交接抄来源。缺项未清时不得发回恢复标记。签出与消费均从当前来源的全部有效决定按 scope、version 反查缺项。历史决定经核实后按来源规则放入 `history`，不能漏列待答项。对真实人工决定逐项核对 `review` 与 `accept` 的问题、成员、原始修订及产物。
2. **只交回一次。** 核实无其他入口、原席已退出且允许接回时，按 `references/mentions.md` 在原等待帖下直接回复核查依据和 audit 输出的整行 review，沿已授权的唯一评论入口交还原席。不得另发唤醒。两席根据同一原件独立重建相同记录和来源，私有输入不得贴到工单。摘要不同先复查，禁止改写原证。
3. **只有原席执行 restore。** 只接受该重审原帖单独触发的 Run。两次交接均核首次单条投递、准确归因、证据对应的触发评论、委派来源对应的已完成发帖 Run，以及实际接收席。错源、重试、合并投递或任一复核能力已停用时保留现场。沿原登记复核原工作流、轨迹、全部缺项及原成员答复，复用消费、发送、封存与静默换列。只回原阶段，仍由原项目最终验收。结果未知或重复事件只查原回执。普通回复、跨版本接管与本次恢复不得并行。
