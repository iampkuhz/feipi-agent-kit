# Pstack 全树迁移分组台账

固定上游 `41e400932eca14f289e7db717a70455256b6d388`，Git 跟踪路径 **554**，无 `.sql` 文件。全路径按 Git 对象盘点，处置结论随各组证据回填。 [固定上游](upstream.md) · [路径台账](pstack-path-inventory.tsv) · [批次输入](../../../tmp/pstack-grouped-20261205.11ij4iz0/batch.json)

**审阅窗口 5/50。** 首批短名版已放入正式 Kit 工作区。以 `cd86c2e` 为基线，在 IDE 的 Git 变更面板查看暂存差异。待同版确认后提交。 [Feitato 入口](../../../skills/feitato/feitato-mode/SKILL.md) · [Statechart 入口](../../../skills/feitato/feitato-statechart/SKILL.md) · [注册表](../../../skills/registry.yaml)

## 首批请确认的三项交付

本批交付两个项目级 Skill 和一份静态资料。只需核下面三项的用途、摆放和启用范围。已核的脚本、样例、执行位和测试夹具随各组入库。

| 交付项 | 本次怎么做、放在哪里 | 特殊处理与后续事项 | 请确认 |
| --- | --- | --- | --- |
| **Feitato Mode** | 把原工程协作 Skill 的 30 个文件移入 `skills/feitato/feitato-mode/`，调用改成 `$feitato-mode`。在包内补齐 PR watcher、Worktree 审计以及测试。 [正式入口](../../../skills/feitato/feitato-mode/SKILL.md) | 仅项目级安装，需显式启用。PR 首查只读，Worktree 审计只给建议，实际清理按原授权流程。真实 GitHub 回读、任务唤醒和待接入的后续 Skill 单列验收。 | 是否接受用这个短名取代原入口，把两项运行脚本随模式交付。 |
| **Statechart** | 新增 `skills/feitato/feitato-statechart/`。输入 TLA+ 模型，输出 Mermaid 状态图和规则报告。 [正式入口](../../../skills/feitato/feitato-statechart/SKILL.md) · [计数器报告](../../../skills/feitato/feitato-statechart/tests/upstream/corpus/Counter/report.md) | 仅项目级安装，需显式启用。默认检查本地 Java 和 TLC，缺依赖时报出缺项；联网安装须有授权。378 个测试文件留在 Git，安装时过滤。真实 TLC 和选定夹具已验证，Windows 实机和完整测试套件待验。 | 是否接受它作为独立的状态模型验证 Skill，以及目前的安装与依赖边界。 |
| **Benny 参考包** | 19 个路径放在 `docs/maintenance/pstack/reference-pack/`，含指南、宿主说明和 Benny 配置与对接模板。 [资料入口](reference-pack/README.md) · [Benny 对接规则](reference-pack/benny/handoff.md) | 配置保持 `review_only`。对接规则限定谁能分流、何时停止重复修复、谁能外发。Slack、工单连接器、调度及真实 UI 待项目接通后验收。 | 是否接受本批先收录文档和模板，等有实际使用场景时再单独确认启用。 |

配套 diff 更新 registry、Workbench 的短名识别，以及迁移 Skill 的 IDE 交审流程。它们支撑本批使用和审阅，不新增第三个可调用 Skill。原则、写作、Benchmark 和其他工程 Skill 另批列出用途、落点及未决项后交审。

三项都符合预期即可一次确认。想调整某一项时，给项名及需改的处理方式、位置或启用边界。确认范围是上面的 Git 差异及配套修改。

## 图片、元数据与孤立文件

