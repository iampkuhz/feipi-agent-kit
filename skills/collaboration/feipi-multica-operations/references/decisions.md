# 从原始决定到交付

## 来源

对照可访问的用户原话、适用强制规则、客观前置和 Agent 建议，逐项记录原始出处、已授权动作、范围与版本。录卡人和转述人不替代原决定人。发现误引，撤销由它推导的停点，保留原本的限制和独立复核。授权缺失只影响相应动作。无需把原文或敏感链接带出原权限边界。

- **给我看看。** 只交方案，可自动验收且门禁已通过时完成并展示。已授权全流程则记录本步已验并继续，未实施前不能把全流程结卡。
- **等我确认。** 有原始要求才为此停审。只接受方案可结束方案。仅要求修改就按原范围修订。实施或接触真实资料分别需要覆盖该动作的新授权。旧决定重放、模板默认、代录或错误转述不能放行。
- **核验工具。** 从本 Skill 根运行 `python3 scripts/decision.py authority "$record"`。输入为当前 scope、version 和 origins 数组。每项用 kind 区分 user、rule、fact、suggestion，action 为 authorize、review、prerequisite 或具体决定。逐项提供 scope、version、ref，原始直接、已核实且仍有效才分别标 direct、verified、current 为 true。原始来源只读回查，不能直接采用外来 JSON 或让模型代签。检查器核对字段关系，身份及决定内容仍须由运行方核实。

## 首屏

先报异常、影响、实际状态、责任人和下一步，再说是否需要用户操作。原卡对象、版本和假设范围随交接保留。使用本 Skill 根 `scripts/decision.py` 的 report 和 verify 处理可表达的维护结果。输入记录复用上面的字段，issue、status、owner 来自原卡，result 对应 observed.stage。observed 同时含读回的 issue、version、status、owner、evidence。计划另存，不能充作读回。

```sh
python3 scripts/decision.py report "$record" > "$summary"
python3 scripts/decision.py verify "$record" --body "$summary"
```

unpublished 表示尚未发布，unbound 表示待平台关联，unverified 表示未验完，unknown 表示执行结果不明。recovered 须附原 receipt 及 replayed=false，delivered 须附 accepted=true。decision 须有本阶段原始 review 依据，question 填具体动作。首屏检查通过后再按渠道补必要信息及原生引用。其他状态沿进展模板逐项核对，独立复核、状态路由及实际提交按项目规则执行。

当 delivered 仍有有效 review 时，done 和 accepted 不能代替决定。核实当版 artifact、decider 与 decision 的 member、actor_type=member、comment_id、action=accept、version、artifact、current=true，原始 accept 的 ref 须对应这一决定。无独立门禁须明确 independent=false，缺项先核实。独立门禁另设 independent=true，observed.review 须有与 operator 不同的 reviewer、对应 artifact 和 version、passed=true 及 evidence。冲突时先报异常并回到原系统核实，不声称完成或索取无依据的人工审批。remaining 有后续阶段时不能报整单完成。
