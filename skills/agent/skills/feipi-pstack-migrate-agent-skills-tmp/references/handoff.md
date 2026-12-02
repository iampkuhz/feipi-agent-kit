# 单文件验收与交审

派发、冻结首稿和实际交审前，按对应阶段核对实物、角色、证据及门禁。

## 单文件事项与交付检查

在已有文件证据清单里按以下 15 项标记实际输入版本、执行者、产物或证据、完成或受阻、交给谁。一个角色可连续完成数项。派发时明确哪些事项或语义组能同时执行、谁统一合成、共用检查由谁运行。可并行项走不同角色时记录实际起止。槽位或依赖限制导致串行、复用或不适用时注明原因，按实际记录评价并行范围。

单文件负责人派子 Agent 做输入预检，原件冻结后分派术语与调用核查、宿主与夹具、独立预期和首稿。各组在所需证据到齐后执行。终稿冻结后并行派独立试读、入口复跑和交付门禁，输入均绑定本版。共用静态检查及已有入口证据同输入只跑一次。子 Agent 逐项交证据和缺口，单文件负责人统一合成、按受影响项复验并交审，获批后按 `references/intake.md`「批准后写回 Git 工作树」派写回。总控以各阶段回执更新台账。

| 顺序与事项数 | 各项交回的结果 | 等待条件 |
| --- | --- | --- |
| 取证与首稿 · 6 | ① 术语身份和触发 ② 真实调用及宿主事实 ③ 独立原件解读 ④ 正常与相邻反例预期 ⑤ 可运行的夹具与环境 ⑥ 冻结首稿、分组及消费者绑定 | 核定原件解读后起稿。独立核验者看到候选前冻结预期，夹具可与起稿重叠。 |
| 分组回改与合成 · 5 | ① 各组必须保留的行为及问题 ② 短案计量、实改复验与取舍 ③ 可提前运行的场景结果 ④ 同输入一次执行的确定性证据 ⑤ 单一负责人统一写回、重建对照并冻结四件套 | 各组读同一候选快照。独立组分派短案与边界，组稿只交建议或已验补丁。共享规则和直接消费者改动由写回人对齐再合成。 |
| 终稿验收与交审 · 4 | ① 四件套独立试读 ② 最终入口行为验证 ③ 交付实物和证据核验 ④ 核齐结果后在单文件会话交审 | 前三项针对同一冻结终稿，可独立完成的检查并行交给获授权的子 Agent。同输入且覆盖足够的证据可沿用。单文件负责人汇总核验结果，核齐本版门禁后交审并回传。 |

发布交审前比较实际四件、消费者和每项证据对应的版本。语义变化须补验被改变的判断，即使只改审阅稿一句结论，也要核对该句是否改变用户的执行或确认。保留输入及结论仍适用的证据。已有交审版出现历史证据缺项时登记范围，以原版补核或按实际授权修订。

**按实际读取量审阅。** 本项目以 80 行作为复核参考。超过时，区分整载入口、作决定前必读和额外探查。用代表任务验证选路、目标读取、行为和停点，说明保留相关内容的原因及可去重复。行数本身不拦交审。必需行为失败或证据缺失仍按对应验收项处理。原件引用整份目标时保留整份。

每轮回改及终稿交审按本 Skill `references/sentence-review.md`「单文件句级查重与 Token 准出」执行。用本轮冻结的扫描器分别检查最终候选、原件解读和迁移审阅稿。两向溯源接入已有分组记录，实际读取放入入口核验证据。已交审版按原绑定的检查器核对原记录。

### 自动检查派发、分组与交审

派工领取、首稿和新交审由单文件会话的核验子 Agent 在实际 Kit 根运行当前 Skill 的 `scripts/check_review_handoff.py`。先用 `rule-inputs` 取得 Kit 发布源和项目门禁的 SHA-256。按相同包内路径核对已加载的迁移和治理 Skill，匹配后填入交接 JSON 的 `rule_inputs`。安装版与 Kit 源码不符时，从 Kit 根运行 `./workbench install skills --agent codex --skill <失配的 Skill ID>` 更新对应发布副本。当前两份包的 ID 是 `feipi-pstack-migrate-agent-skills-tmp` 和 `feipi-skill-govern`。重新加载后再绑定。单文件会话在开工和回签时核对版本并回传对应结果。已有在途任务保留冻结表，在下一适用阶段核对改动条款，补验受影响项后记录新表。指纹核对版本，正常新会话的工具读序另证明实际加载。发布和本地安装单独核实。旧版重发和回看沿用该版历史绑定。