- Guide 移除 6 张插图及其 Markdown 引用。参考包的上游 Logo 一并移除。两个首批 Skill 移除自定义 PNG 及 Codex 字段，使用客户端默认图标。
- 删掉 `reference-pack/upstream-metadata.json` 和该目录重复的 `LICENSE`。固定上游版本留在参考包首页。参考包引用仓内同字节的 MIT 许可证，两个可分别安装的 Skill 各自携带许可证。
- `feitato-mode` 审核了原有 54 个文件。撤下 `assets/engineering-feiteto-mode.png` 后，剩余 53 项均有入口、调用、测试发现规则或分发用途，未发现其他孤立文件。`*.test.ts` 和 `types.compile.ts` 分别由 Bun 与 TypeScript 实际加载。[包内引用核查](../../../skills/feitato/feitato-mode/maintenance/README.md#包内引用核查)

## 分组进度与证据

| 工作组 | 上游路径数 | 本轮状态 | 范围与证据 |
| --- | ---: | --- | --- |
| Feiteto 包内代码与测试 | 41 | 首批移至 `skills/feitato/feitato-mode/` | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/candidate) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/disposition.tsv) · [交审](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/交审说明.md) · [冻结清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/manifest.json) · [元数据派工](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/metadata-dependency/dispatch.json) · [合并审阅草案](../../../tmp/pstack-grouped-20261205.11ij4iz0/review-cohort-final-75cgd3lh/brief.md) · [同版证据](../../../tmp/pstack-grouped-20261205.11ij4iz0/review-cohort-final-75cgd3lh/integration-recheck.json) |
| 原则与 Benchmark | 25 | 优先四项 r3 项目级验证通过，余下 21 项 r2 定向语义回签通过，待同版注册 | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/candidate) · [注册缺项](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/evidence/registration-gap.md) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/disposition.tsv) · [分发演练](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/evidence/registry/publication-rehearsal.md) · [21 项交接](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/remaining-draft.a1tHK1XU/handoff.md) · [语义派工](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/remaining-draft.a1tHK1XU/independent-semantic/dispatch.json) · [调用派工](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/remaining-draft.a1tHK1XU/independent-calls/dispatch.json) · [21 项 r2](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/remaining-semantic-r2.tnFQdjn1/handoff.md) · [本轮领取](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0256.9nt82c_t/principles-benchmark-claimed.json) · [优先四项 r3](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0256.9nt82c_t/principles-priority/receipt.json) · [21 项 r2 回签](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0256.9nt82c_t/principles-semantic/receipt.json) |
| Statechart | 410 | 首批移至 `skills/feitato/feitato-statechart/` | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/candidate) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/disposition.tsv) · [冻结清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/candidate-manifest.json) · [冻结清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/candidate-manifest.json) · [独立复核](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/receipts/independent-review.json) · [v2 清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/revisions/v2/candidate-manifest.json) · [v2 独立回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/receipts/independent-review-v2.json) |
| 独立工程与写作 Skill | 40 | 工程整合 59 路径冻结，九案有界复验通过；写作 r2 项目级安装与 Teach 定向验证通过，余下 21 源路径隔离核验通过，待同版注册 | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/candidate) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/disposition.tsv) · [首批说明](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/写作组首批.md) · [冻结清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/writing-r1-frozen-manifest.json) · [设计 r2](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/design-r2-project/design-r2-project-frozen-manifest.json) · [六项整合派工](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/runtime-gaps-draft.5339EbxR/engineering-integration/dispatch.json) · [工程整合回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/runtime-integration-r1/receipts/integration.json) · [本轮领取](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0256.9nt82c_t/engineering-skills-claimed.json) · [写作 r2 与 Teach](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0256.9nt82c_t/writing-project/receipt.json) · [40 源路径差分](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0815.79omyhdp/engineering-path-delta.tsv) · [两小包回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0815.79omyhdp/engineering-supplements/receipt.json) · [21 路径逐项覆盖](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0935.uwpjl05p/path-coverage.tsv) · [四组领取与回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0935.uwpjl05p/group-status.json) |
| 文档、agents、自动化与插件元数据 | 38 | Benny 静态稿 v2 列入首批 | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/candidate) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/disposition.tsv) · [v1 独立复核](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/receipts/independent-review.json) · [v2 冻结回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/receipts/candidate-frozen-v2.json) · [合并审阅草案](../../../tmp/pstack-grouped-20261205.11ij4iz0/review-cohort-final-75cgd3lh/brief.md) · [v2 回核通过](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/receipts/independent-review-v2.json) |

