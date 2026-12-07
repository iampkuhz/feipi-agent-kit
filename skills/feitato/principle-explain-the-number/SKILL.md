---
name: principle-explain-the-number
description: 在测量前，以及采信、报告或依据实测数字行动前，确定什么结果会改变决定，查实际完成量与限制因素，核对性能数字或 Eval 证据是否支持结论。
disable-model-invocation: false
user-invocable: false
icon: gauge
color: cyan
install-scope: project
---

# 解释实测数字

1. **测前定判据。** 写下要作的决定、会改变选择的结果和噪声下限。轮间波动更大时，停止用这项差异作决定。
2. **审核性能数字。** 性能采集前及采信、报告或据性能实测数字行动前，用 `$feitato-verify-benchmarks` 分别审核计划、环境和运行证据。已有数字也查原运行。同阶段审核只在目标、口径和工件一致时复用。缺入口或证据时报告并停在相应动作前。
3. **核完成与限制。** 性能数字按实际 profile 或计数器定位瓶颈，排除错误、跳过、缓存、计时遗漏、调优不足、噪声和局部影响。其他数字按任务证据查限制因素。附次数、波动范围和限制因素。
4. **纯 Eval 查每轮完成、跨轮次和模型的复现及场景相关性。** 含延迟或吞吐时，仅其性能数字另经 Benchmark 审核。