跨会话待办和审阅台账按项目当前状态读取。状态更新沿对应版本记录，规则指纹只覆盖执行规约及检查入口。

```sh
project_root="$(pwd -P)"
python3 "$skill_root/scripts/check_review_handoff.py" rule-inputs
python3 "$skill_root/scripts/check_review_handoff.py" "$stage" \
  "$project_root/docs/maintenance/pstack/file-review-register.md" "$handoff_json"
```

阶段参数依次用 `dispatch`、`plan` 或 `review`。缺当前规则表、缺项或指纹过期都会失败。修复该项后重跑，其他文件继续。

| 调用时点 | 写入交接记录的字段及检查结果 |
| --- | --- |
| 配对会话领取派工或接受审阅反馈时 · `dispatch` | 以本次任务的实际值填 `file`、`host`、`thread`。验证台账里该文件与当前会话一对一，检查通过再起稿或改稿。路由不符时回传正确入口。新会话先由总控登记配对，再入队。 |
| 首稿冻结、派组前 · `plan` | `plan` 含 `author`、`writer`、`shared_checker`、`mode`、`groups` 和 `first_draft`。角色填可追溯的执行者。分组列对象 `id`、`owner`，组范围沿用分组对照。首稿绑定 `original`、`interpretation`、`candidate` 三件，各有 `path`、`sha256`。并行模式填 `parallel` 并列出不同执行者，因依赖或槽位串行时填 `serial` 与实际 `serial_reason`。 |
| 最后一处改动后、交审前 · `review` | `group_runs` 按组登记 `owner`、`started_at`、`finished_at` 和 `evidence`。时间使用有时区的 ISO 8601。声明并行须至少有两个不同执行者的实际工作时间重叠。最终 `artifacts` 绑定四件，键为 `original`、`interpretation`、`candidate`、`review`。 `consumers` 以直接消费者名绑定实际文件，无直接消费者时填空对象。核验结果存入下方 `checks`。 |

`checks` 包含 `readthrough`、`entry` 和 `delivery`，各有 `owner`、`status`、`evidence` 和 `inputs`。试读与交付检查的 `inputs` 是四件名称到实际 SHA-256 的映射。入口检查用 `candidate` 加实际消费者名到 SHA-256 的映射。核验者在运行及读稿时记录所用指纹。通过填 `passed`。入口按规约只能验证有限场景时可用 `bounded` 并在 `limit` 写明已核范围和待验证边界。已运行的必测场景失败时按失败处理，留在待修订，修复并用同版实跑复验前暂停文件级确认。实物和证据路径可相对于交接 JSON。审阅稿一字改动即可让原试读指纹失配。独立核验者补核受影响的判断后，给出对应最新四件的回执。程序核对证据存在、版本一致、角色分工与执行重叠，语义、授权和实际行为由相应核验人按原规约判断。

`sentence_review.reports` 绑定 `candidate`、`interpretation`、`review` 三份扫描 JSON，各填 `path` 和 `sha256`。`sentence_review.evidence` 填句对语义复核、Token 回减轮次和准出说明的证据路径。负责人完成语义复核并达到准出后填写 `sentence_review.status: passed`。`review` 检查拒绝缺项或输入指纹过期的报告。同一版三份报告使用同一版扫描器。

`skill_calls` 绑定本轮独立 Skill 引用核查。填 `version: 1`、`status: passed`、独立复核人 `owner`、原件和候选的 `inputs` 摘要、冻结扫描器生成的 `scan` 路径和 SHA-256，以及语义复核 `evidence`。复核者先看固定原件，在 `occurrences` 逐处记录 `source_line`、`source_column`、`source_text`、分类 `kind` 和 `reason`。分类用 `independent`、`internal` 或 `mention`，隐式调用也入表。同包引用和普通提及的理由指出原句内可判定的路径或语义，按原件分类后再对读候选。独立引用的 `candidate` 填实际执行处 `line`、无美元符号的 `id` 和 `state`（`available`、`reserved` 或 `upstream-search`）。本地临时承接沿 `references/candidate.md`「跨 Skill 待接通」另记入口和范围。拆分 Reference 可冻结同一上游提交的准确原文摘录，并记录原行映射。

