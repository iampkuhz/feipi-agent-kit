### Runtime forensics

**当前会话负责从获授权的异常实例采样，交付带证据引用的诊断。**

1. **核对实例并采样。** 确认授权、目标实例和实际操作面。Web UI、IDE 或 Electron 调用 `$feitato-control-ui`，交互 CLI 或 TUI 调用 `$feitato-control-cli`。先完整读匹配的 Skill 并核实其身份，再确认项目驱动能从同一实例取得所需信号。忙转采 CPU profile，查泄漏采 heap snapshot，视觉异常采 CDP trace。实例未确认、缺匹配的 Skill 或驱动采不到所需信号时，停在附加和采样前并报告缺项。
2. **约简工件。** 找出 hot path 上的函数、泄漏对象到 GC root 的 retainer chain，或无输入仍触发的循环。大工件按 `$principle-guard-the-context-window` 交获准的 subagent 约简，主会话保留发现及原工件路径。
3. **复证机制。** 在同一实例做最小现场对照。涉及状态变更时，先确认变更授权、原状态和恢复办法，结束或中断后恢复并核查原状态。机制未能证实时，报告已有证据并说明缺口。
4. **定位源码。** 将现场发现映射到文件、符号及实际分配或调度行。缺符号或行号时说明定位范围。
**最终回复检查点。** 每次按本路线回复都原样保留一行 `throughput checkpoint: n/a, read-only forensics`。因缺授权、目标或采集能力早停时也照此回复。

**交付诊断。** 报告采样信号、约简发现、现场对照或证据缺口、源码位置及工件路径。查明原因且获准修复缺陷或改进性能后，从本 Skill 根完整读取 `playbooks/bug-fix.md` 或 `playbooks/perf-issue.md`，进入相应路线。
