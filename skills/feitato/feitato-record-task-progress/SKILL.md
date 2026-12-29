---
name: feitato-record-task-progress
description: 为长时、无人值守或多阶段任务保留可复核的决定、理由、证据与结果。续跑、换人或评审需要回看判断时，沿同一 TSV 追加记录。
disable-model-invocation: true
install-scope: project
icon: shield
color: purple
---

# 记录任务进展

1. 选本任务唯一的台账。单任务用工作目录的决策记录，如 `decisions.tsv`，多个任务用 `.audit/<task-slug>.tsv` 分开。调用方已定名字时沿用，例如 Hillclimb 的 `decision.tsv`。默认把日志放在 Git 工作树外或用 `git check-ignore -- <path>` 证明已排除。确需让评审看到决策链且获准时，才随任务提交。
2. 通用记录从 `references/decision-log-template.tsv` 起，字段为 `ts, phase, decision, why, evidence, result`。从 Skill 根调用 `scripts/log.sh <logfile> <phase> <decision> <why> <evidence> <result>`。脚本自动记 UTC 时间、首次补表头、把制表符及换行换成空格，并防止表格把输入当公式。每份台账由一位执行者写入，交接后再换写入人。可手动追加时沿同样的单行与单元格规则。
3. 已有路线定义列时按其列写。Hillclimb 先读本轮 `decision.tsv`，每轮追加它规定的九列及 `kept` / `reverted`。通用脚本仅写六列表，不混写。记录取舍、验收、改道、撤回、阻断或门禁修复，循环每轮一项。用短句写理由，证据给真实引用，结果写实际判定。记录用语沿用本任务已接通的 `$feipi-writing-compose-text` 只校订规则或 `$feitato-review-technical-docs` 根的 `line-editing/guide.md`。
4. 同一会话的后续轮沿原 run。接手、替换或新会话另开 run。追加前读末尾。新 run 接续已有记录，或原 run 在别的 run 已开段后回来，先追加 `start` 行，标出此前未由本 run 写入的时间范围及本 run ID。`start` 单供这两种接续。已有错误只追加更正，留下原行。
5. 交接前只用宿主给的本 run 轨迹及其可读证据，检查本 run 各段是否真实发生、证据能否打开、重要转折是否漏记。缺项时追加；证据失实也追加纠正。跨厂牌独立评阅需真实可用且获准的另一供应商。按总入口派有权读本次台账与轨迹的评阅者，找弱证据、跳过的验证、冒进及遗漏。未能取得该评阅时标明缺项。
6. 有台账的交付以 `Attention` 收尾。取得评阅时先写 `reviewed by <model>`，逐条定位发现，或写 `No flags`。未取得时说明具体缺项。只读复核按行查看 TSV 并逐条核对证据。
