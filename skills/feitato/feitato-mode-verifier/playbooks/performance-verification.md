# Performance verification · 独立复核性能

1. **测前固定目标。** 完整读 `$principle-explain-the-number`，写清指标对应的真实用户行为、参照条件、阈值和可能的替代解释。按 `$feitato-verify-benchmarks` 核对测前关口。命令行与界面选匹配的 `$feitato-control-cli` 或 `$feitato-control-ui`。
2. **独立复跑同一负载。** 固定基线与精确候选的身份、数据、环境、配置、预热、采样范围和命令。先确认测到了声称的实际操作。先保留两边原始证据，再比较；局部夹具只覆盖它实际执行的行为。
3. **采用数字前复核。** 再按 `$feitato-verify-benchmarks` 检查可比性、代表性和影响结论的波动。按已审阈值判断，条件不齐或测错目标时写 `INCONCLUSIVE`，交恢复条件。发现明确回归时交复现与影响。
4. **交证据。** 给两边版本、运行命令、指标、差异、阈值、原始证据入口及结论。放行沿 Verification 的候选绑定和 Workflow 停点。