已登记全部 554 条逐路径处置。已记录路径的候选成熟度随各组证据更新。首批执行位置、旧批收口和恢复顺序见[续跑检查点](../../../tmp/pstack-grouped-20261205.11ij4iz0/continuation.md)。组级变化由 [摘要脚本](../../../tmp/pstack-grouped-20261205.11ij4iz0/summarize.py) 读取。

正式候选 SKILL.md 启用项目级安装。跨组修改同一 registry 时先合成、验证并冻结同一版本，再发一次确认。[当前 registry 重叠核对](../../../tmp/pstack-grouped-20261205.11ij4iz0/shared-registry-preflight.json)

Feitato 迁入 Skill 统一放在 `skills/feitato/`，使用 `feitato-*` 短名。24 个 `principle-*` 保留当前精确 ID。首批的正式工作区差异包含既有路径的移动，待用户审阅。后续组复用命名规则，按正式 registry 的实际入库版本接续。

Workbench 实测 22 项通过，覆盖精确选择、近名与未知拒绝、旧载荷一致、项目安装及用户级排除、生成副本忽略。Teach 在同版隔离装配原生读取冻结 Unslop。Model the Domain 仅收窄总入口一处，四个原生对照通过。另有总入口同文件修订时，先合成并复验实际整文件，再以该版交审。 [消费者回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0415.t_4dqfqc/consumer/receipt.json)

工程组 40 个源路径中，10 个有既有冻结对应，7 个已补隔离候选，余下 21 个已完成四组隔离核验，2 个有据排除。Maintain Verification 已从同版 Create 的 Notes 功能地图冷启动，失效搜索经过定向维护后通过。形式验证、本机 UI、工程与 TypeScript、导航与回顾、工作方式和上下文均保留实际证据。正式 registry 待首批提交后读回基线，TypeScript 与 Ketchup 的消费者联动另走同版核准。Cursor webhook/密钥入口、Claude 行为登录、真实无人值守和多席、桌面内嵌视频、正式私有历史与角色配置联测按各组回执恢复。

08:15 和 09:35 六包已在隔离区增量装配，20 个项目级入口并入 69 项 registry。17 项 Workbench 检查及 TypeScript、Ketchup、Model the Domain 三处消费者原生验证均通过。六个图标转为同字节相对链接。Bugbot 同根合成单列。此段记录改名前的验证证据。后续发布以首批短名版正式 registry 重新绑定。 [批次范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-1055.wfqukqry/batch-scope.md) · [汇总回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-1055.wfqukqry/incremental-receipt.json)

### 收件要求

逐路径填写迁移、等价承接或有据不入库。保留固定来源、许可和实际运行依赖。整份候选按路径和 SHA-256 冻结，同版批准后提交。组内未核路径保持待核。

```json pstack-review-window
{
  "batch": "pstack-grouped-20261205.11ij4iz0",
  "files": {
    "groups/engineering-skills": {
      "sha256": "87b26c55085ee6f090648b51158bef0d9cf0d53def99a8ac1ed3ab03c434eb70",
      "status": "claimed"
    },
    "groups/feiteto-runtime": {
      "sha256": "f9467ce4c2e2e908736ef26adac00ae30ab99b589df930a461a1307727be7fce",
      "status": "review_ready"
    },
    "groups/plugin-docs": {
      "sha256": "f9467ce4c2e2e908736ef26adac00ae30ab99b589df930a461a1307727be7fce",
      "status": "review_ready"
    },
    "groups/principles-benchmark": {
      "sha256": "c592363154ab7dff4688a7e94ffb40be6ed873e3d48365d90de59a9d5bf6ee06",
      "status": "claimed"
    },
    "groups/statechart": {
      "sha256": "f9467ce4c2e2e908736ef26adac00ae30ab99b589df930a461a1307727be7fce",
      "status": "review_ready"
    }
  },
  "limit": 50,
  "paused": false
}
```
