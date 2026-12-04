# Pstack 全树迁移分组台账

固定上游 `41e400932eca14f289e7db717a70455256b6d388`，Git 跟踪路径 **554**，无 `.sql` 文件。全路径按 Git 对象盘点，处置结论随各组证据回填。 [固定上游](upstream.md) · [路径台账](pstack-path-inventory.tsv) · [批次输入](../../../tmp/pstack-grouped-20261205.11ij4iz0/batch.json)

**审阅窗口 5/50。** Feiteto 旧文件审阅已收口，正式整包缺项随本批推进。单组按冻结清单交审。

| 工作组 | 上游路径数 | 本轮状态 | 范围与证据 |
| --- | ---: | --- | --- |
| Feiteto 包内代码与测试 | 41 | 20 路径已冻结待审，整包元数据另补 | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/candidate) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/disposition.tsv) · [交审](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/交审说明.md) · [冻结清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/manifest.json) · [元数据派工](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/metadata-dependency/dispatch.json) |
| 原则与 Benchmark | 25 | 25 条处置，分组发布已在隔离 Git 演练，独立核验中 | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/candidate) · [注册缺项](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/evidence/registration-gap.md) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/disposition.tsv) · [分发演练](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/evidence/registry/publication-rehearsal.md) |
| Statechart | 410 | 候选已冻结，按独立复核返修 | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/candidate) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/disposition.tsv) · [冻结清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/candidate-manifest.json) · [冻结清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/candidate-manifest.json) · [独立复核](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/receipts/independent-review.json) |
| 独立工程与写作 Skill | 40 | 两份写作候选冻结，正式注册与调用切换待确认 | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/candidate) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/disposition.tsv) · [首批说明](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/写作组首批.md) · [冻结清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/writing-r1-frozen-manifest.json) |
| 文档、agents、自动化与插件元数据 | 38 | Benny 静态稿 v2 待独立回核 | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/candidate) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/disposition.tsv) · [v1 独立复核](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/receipts/independent-review.json) · [v2 冻结回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/receipts/candidate-frozen-v2.json) |

已登记全部 554 条逐路径处置。已记录路径的候选成熟度随各组证据更新。首批执行位置、旧批收口和恢复顺序见[续跑检查点](../../../tmp/pstack-grouped-20261205.11ij4iz0/continuation.md)。组级变化由 [摘要脚本](../../../tmp/pstack-grouped-20261205.11ij4iz0/summarize.py) 读取。

### 收件要求

逐路径填写迁移、等价承接或有据不入库。保留固定来源、许可和实际运行依赖。整份候选按路径和 SHA-256 冻结，同版批准后提交。组内未核路径保持待核。

```json pstack-review-window
{
  "batch": "pstack-grouped-20261205.11ij4iz0",
  "files": {
    "groups/engineering-skills": {
      "status": "reserved"
    },
    "groups/feiteto-runtime": {
      "sha256": "a15e53e49fcf7fa257578d6e7ea389e8cb635267ffed8ffd129879cc16fbe278",
      "status": "review_ready"
    },
    "groups/plugin-docs": {
      "status": "reserved"
    },
    "groups/principles-benchmark": {
      "status": "reserved"
    },
    "groups/statechart": {
      "status": "reserved"
    }
  },
  "limit": 50,
  "paused": false
}
```
