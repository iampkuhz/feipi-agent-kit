# 从原始决定到交付

## 来源

建卡、转交及每次接手先查原始输入、后续更正和仍适用的硬边界。把可共享的原话逐字放进用户来源段。不能外发时仅写安全索引、修订、适用版本和明确标记的受限来源摘要。两者分别列出，不把摘要放进引文。原话保留时间和消息定位，不覆盖历史更正。同一原件只引一次，本版补充决定不得漏交。

- **交接不增加权限。** 用户决定、强制规则、机器事实、上一席交接和建议分别写出处、动作、范围与版本。下一席按原定位重新查证。转述或代录即使署名成员也归派生内容。缺原件时标明未核实，不新设审批或授权。错引只撤销派生停点，继续已有证据覆盖的部分。
- **给我看看。** 方案达标且可自动验收时完成并展示。已授权全流程则记录本步已验并继续。明确等本人确认才等待同版决定。仅接受方案或要求修改均不授权实施。已有实施许可也不能解除单独的方案确认要求。暂不动真实资料时保留限制，合成方案照常验收。强制规则和独立复核各按原依据执行。
- **写前核实。** 按本节下方「回查与核验」对照交接和原件。新建或转交用户来源段时用最终稿校验，接手、改约定或换列前重核动作。来源已修订先更新受影响的判断。禁止用措辞匹配、交接自报字段或历史验收放行。

### 回查与核验

从本 Skill 根运行以下命令。只核动作时省略 `--body`。生成正文按本包 `templates/task.md`「用户来源」，下一棒沿用同段或引用原卡该段及版本。引用交接仍须重读原段和原件。既有卡不为套用格式而改写。

```sh
python3 scripts/decision.py authority "$record" --sources "$sources" --body "$draft"
```

1. **原件由本次运行方独立回查。** 禁止从交接 JSON 复制来源清单。原卡按本包 `references/operations.md`「查询工单与执行」取完整评论，核对归属、原作者、修订、正文和后续决定。其他渠道在原权限内核对原记录。先确认谁有权决定，再按上下文逐项核定语义。工具只校验记录关系，不能证明成员未代录、摘要忠实或来源齐全。
2. **私有 sources 数组每个 ref 一项。** 用稳定消息定位或受限索引，带整数 revision、author_type（member、policy、system）、author_id、原始 UTF-8 正文的 sha256 和 decisions 数组。用户来源的 mode 为 quote 或 summary。受限原件在原权限内先独立核对可公开的脱敏单行摘要，取其 UTF-8 指纹 summary_sha256。禁止从待验交接反填。每条决定带 action、scope、version。授权用 authorize，明确人工停点用 review（提问时含 question），禁止范围用 deny，事实前置用 prerequisite。后续 accept、revise 或 implement 另绑 artifact。修订只认同一定位的最高版，同版冲突先查原件。跨消息更正时保留原话及更正原件。把已失效的动作移到原件的 history 数组，撤回消息以同结构记录 withdraw。按版本核对两处引文或摘要。只有 decisions 中仍适用的动作参与授权判断，保留未撤销的边界。旧清单只有空 decisions 时可核对给出的历史引文，须由运行方补全 history 后才能查出漏交。无关评论不列入 history。私有清单不得随稿外发。
3. **交接 record 保留 scope、version、decider 和 origins 数组。** 每项含 kind（user、rule、fact、handoff、suggestion）、ref、revision、action、scope、version。user 只填完整 quote 或脱敏单行 summary。多项决定共用同一来源定位，但每个 review 要有对应的 user 条目。同一原件、范围和版本下有多项确认时，逐条写明 question。无独立来源或只有旧 direct、verified、current 时不能授权或要求审批。逐项核对 authorized、human_stop、restriction 和 prerequisite，分别核验后续实施和真实数据范围。implementation_source 表示有未完成的实施阶段，前置未满足时保留已验收事项，不能整单结案。revision_source 表示本版产物尚有修改要求，核实后返工，禁止按交接标签结案。来源缺失时保留未解除的原有限制，先回查，不把缺据解释为已获同意。
4. **按问题核对验收。** 每个具体问题都须明确覆盖，哪怕只有一项。运行方从答复原件核实后，在 accept 上写入 review_ref、review_revision 和 questions 数组，分别对应要求的原件定位、修订和已答问题名。一个答复涉及不同原件时分条记录。正文通过不解除预算等待。同名问题重新提出时核对新的定位或修订。仅在原要求没有具体问题时，才沿用同版整体答复。旧记录列明同一问题却缺定位或修订时，按 recheck_sources 查原回执并补齐关联再验，不放行或重复索取。明确属于其他问题或其他轮次的答复不影响本次等待。
5. **有出入先自行重核。** recheck_sources 非空时，按列出的定位核对当前动作，补正来源和条目后再验。交接漏抄已答事项不能重复索批。强制审批必须对应已核具体条文及 rule 条目。私有 policy 用 ref 定位条文，sha256 核对条文原文，document_sha256 另核所属文件，不能从整体流程指纹推定。未核实的停点不得向用户发问，也不能据此结案。没有单独验收要求时，局部答复不替代原自动验收和风险检查。其他已有独立依据的动作按原范围继续。

## 首屏

先报异常、影响、实际状态、责任人和下一步，再说是否需要用户操作。原卡对象、版本和假设范围随交接保留。使用本 Skill 根 `scripts/decision.py` 的 report 和 verify 处理可表达的维护结果。输入记录复用上面的字段，issue、status、owner 来自原卡，result 对应 observed.stage。observed 同时含读回的 issue、version、status、owner、evidence。计划另存，不能充作读回。

```sh
python3 scripts/decision.py report "$record" --sources "$sources" > "$summary"
python3 scripts/decision.py verify "$record" --sources "$sources" --body "$summary"
```

unpublished 表示尚未发布，unbound 表示待平台关联，unverified 表示未验完，unknown 表示执行结果不明。recovered 须附原 receipt 及 replayed=false，delivered 须附 accepted=true。decision 须有本阶段原始 review 依据，question 填具体动作。首屏检查通过后再按渠道补必要信息及原生引用。其他状态沿进展模板逐项核对，独立复核、状态路由及实际提交按项目规则执行。

当 delivered 仍有有效 review 时，done 和 accepted 不能代替决定。核实当版 artifact、decider 与 decision 的 member、actor_type=member、comment_id、action=accept、version、artifact、current=true，原始 accept 的 ref 须对应这一决定。逐项答复分散在多条评论时，先定位本次回执，再合并同一决定人对同一范围、版本和产物仍有效的验收项。无独立门禁须明确 independent=false，缺项先核实。独立门禁另设 independent=true，observed.review 须有与 operator 不同的 reviewer、对应 artifact 和 version、passed=true 及 evidence。冲突时先报异常并回到原系统核实，不声称完成或索取无依据的人工审批。remaining 有后续阶段时不能报整单完成。
