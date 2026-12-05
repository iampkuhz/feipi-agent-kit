# 术语

- TLC 是执行 TLA+ 规则检查并给出 Trace 的模型检查器。
- 比较原配置和派生运行时，原样保留 `INVARIANT`、`PROPERTY`、`VIEW`、`SYMMETRY` 及边界约束名称。
- `breaks` 表示展示状态中的模型状态均违反同一规则，`mayBreak` 表示只有一部分违反。
- 最短违规路径以报告的路径编号为准。未检查的规则独立列出。