首次交审和修订交审均用当前仓库的 `skill-calls` 门禁核对实际原件和候选。仍在使用较早冻结检查器的任务，在交审前另在 Kit 根调用当前 Skill 的 `scripts/check_review_handoff.py`，传入 `skill-calls "$handoff_json"`。扫描器指纹变化时，对同一固定原件和 Git 提交重扫并绑定新证据，其余冻结输入沿用原绑定。检查器核对摘要、初筛覆盖、候选行内代码及待接通。从原件命中中识别显式 `$skill-id`、点名的 `principle skill` 和调用语句中指名的 `skill`，拒绝归作包内引用或普通提及。其他写法由复核者对照原句和实际入口判定。已交审旧版按原冻结证据回看。

每份新交审在 `reference_review` 记录从固定原件独立识别的执行引用。按 Governance `references/entry-writing.md`「包内执行引用」核名、触发、读或执行及原范围，再从候选反查。独立核验者填写 `owner`、原件和候选的 `inputs` 摘要及 `evidence`。按 `references/candidate.md`「先核承接再删重复」在 `evidence` 核齐实际路径和试删结果，含沿已加载入口承接的情况，才填 `status: passed`。逐处 `calls` 填原件 `source_line`、`source_ref`，候选 `line`、行内 `ref`、调用者的 `caller_rule` 和两条路径的证据 `active`、`inactive`。仅获准新增引用填 `added_basis` 和实际批准依据。显式文件名若只是普通提及，填 `mentions` 的原件行、原词和理由；无调用或排除项时使用空数组。

外部工具或组件及独立登记的查询 ID 明确标 `kind: external`，使用候选原样可解析的 ID 或链接。可读目标绑定 `target` 的实际路径与摘要、决定前读到的 `lines`；外部目标可以绑定官方入口的同版只读实物，本地目标如从项目根解析，填本次真实 `project_root`。引用改指新路径时用 `mapping` 记录目标等效或获准变更的依据。必读目标缺失填 `missing` 和本地停点。`remaining_restatements` 须为空数组。程序拦截显式 SQL 或文件引用失踪、可识别的整份变片段及目标字面复写。隐式工具身份、同义复述和未被自动识别的范围变化由独立核验者负责。旧冻结仍可回看，新版本必须另过现行 `review`。

## 交审交付

逐文件交审默认交 Markdown，回复依次提供固定原件、原件解读、隔离候选实物、迁移审阅稿。台账绑定实际交审版，重发原版沿用其时间和证据。正文版式见从本 Skill 根读取的 `references/candidate.md`「统一交审版式与待审回填」。HTML 快照只在明确要求时交付。

在交付客户端验证原件、候选、稿件及审阅所需的文内链接。移动端跳转无法验证或失败时，补齐必要材料就地可读，将解读与审阅稿作为独立 Markdown。用本 Skill 的 `scripts/check_standalone_review.py` 初筛本地路径和锚点，真实交付渠道的可读性另行试读。

## 迁移清单检查

从 Kit 根用 `python3 "$skill_root/scripts/check_migration.py" "$manifest" --source-root "$source_root"` 检查。共享工具从该工作区的 Governance 发布源读取。按 `templates/migration-manifest.template.json` 登记完整上游 Git SHA、Skill ID/源码路径及显式依赖。依赖填 `id`、`caller`、`source`、`kind`、`behavior`、`disposition`、`target`、`missing`、`verification`。若提供 Markdown 清单，用一个 `json migration-manifest` 围栏。迁入目标的预留 ID 及正文位置按「跨 Skill 待接通」记录。旧清单可读取，缺少新版位置证据时不能用作现行交审证明。

逐文件检查传 `--source-root`，来源可取时传 `--upstream-root`；隔离安装验证追加 `--installed-root`，正式入库校对 registry 时用 `--registered`。`frontmatter.source` 与 `frontmatter.adapted` 声明固定入口和允许改写的字段。程序检查可确定事实，实际行为从候选入口复验。分组计量从 Kit 根用 `uv run --script "$skill_root/scripts/count_review_tokens.py" "$original" "$candidate" "$groups"`。
