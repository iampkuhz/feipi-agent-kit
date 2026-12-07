# Pstack 全树迁移分组台账

固定上游 `41e400932eca14f289e7db717a70455256b6d388`，Git 跟踪路径 **554**，无 `.sql` 文件。全路径按 Git 对象盘点，处置结论随各组证据回填。 [固定上游](upstream.md) · [路径台账](pstack-path-inventory.tsv) · [批次输入](../../../tmp/pstack-grouped-20261205.11ij4iz0/batch.json)

前四批分别在 `668b3d9`、`ce3861f`、`158bc45` 和 `4497fe4` 入库。第六批控制入口及 Playwright MCP 在 `f40ae60` 入库。原统一审阅中第五至七批的 watcher 和 Playbook 改动随后随 Feitato v5 在 `9f1ccae` 入库。 [原统一审阅](pstack-unified-review.md) · [Feitato 入口](../../../skills/feitato/feitato-mode/SKILL.md) · [Statechart 入口](../../../skills/feitato/feitato-statechart/SKILL.md) · [注册表](../../../skills/registry.yaml)

历史架构工作树按多个基线保留了重复候选，并与后来发布的 Feitato v5 重叠。回收时沿现行主干合入有独立价值的差异。审阅台账锁及第三方声明发布修复见 `f307b41`，行为核验、会话接续与架构审阅记录见 `a2093dc`。Watcher 的 GraphQL 回退补齐分页期间对初始 PR head 的绑定。 [架构审阅记录](codex-architecture/README.md) · [剩余场景验收](skill-migration-followups.md)

Grok 专用操作界面已按用户指令从工作区撤下。固定上游仍为 554 条，当前 541 条有正式落点，13 条有据排除。

## 首批已确认的三项交付

本批交付两个项目级 Skill 和一份静态资料。只需核下面三项的用途、摆放和启用范围。已核的脚本、样例、执行位和测试夹具随各组入库。

| 交付项 | 本次怎么做、放在哪里 | 特殊处理与后续事项 | 请确认 |
| --- | --- | --- | --- |
| **Feitato Mode** | 把原工程协作 Skill 的 30 个文件移入 `skills/feitato/feitato-mode/`，调用改成 `$feitato-mode`。在包内补齐 PR watcher、Worktree 审计以及测试。 [正式入口](../../../skills/feitato/feitato-mode/SKILL.md) | 仅项目级安装，需显式启用。PR 首查只读，Worktree 审计只给建议，实际清理按原授权流程。真实 GitHub 回读、任务唤醒和待接入的后续 Skill 单列验收。 | 是否接受用这个短名取代原入口，把两项运行脚本随模式交付。 |
| **Statechart** | 新增 `skills/feitato/feitato-statechart/`。输入 TLA+ 模型，输出 Mermaid 状态图和规则报告。 [正式入口](../../../skills/feitato/feitato-statechart/SKILL.md) · [计数器报告](../../../skills/feitato/feitato-statechart/tests/upstream/corpus/Counter/report.md) | 仅项目级安装，需显式启用。默认检查本地 Java 和 TLC，缺依赖时报出缺项；联网安装须有授权。378 个测试文件留在 Git，安装时过滤。macOS 与 Linux 均已验证原生 TLC 和进程清理。 | 是否接受它作为独立的状态模型验证 Skill，以及目前的安装与依赖边界。 |
| **Benny 参考包** | 19 个路径放在 `docs/maintenance/pstack/reference-pack/`，含指南、宿主说明和 Benny 配置与对接模板。 [资料入口](reference-pack/README.md) · [Benny 对接规则](reference-pack/benny/handoff.md) | 配置保持 `review_only`。对接规则限定谁能分流、何时停止重复修复、谁能外发。Slack、工单连接器、调度及真实 UI 待项目接通后验收。 | 是否接受本批先收录文档和模板，等有实际使用场景时再单独确认启用。 |

配套 diff 更新 registry、Workbench 的短名识别，以及迁移 Skill 的 IDE 交审流程。它们支撑本批使用和审阅，不新增第三个可调用 Skill。原则、写作、Benchmark 和其他工程 Skill 另批列出用途、落点及未决项后交审。

上述三项及配套改动已获一次确认，正式提交为 `668b3d9`。

## 图片、元数据与孤立文件

- Guide 移除 6 张插图及其 Markdown 引用。参考包的上游 Logo 一并移除。两个首批 Skill 移除自定义 PNG 及 Codex 字段，使用客户端默认图标。
- 删掉 `reference-pack/upstream-metadata.json` 和该目录重复的 `LICENSE`。固定上游版本留在参考包首页。自 `47c7b2e` 起，许可集中在[仓库根第三方声明](../../../THIRD-PARTY-NOTICES)，项目安装时随 Skill 分发。
- `feitato-mode` 审核了原有 54 个文件。撤下 `assets/engineering-feiteto-mode.png` 后，剩余 53 项均有入口、调用、测试发现规则或分发用途，未发现其他孤立文件。`*.test.ts` 和 `types.compile.ts` 分别由 Bun 与 TypeScript 实际加载。[包内引用核查](../../../skills/feitato/feitato-mode/maintenance/README.md#包内引用核查)

## 第二批已确认的交付

本批当时新增 55 个项目级 Skill，保留 24 个既有原则 ID。登记后共 69 个入口。原则与 TypeScript 实践现由 Feitato Mode 的[原则索引](../../../skills/feitato/feitato-mode/SKILL.md#原则索引)承载。用户已确认下列交付及四处 Feitato 调用联动。表中列出的真实启用、外发与网络权限仍按实际任务确认。

先读[逐文件翻译对照](feitato-translation-review.md)，看英文原件、旧译与本次版本的篇幅变化、移出内容和核心问题。

全部随包静态 PNG/JPG 和对应 Codex 自定义图标已清理，客户端使用默认图标。独立上游包保留必要 MIT 许可，保留本仓校验必需的宿主元数据。全量布局、开发资料过滤、项目安装已核验。本地 Markdown 链接检查没有发现死链。

按需维护术语表。55 份中删去 27 份只重复名称或调用 ID 的表，8 份仅含共用术语的表归并到总表，保留 20 份专有术语表。治理回归 20/20、批次测试入口和严格治理校验各 55/55、全仓布局与隔离安装 69 个入口均通过。 [术语规则](../../../skills/agent/skills/feipi-skill-govern/references/development-layout.md#maintenance) · [仓库术语表](../../../rules/global/terminology.md)

四处既有 Feitato 文件只调整已验证的句段。总入口将数据形状触发收窄到跨文件重复假定，Autopilot Full 两处接入文本回顾，Bug Fix 和 Investigation 采用 Why 的正式短名，Bug Fix 同时接入 TDD 的正式短名。Bugbot 同根修订仍在独立审阅范围。

正式宿主验收按实际用例恢复，所需前置见[收尾待办](skill-migration-followups.md)。Grok 专用 Skill 已按用户决定撤下，固定上游路径及原发布记录留在台账中。

### 原则与 Benchmark

| 正式落点 | 处理 | 特殊要求与后续条件 | 用户决定 |
| --- | --- | --- | --- |
| [feitato-verify-benchmarks](../../../skills/feitato/feitato-verify-benchmarks/SKILL.md) | 测前核目标、实际负载和 harness。报告前核瓶颈、错误、完成量与公平性。 | 可比性不足时停在采信前。 | 只有用户明确要粗估才用单次例外。真实目标需访问许可。 |
| [principle-attack-the-premise](../../../skills/feitato/feitato-mode/references/principles/attack-the-premise.md) | 写下多次失败共用的一个前提，并实跑可区分的观察。 | 两种或更多修法过不了同一门禁才命中。 | 无单独选择。 |
| [principle-boundary-discipline](../../../skills/feitato/feitato-mode/references/principles/boundary-discipline.md) | 在跨入系统时解析为领域类型，内部用已验证的类型。 | 公共接口不泄露框架类型。 | 无单独选择。 |
| [principle-build-the-lever](../../../skills/feitato/feitato-mode/references/principles/build-the-lever.md) | 先手做首项，在同一项重跑最小工具并核结果。 | 批跑前确认安全可重跑。两处显然小改可手做。 | 并行或跨会话提交按实际授权。 |
| [principle-encode-lessons-in-structure](../../../skills/feitato/feitato-mode/references/principles/encode-lessons-in-structure.md) | 重复错误优先在结构、脚本或校验中拦住。 | 只能靠判断的说明需放在读者会经过的位置并举失败例。 | 无单独选择。 |
| [principle-exhaust-the-design-space](../../../skills/feitato/feitato-mode/references/principles/exhaust-the-design-space.md) | 无仓内先例时，制作两至三个原型，同题并列比较。 | 以当前仓先例区分何时要竞案。 | 实际方案选择沿任务授权。 |
| [principle-experience-first](../../../skills/feitato/feitato-mode/references/principles/experience-first.md) | 先做可弃原型，验核心流程、反馈、错误态和调用体验。 | 终端用户、调用者和维护者都是使用者。 | 涉及产品取舍时按原需求约束。 |
| [principle-explain-the-number](../../../skills/feitato/feitato-mode/references/principles/explain-the-number.md) | 先定会改变决策的数字，再经 Benchmark 核性能证据。 | 纯文字 Eval 只核完成、复现及相关性。 | 含性能数字时按实际目标权限办理。 |
| [principle-fix-root-causes](../../../skills/feitato/feitato-mode/references/principles/fix-root-causes.md) | 复现并追到第一个错误决定，核共同模式。 | 合法状态修首次误处理。非法状态追其生产者。 | 无单独选择。 |
| [principle-foundational-thinking](../../../skills/feitato/feitato-mode/references/principles/foundational-thinking.md) | 列全访问路径，以主要路径定结构，先搭共用验证。 | 共享写入先检查实际并发影响。 | 无单独选择。 |
| [principle-guard-the-context-window](../../../skills/feitato/feitato-mode/references/principles/guard-the-context-window.md) | 分派或缩小大型取证，保护当前会话的上下文。 | 小型、局部材料按需读。 | 分派按真实能力和授权。 |
| [principle-laziness-protocol](../../../skills/feitato/feitato-mode/references/principles/laziness-protocol.md) | 先删重复和额外抽象，再用最小 diff 解决现有约束。 | 抽象、层级或信号须承担当前职责。 | 无单独选择。 |
| [principle-make-operations-idempotent](../../../skills/feitato/feitato-mode/references/principles/make-operations-idempotent.md) | 按实物对账，只补差异，测试重复执行和中断接续。 | 只有有证据的失效残留可清。 | 操作权限沿实际任务。 |
| [principle-migrate-callers-then-delete-legacy-apis](../../../skills/feitato/feitato-mode/references/principles/migrate-callers-then-delete-legacy-apis.md) | 在内部分支同批迁全已知调用者并删旧 API。 | 外部消费者或不能协调变更时保留所需兼容。 | 是否允许协同变更沿项目约束。 |
| [principle-minimize-reader-load](../../../skills/feitato/feitato-mode/references/principles/minimize-reader-load.md) | 内联纯转发，收紧可变状态并显式命名不变量。 | 真实语义转换边界保留。 | 无单独选择。 |
| [principle-model-the-domain](../../../skills/feitato/feitato-mode/references/principles/model-the-domain.md) | 用数据形状表达状态、分支与跨文件假设。 | 两份同字节样例证实纯局部可跳过。 | Feitato 总入口的第 91 行另随工程侧同版覆盖审阅。 |
| [principle-never-block-on-the-human](../../../skills/feitato/feitato-mode/references/principles/never-block-on-the-human.md) | 获准的可逆小决定直接做，留证供异步回看。 | 权限边界不因可逆工作而扩大。 | 产品方向和未获准的不可逆动作仍由用户决定。 |
| [principle-outcome-oriented-execution](../../../skills/feitato/feitato-mode/references/principles/outcome-oriented-execution.md) | 按阶段可验收终态计划，保留逐段检查并最终全验。 | 临时失效需事先明确边界与回退。 | 只有任务允许时使用临时失效窗口。 |
| [principle-prove-it-works](../../../skills/feitato/feitato-mode/references/principles/prove-it-works.md) | 用真实产物、合适操作面和可重跑证据验完成。 | 观察点不对或证据无定论时保留停点。 | 真实宿主测试沿相应授权。 |
| [principle-redesign-from-first-principles](../../../skills/feitato/feitato-mode/references/principles/redesign-from-first-principles.md) | 从实际新约束重推受影响设计，并同步类型与文档。 | 整体设计核清后分段交付。 | 架构取舍沿任务授权。 |
| [principle-separate-before-serializing-shared-state](../../../skills/feitato/feitato-mode/references/principles/separate-before-serializing-shared-state.md) | 独立事实拆写目标，读取时汇总。 | 只有确有共享不变量时才加锁或单写入者。 | 无单独选择。 |
| [principle-sequence-verifiable-units](../../../skills/feitato/feitato-mode/references/principles/sequence-verifiable-units.md) | 从已知状态逐项改变和验证，再到下一项。 | 批量工具也不能跳过逐项验证。 | Git 操作沿实际授权。 |
| [principle-subtract-before-you-add](../../../skills/feitato/feitato-mode/references/principles/subtract-before-you-add.md) | 清理重复结构、规则和文档，按真实消费保留必要功能。 | 仍保留规约要求的边界校验。 | 无单独选择。 |
| [principle-test-behavior-not-implementation](../../../skills/feitato/feitato-mode/references/principles/test-behavior-not-implementation.md) | 用公开接口验证行为，并用缺失/重复效果检查断言。 | 只变内部实现时不用私有调用次序作门禁。 | 无单独选择。 |
| [principle-type-system-discipline](../../../skills/feitato/feitato-mode/references/principles/type-system-discipline.md) | 用类型排除无效形状，TypeScript 走精确 provider。 | 按现行原则索引读 [TypeScript 实践](../../../skills/feitato/feitato-mode/references/typescript-practices.md)，沿用已读原则。 | TS provider 由工程组同版纳入。 |

### 工程与验证

| 正式落点 | 处理 | 特殊要求与后续条件 | 用户决定 |
| --- | --- | --- | --- |
| [feitato-apply-typescript-practices](../../../skills/feitato/feitato-mode/references/typescript-practices.md) | 读或改 .ts、.tsx 时应用 TypeScript 的类型建模、数据边界、控制流、测试和日志规则。 | 构建器、边界解析和类型收窄沿实际编译证据。 | 接受与 Type System Discipline 同批接通。 |
| [feitato-assess-blast-radius](../../../skills/feitato/feitato-assess-blast-radius/SKILL.md) | 发版前从源码和调用关系查改动会波及哪些间接消费者，并实跑证明放行所依赖的一两条事实。 | 沿源码及实际调用证明范围，只读为默认。 | 用户决定发版与风险接受。 |
| [feitato-challenge-design-changes](../../../skills/feitato/feitato-challenge-design-changes/SKILL.md) | 质疑代码改动或设计，独立寻找能在真实代码或原型上复跑的反证。交证据和取舍，停在报告。 | 只保留可复跑反证，缺证项不得当作结论。 | 用户决定有实质取舍的设计。 |
| [feitato-compare-candidates](../../../skills/feitato/feitato-compare-candidates/SKILL.md) | 适用于单次尝试容易固化错误形态的复杂任务。让独立候选完成同一任务，经独立交叉评审择基、合成与验证。用 $feitato-compare-candidates 显式启用。 | 独立工作区和评审均需实际宿主支持。 | 用户可限定并发、预算和是否接受合成。 |
| [feitato-coordinate-parallel-work](../../../skills/feitato/feitato-coordinate-parallel-work/SKILL.md) | 分派多个并行执行者，收齐独立验证并交一份汇总。适用于分片覆盖、同题竞案、批量验收和并行探索。 | 按任务范围分派并收回短证据，权限与工作区独立。 | 用户按任务授权执行和跨工作区写入。 |
| [feitato-create-formal-verification-skill](../../../skills/feitato/feitato-create-formal-verification-skill/SKILL.md) | 为并发、重试、状态机或代码不变量创建项目级形式验证 Skill，选择实际工具，交可复跑的检查、覆盖边界和反例。 | 用本地 TLC 和故障对照核模型，声明未覆盖风险。 | 用户决定验证目标和正式工具许可。 |
| [feitato-create-verification-skill](../../../skills/feitato/feitato-create-verification-skill/SKILL.md) | 为缺少可重复验收入口的项目生成本地验证 Skill。沿实际 UI、CLI、TUI、API 或库入口执行可观察用例，并留下可维护的功能地图。 | 样例含创建、搜索和按 ID 回读。生成后的运行证据留在目标项目。 | 用户决定生成位置及真实外部操作。 |
| [feitato-design-code-structure](../../../skills/feitato/feitato-design-code-structure/SKILL.md) | 为直接编码容易定错结构的工程改动梳理类型、签名和模块边界，实施中跟进。用户要求做架构设计时适用。用 $feitato-design-code-structure 显式启用。 | 按实际结构与调用契约选形态，大设计可转竞案。 | 用户决定需要打破既有契约的改版。 |
| [feitato-explain-code-flow](../../../skills/feitato/feitato-explain-code-flow/SKILL.md) | 解释代码运行、改动前的走读、归属或分层问题时，交出读者可用的架构和运行路径。问历史动机时查设计来源。 | 从实际入口向下追踪。读写或设计变更另按任务授权。 | 无额外启用选择。 |
| [feitato-maintain-formal-verification-skill](../../../skills/feitato/feitato-maintain-formal-verification-skill/SKILL.md) | 追查被验证代码自同步提交以来的变化，复跑并更新形式验证，区分模型漂移、实际缺陷和未覆盖范围。 | 按真实提交差异更新模型并复跑，区分代码缺陷与模型漂移。 | 用户决定正式回写和外部 PR。 |
| [feitato-maintain-verification-skill](../../../skills/feitato/feitato-maintain-verification-skill/SKILL.md) | 代码变化或定期审计时，核对项目验收 Skill、功能地图和真实操作路径，定位已证实的维护差异、产品问题或覆盖缺项。 | 复用 Create 的功能地图，只重跑受影响用例。 | 用户决定真实设备、数据或外部 PR 操作。 |
| [feitato-prevent-recurring-mistakes](../../../skills/feitato/feitato-prevent-recurring-mistakes/SKILL.md) | 从仓库历史识别重复的 Agent 错误，并在授权内优先用架构、类型、lint、测试解决，文档只留判断项。用真实旧错反证。 | 旧例须实际失败，新约束须能阻止复发。 | 用户决定接受对仓库规则或代码结构的修改。 |
| [feitato-review-code-comments](../../../skills/feitato/feitato-review-code-comments/SKILL.md) | 委派独立审阅者核对限定差异里的注释，处理已接受的结构问题，为确认存在的约束给出可执行的承载方案。 | 独立评审按限定差异，修复须保留例外。 | 用户决定可写范围以及是否采用修订。 |
| [feitato-run-complex-workflow](../../../skills/feitato/feitato-run-complex-workflow/SKILL.md) | 为大型迁移、跨领域改动或无人值守任务设计可审计的工作流。没有合适的窄路线时使用，先交计划，再按授权逐项验证。 | 先交可复核计划。缺实际唤醒或停止能力时保留有界停点。 | 用户决定是否执行计划或进入无人值守。 |
| [feitato-teach-code](../../../skills/feitato/feitato-teach-code/SKILL.md) | 用户想真正弄清某项改动或子系统时，分别核运行路径和设计动机，再用通俗的语言讲清。 | 工程路径和设计来源合并，校订调用依赖实际写作入口。 | 无额外启用选择。 |
| [feitato-trace-design-rationale](../../../skills/feitato/feitato-trace-design-rationale/SKILL.md) | 查设计取舍、行为更改、回归、复盘或实测阈值时，从提交和 PR 讨论还原决策。 | 优先回读 Git 实际来源。缺讨论或权限时明示边界。 | 用户决定外部会话及受限 PR 的访问权限。 |
| [feitato-verify-bug-fix-with-tdd](../../../skills/feitato/feitato-verify-bug-fix-with-tdd/SKILL.md) | 用户明确要 TDD、失败测试或回归测试，或缺陷已有明确低成本的本地验证路径时，先跑出预期失败，再修复并复验。昂贵或不明确时用最近的可执行检查。 | 可负担时核旧版失败、修订通过，昂贵路径保留原复现。 | 接受与 Bug Fix 的精确新 ID 同批接通。 |

### 工作方式与会话

| 正式落点 | 处理 | 特殊要求与后续条件 | 用户决定 |
| --- | --- | --- | --- |
| [feitato-capture-working-style](../../../skills/feitato/feitato-capture-working-style/SKILL.md) | 保留稳定偏好与两道写入门槛 | 按上次修改后的两片证据归纳稳定规则并保留既有条款。一次性颜色留出 | 用户决定正式目标及同版内容。需落临时草稿也先有请求 |
| [feitato-configure-role-models](../../../skills/feitato/feitato-configure-role-models/SKILL.md) | 保留实际可用模型、同家族回退及确认 | 说明离线目录不足以确认账号资格。合成目标 high，落入实有的同家族 medium | 用户决定宿主、已核生效表与实际写入位置 |
| [feitato-navigate-feitato](../../../skills/feitato/feitato-navigate-feitato/SKILL.md) | 保留已装、候选、缺工具三路 | 解释已装 Feitato→Babysit check。给一条可发送的提示 | 用户决定发送哪项执行请求。可用宿主缺项另办 |
| [feitato-recall-work-context](../../../skills/feitato/feitato-recall-work-context/SKILL.md) | 保留跨近期历史与当前回查 | 只查范围内历史与共享记录，保留 #17 回滚并纠正 #18 状态。各给定位 | 用户决定真实历史与共享记录读取范围 |
| [feitato-recap-session](../../../skills/feitato/feitato-recap-session/SKILL.md) | 保留最近本人消息锚点和旧待决 | 以最后本人消息为锚点，列筛选结果并保留旧待决发布选择 | 用户只决自己的发布选项，不新增人工程序 |
| [feitato-recap-session-video](../../../skills/feitato/feitato-recap-session-video/SKILL.md) | 用文本回顾取源，保留临时视频唯一写入例外 | 从视频请求前最近本人消息取材，不沿用旧文字锚点 | 用户决定允许的仓外产物位置和待决事项，实际播放另验 |
| [feitato-record-task-progress](../../../skills/feitato/feitato-record-task-progress/SKILL.md) | 保留通用脚本、模板、追加与接续语义 | 沿 Hillclimb 九列，必要时先加 start 并保持旧行。通用新六列表由真实脚本写 | 用户决定确需公开台账或授权其他供应商读轨迹时的范围 |
| [feitato-reflect-session](../../../skills/feitato/feitato-reflect-session/SKILL.md) | 保留采纳、拒绝、待办与副本审批 | 把新回读义务、拒绝的已覆盖规则和可自动化待办分别列出。给真实拟议副本 | 用户决定同版修改和目标副本 |
| [feitato-reframe-problem](../../../skills/feitato/feitato-reframe-problem/SKILL.md) | 保留独立术语、相邻领域与可核来源 | 区分重复建任务/同任务重复执行和持久化/读错版本，给可区分信号 | 缺来源时用户可补真实材料，不要求确认措辞 |
| [feitato-remove-ai-patterns](../../../skills/feitato/feitato-remove-ai-patterns/SKILL.md) | 保留固定规则号和真实事实 | 保留 cache 和 2 reports。以实际动词写、删除没有事实的 showcasing 片段 | 通常无额外决定，用户给语气或信息约束时沿用 |
| [feitato-review-technical-docs](../../../skills/feitato/feitato-review-technical-docs/SKILL.md) | 保留技术文档分流与具体复核 | 教程给各步可见结果。PR 正文精要并对日志链接、计数给复生方法 | 用户决定何种文档用途和哪些专有证据可公开 |
| [feitato-sharpen-task](../../../skills/feitato/feitato-sharpen-task/SKILL.md) | 保留同范围深化和可逆证据 | 重写提示，要求原始输入、持久化记录、可逆原型及独立判据 | 用户决定实验不能裁决的产品或偏好取舍 |

第二批按 IDE 暂存差异整体获批，批准摘要为 `56ade5e24b207b041c387ac2d3524770b3a574055dd89e0ce39e6978a8a59cb1`。提交 `ce3861f` 的 Git 树与该版暂存树一致，共 384 条变更。

## 第三批收口范围

以第二批已同步提交为基线。原总控续跑时先对固定上游 554 条路径核实际落点和排除证据，再核 Feitato 正式调用与待接通项。优先处理写作入口旧 ID、Recall 提前返回的验证边界、Guard 的同版短案证据，以及独立记录的 Bugbot 正反选路。当地可运行的验证先做，确需正式宿主或授权的条件单列。需要改正式文件时，按实际差异整理下一批逐文件对照，一次集中交审。 [逐文件对照](feitato-translation-review.md) · [收尾待办](skill-migration-followups.md)

第三批先按 `557044f` 核完固定来源。并行维护期间 HEAD 更新为 `e8cfcd8`，已复核四个主入口、附属 eval、逐路径表和 registry 的实际基线字节一致。Git 树逐条核对 **554 路径**，426 条字节和模式一致，116 条有正式适配落点，12 条有据排除。57 份已发布 Skill 的随包许可与固定 MIT 同字节。许可证归并另有独立工作区差异。 [正式路径核对](pstack-path-inventory.tsv)

### 第三批逐文件对照

| 交付项与正式落点 | 实际差异与验证 | 特殊要求及需要确认 |
| --- | --- | --- |
| [Feitato 总入口](../../../skills/feitato/feitato-mode/SKILL.md#L65) | L65 换成写作提供方的精确短 ID，并限定 Bugbot 只能在已确认来源及规范路径时读取。原生实测技术稿读两入口，普通答复只读去冗，路径误指近名时停止，人工评审不读专项。 | 确认采用精确选路和错路径停点。实测走本地证据和建议，真实 forge 裁决依宿主与授权。 |
| [Investigation](../../../skills/feitato/feitato-mode/playbooks/investigation.md#L9) | L9 改用正式去冗入口。实际从调查分支读到该入口，遵守只读范围。 | 确认 Investigation 随总入口同批切换。 |
| [Recall](../../../skills/feitato/feitato-recall-work-context/SKILL.md#L12) 与[评估用例](../../../skills/feitato/feitato-recall-work-context/evals/cases.json) | 明确完整简报可跳过深挖历史，仍要核获准的当前来源。相同过期输入下正式版与候选均回查 Git 和工单，未复现早退。候选保留授权历史回放并补一条反例。 | 确认保留更明确的核查边界。真实私密历史和 forge 仍需目标环境及授权。 |
| [Guard](../../../skills/feitato/feitato-mode/references/principles/guard-the-context-window.md) | 正式 173 与旧案 167 Token 仅相差项目级安装字段，正文含标题均为 101 Token。官方注册器接受现版、拒绝短案。同宿主实派只读角色时均只回查两行，缺角色、授权或 Worker 首读权限时均在相应依赖动作前停住。 | 保留现版字节，确认同输入复验证据即可。 |
| [发布后收尾待办](skill-migration-followups.md) | 已核 17 份 Playbook、两份 Reference、watcher、Guard/Proof 的实际项目分发。第三批合成版通过 69 项布局及分发校验，Feitato 包内入口和 Recall 现有测试通过。 | 仍按目标宿主能力核真实控制、PR 唤醒、队列与其余分支。已验证的分发结论可复用。 |

### 受影响的提交路线

`$feipi-engineering-clean-code-diff` 在 Kit 的正式 registry 和本项目实际副本均缺。上游同提交的 `cursor-team-kit/deslop` 位于本轮 554 路径之外。

- [Feitato 总入口](../../../skills/feitato/feitato-mode/SKILL.md#L65) 停在提交前。
- [Opening a PR](../../../skills/feitato/feitato-mode/playbooks/opening-a-pr.md#L5) 可交本地稿，停在提交前清理。
- [Autopilot Full](../../../skills/feitato/feitato-mode/playbooks/autopilot-full.md#L8) 停在 code-ready 前。

第三批记录该缺项及三个停点。第四批把差异清理接到包内按需参考，见下节。`control-ui` 和 `control-cli` 继续依各自目标宿主实际入口核验。

第三批按 IDE 中的 7 个暂存文件整体获批，批准摘要 `482134a088d9991c243c8a4b53ee7c3c2083b919278df74409a0a21d63ffca55`。提交 `158bc45` 与获批暂存树相同，已验证远端同步。许可证归并独立发布于 `47c7b2e`。

## 第四批差异清理已发布

提交与 code-ready 前读 Feitato 包内规则，核本候选相对目标 base 的差异。清理遵守本轮文件及写入授权。仅备稿时不触发。原差异清理要求来自同一固定提交的 [Cursor Team Kit Deslop](https://github.com/cursor/plugins/blob/41e400932eca14f289e7db717a70455256b6d388/cursor-team-kit/skills/deslop/SKILL.md)。

| 正式文件 | 原文 → 已发布 → 本次 Token | 本次改动 |
| --- | ---: | --- |
| [清理本次代码差异](../../../skills/feitato/feitato-mode/references/clean-code-diff.md) | 152 → — → 255 | 包内承接五类检查和最小修订，核定候选与 base，分清他人改动，保留必要保护。依赖父 PR 时按已核定父分支计算候选差异。 |
| [Feitato 总入口](../../../skills/feitato/feitato-mode/SKILL.md#L65) | 2,618 → 4,227 → 4,230 | 普通提交前从已加载的 Skill 根读新参考。 |
| [Opening a PR](../../../skills/feitato/feitato-mode/playbooks/opening-a-pr.md#L5) | 203 → 461 → 469 | 在整理改动阶段读新参考，保留仅备稿直接交稿的分支。 |
| [Autopilot Full](../../../skills/feitato/feitato-mode/playbooks/autopilot-full.md#L8) | 1,565 → 1,287 → 1,299 | owner 在报告 code-ready 前读清理规约，后续注释审查和自验顺序沿原路线。 |

全文按 tiktoken 0.12.0 的 o200k_base 计量。本次三个既有调用文件合计新增 23 Token。包内参考相对上游增写主要用于约束候选范围、父分支 base、权限和失败停点。339 Token 长案同输入对照后收拢至 255 Token，最终版补验父分支范围。

同一项目安装候选在本地 Codex 夹具实测。普通提交前查得复述注释和绕过类型检查的强转，保留必要边界校验，缺写权限时停在提交前。仅备 PR 稿时跳过清理；获准清理时只修候选文件，实跑校验并保持他人编辑、HEAD 和暂存区。依赖父 PR 时以父分支为 base，排除父 PR 自身改动。Autopilot Full 的未清理候选停在 code-ready 前。本批测试使用本地夹具，真实 PR 写入与唤醒仍由实际宿主、授权和测试目标确定。

本批包含上述 4 个运行文件，以及版本、变更记录和本台账。7 个 IDE 暂存文件已整体批准，摘要 `73dd76ce1b6652fe61cde5a66c79380124cf00c1eb94153097d8b492af9d5414`，以 `4497fe4` 发布并同步。

## 第五至七批统一交审

| 批次 | 范围 | 当前状态 |
| --- | --- | --- |
| 第五批 | Watcher 的当前 head、陈旧 base 和 PR 就绪判断 | 旧绿、换 head、陈旧 base 与正常对照已在隔离 forge 复验。 |
| 第六批 | 两个控制 Skill、项目安装与十处 Feitato 调用 | Chromium、真实 PTY 与按项目分发已核验。 |
| 第七批 | PR 跨轮恢复及已注册叶入口的路由对齐 | 真实 Codex CLI 手动接续、固定队列和实际合入分支已核验。 |

用户要求所有剩余改动完成后一次确认，本轮统一交审。窗口按这次实际暂存范围记录，同版确认前停止新增派工。 [Git 差异审阅说明与篇幅对照](pstack-unified-review.md) · [真实环境待验](skill-migration-followups.md)

## 正式工作区的独立增量

| 交付 | 实际落点与核验 |
| --- | --- |
| 宿主专属审查清理 | [代码审查入口](../../../skills/feitato/feitato-mode/references/code-review.md)默认走 Codex 原生审查。[Watcher](../../../skills/feitato/feitato-mode/scripts/watch-pr/watch-pr)只读取评审线程状态和位置。当前 head、必需检查和审批继续由仓库门禁裁定。59 项 Watcher 测试通过。 |
| 跨项目安装及规约审阅 | [Workbench 手册](../../workbench.md)、[安装器](../../../scripts/workbench/feitato.py)、[项目角色](../../../templates/agent/roles/)和[规约审阅 Skill](../../../skills/feitato/feitato-review-instructions/SKILL.md)在正式工作区。安装命令装整套 Skill 和两个角色并打印初始化提示词。项目规约由用户在目标仓的新 Codex 会话中单独初始化和验证。 |

这两组增量用限定路径的工作区 Git diff 审阅。第五至七批按原暂存差异审阅。

## 首批发布后实测

- **Feitato watcher**。从 `668b3d9` 安装产物对公开上游 `cursor/plugins` 的已合并 PR #1433 运行只读首查，返回 terminal STATUS/0，PR 号、head、base 和状态与 `gh pr view` 一致。Kit 仓库各状态暂无 PR，Kit 自身同会话唤醒和队列生命周期待有真实目标后复验。
- **Statechart**。从 `668b3d9` 正式源码在 macOS 运行 407 项上游测试，全部通过，零跳过。覆盖 TLC corpus、反例、Mermaid 和 Pele，使用 Node 24.22.3、JetBrains OpenJDK 25.0.4.1、TLC 1.7.4。Linux arm64 的补验见收尾待办。

## 分组进度与证据

| 工作组 | 上游路径数 | 本轮状态 | 范围与证据 |
| --- | ---: | --- | --- |
| Feiteto 包内代码与测试 | 41 | 首批移至 `skills/feitato/feitato-mode/` | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/candidate) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/disposition.tsv) · [交审](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/交审说明.md) · [冻结清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/manifest.json) · [元数据派工](../../../tmp/pstack-grouped-20261205.11ij4iz0/feiteto-runtime/metadata-dependency/dispatch.json) · [合并审阅草案](../../../tmp/pstack-grouped-20261205.11ij4iz0/review-cohort-final-75cgd3lh/brief.md) · [同版证据](../../../tmp/pstack-grouped-20261205.11ij4iz0/review-cohort-final-75cgd3lh/integration-recheck.json) |
| 原则与 Benchmark | 25 | 已随第二批注册及入库 `ce3861f` | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/candidate) · [注册缺项](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/evidence/registration-gap.md) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/disposition.tsv) · [分发演练](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/evidence/registry/publication-rehearsal.md) · [21 项交接](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/remaining-draft.a1tHK1XU/handoff.md) · [语义派工](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/remaining-draft.a1tHK1XU/independent-semantic/dispatch.json) · [调用派工](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/remaining-draft.a1tHK1XU/independent-calls/dispatch.json) · [21 项 r2](../../../tmp/pstack-grouped-20261205.11ij4iz0/principles-benchmark/remaining-semantic-r2.tnFQdjn1/handoff.md) · [本轮领取](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0256.9nt82c_t/principles-benchmark-claimed.json) · [优先四项 r3](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0256.9nt82c_t/principles-priority/receipt.json) · [21 项 r2 回签](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0256.9nt82c_t/principles-semantic/receipt.json) |
| Statechart | 410 | 首批移至 `skills/feitato/feitato-statechart/` | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/candidate) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/disposition.tsv) · [冻结清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/candidate-manifest.json) · [冻结清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/candidate-manifest.json) · [独立复核](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/receipts/independent-review.json) · [v2 清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/revisions/v2/candidate-manifest.json) · [v2 独立回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart/receipts/independent-review-v2.json) |
| 独立工程与写作 Skill | 40 | 第二批入库 `ce3861f`。当前 37 条承接，三条有据排除，含已撤下的 Grok 专用 Skill | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/candidate) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/disposition.tsv) · [首批说明](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/写作组首批.md) · [冻结清单](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/writing-r1-frozen-manifest.json) · [设计 r2](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/design-r2-project/design-r2-project-frozen-manifest.json) · [六项整合派工](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/runtime-gaps-draft.5339EbxR/engineering-integration/dispatch.json) · [工程整合回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/engineering-skills/runtime-integration-r1/receipts/integration.json) · [本轮领取](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0256.9nt82c_t/engineering-skills-claimed.json) · [写作 r2 与 Teach](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0256.9nt82c_t/writing-project/receipt.json) · [40 源路径差分](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0815.79omyhdp/engineering-path-delta.tsv) · [两小包回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0815.79omyhdp/engineering-supplements/receipt.json) · [21 路径逐项覆盖](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0935.uwpjl05p/path-coverage.tsv) · [四组领取与回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0935.uwpjl05p/group-status.json) |
| 文档、agents、自动化与插件元数据 | 38 | Benny 静态稿 v2 列入首批 | [领取回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/receipts/claimed.json) · [冻结范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/scope.tsv) · [隔离候选](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/candidate) · [路径处置](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/disposition.tsv) · [v1 独立复核](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/receipts/independent-review.json) · [v2 冻结回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/receipts/candidate-frozen-v2.json) · [合并审阅草案](../../../tmp/pstack-grouped-20261205.11ij4iz0/review-cohort-final-75cgd3lh/brief.md) · [v2 回核通过](../../../tmp/pstack-grouped-20261205.11ij4iz0/plugin-docs/receipts/independent-review-v2.json) |

已登记全部 554 条逐路径处置。已记录路径的候选成熟度随各组证据更新。首批执行位置、旧批收口和恢复顺序见[续跑检查点](../../../tmp/pstack-grouped-20261205.11ij4iz0/continuation.md)。组级变化由 [摘要脚本](../../../tmp/pstack-grouped-20261205.11ij4iz0/summarize.py) 读取。

正式候选 SKILL.md 启用项目级安装。跨组修改同一 registry 时先合成、验证并冻结同一版本，再发一次确认。[当前 registry 重叠核对](../../../tmp/pstack-grouped-20261205.11ij4iz0/shared-registry-preflight.json)

Feitato 迁入 Skill 统一放在 `skills/feitato/`，使用 `feitato-*` 短名。24 个 `principle-*` 保留当前精确 ID。首批提交已包含既有路径移动。后续组复用命名规则，按正式 registry 的实际入库版本接续。

Workbench 实测 22 项通过，覆盖精确选择、近名与未知拒绝、旧载荷一致、项目安装及用户级排除、生成副本忽略。Teach 在同版隔离装配原生读取冻结 Unslop。Model the Domain 仅收窄总入口一处，四个原生对照通过。另有总入口同文件修订时，先合成并复验实际整文件，再以该版交审。 [消费者回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-0415.t_4dqfqc/consumer/receipt.json)

工程组 40 个源路径中，10 个有既有冻结对应，7 个已补隔离候选，余下 21 个已完成四组隔离核验，2 个有据排除。Maintain Verification 已从同版 Create 的 Notes 功能地图冷启动，失效搜索经过定向维护后通过。形式验证、本机 UI、工程与 TypeScript、导航与回顾、工作方式和上下文均保留实际证据。正式 registry 待首批提交后读回基线，TypeScript 与 Ketchup 的消费者联动另走同版核准。需真实环境的验收按[收尾待办](skill-migration-followups.md)恢复。

08:15 和 09:35 六包已在隔离区增量装配，20 个项目级入口并入 69 项 registry。17 项 Workbench 检查及 TypeScript、Ketchup、Model the Domain 三处消费者原生验证均通过。六个图标转为同字节相对链接。Bugbot 同根合成单列。此段记录改名前的验证证据。后续发布以首批短名版正式 registry 重新绑定。 [批次范围](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-1055.wfqukqry/batch-scope.md) · [汇总回执](../../../tmp/pstack-grouped-20261205.11ij4iz0/resume-1055.wfqukqry/incremental-receipt.json)

### 收件要求

逐路径填写迁移、等价承接或有据不入库。保留固定来源、许可和实际运行依赖。整份候选按路径和 SHA-256 冻结，同版批准后提交。组内未核路径保持待核。

```json pstack-review-window
{
  "batch": "pstack-unified-closeout-20261205",
  "limit": 38,
  "paused": false,
  "files": {
    "CHANGELOG.md": {"sha256": "6c752b237dc5c5397c60e086de20af099ddb29bbc8b9b1bf52bc0f17b923cd7d", "status": "review_ready"},
    "README.md": {"sha256": "dac484e2f6397322cbb7cf6969d30b822dc37f384b04cd26f6b4acd68a5da44b", "status": "review_ready"},
    "THIRD-PARTY-NOTICES": {"sha256": "9b83bcab3243dcc22670ec02136569c7f7c3dd7e89880428c2c5b202094996e8", "status": "review_ready"},
    "docs/maintenance/pstack/pstack-path-inventory.tsv": {"sha256": "373c10f59ef415f79106c47a534c00f0922062494e7361a76cb7f49803190a44", "status": "review_ready"},
    "docs/maintenance/pstack/pstack-unified-review.md": {"sha256": "9af9fbfe8d4eedf811a6014e16809a2b98c8e55d5267011d491cca6728993231", "status": "review_ready"},
    "docs/maintenance/pstack/reference-pack/host-capabilities.md": {"sha256": "131dc15d82c6c912ae96bac749da66117c052dc92aa75ff13aeb5d6c5eb50154", "status": "review_ready"},
    "docs/maintenance/pstack/skill-migration-followups.md": {"sha256": "01fddc7edb4d4848dc790b0e67243f7d66143bcc93ce8c625c8acc3d71b9e546", "status": "review_ready"},
    "rules/global/terminology.md": {"sha256": "c130e21084470e24553b770a0494bbd87371c65ef20969f6fb1da531e1fc506f", "status": "review_ready"},
    "skills/feitato/feitato-control-cli/SKILL.md": {"sha256": "7d0ec737535d6c2698682d57ab96beed8ac57d48eda0a249951342158c6dab14", "status": "review_ready"},
    "skills/feitato/feitato-control-cli/agents/openai.yaml": {"sha256": "0be7e5f59c8ad66e0d1432d246ab8c9e9c95635ad7cb7a15165df6dadab9c541", "status": "review_ready"},
    "skills/feitato/feitato-control-cli/evals/cases.json": {"sha256": "f5b576fc3646115fa2ffdeba354ffd866dbb9734784b7b417a4acfc9dcf5a856", "status": "review_ready"},
    "skills/feitato/feitato-control-cli/maintenance/README.md": {"sha256": "1340696230ae3b2dce366d856165df3101f17c9bcad5ff5813e5ecde907eb25b", "status": "review_ready"},
    "skills/feitato/feitato-control-cli/tests/run.sh": {"sha256": "1851c6659c0113e027cc85e32cfc0ac1fc0cc94bd0d2d4c586ab7741d78e2c72", "status": "review_ready"},
    "skills/feitato/feitato-control-ui/SKILL.md": {"sha256": "123ec58923cb9b629bc35944e944addc5baad4ccb87031e30eff038cb8df87df", "status": "review_ready"},
    "skills/feitato/feitato-control-ui/agents/openai.yaml": {"sha256": "1a20dbd4de71a6241815cd4c46ca79251c067d26a97c190a5fd9b1f6d8f4ad24", "status": "review_ready"},
    "skills/feitato/feitato-control-ui/evals/cases.json": {"sha256": "f1e2b3a3408597f3f177b177f0552061bbbc8a473b9a62abed704ff86df93072", "status": "review_ready"},
    "skills/feitato/feitato-control-ui/maintenance/README.md": {"sha256": "57dcc3393d4f40b43e67d241e42de1a54684c90d62d70d8a99e62af98f9cf1fc", "status": "review_ready"},
    "skills/feitato/feitato-control-ui/tests/run.sh": {"sha256": "1851c6659c0113e027cc85e32cfc0ac1fc0cc94bd0d2d4c586ab7741d78e2c72", "status": "review_ready"},
    "skills/feitato/feitato-mode/SKILL.md": {"sha256": "04c163d06915de3f426a52e798e19a8d2f43ecc9e1a5b15a8993e4bbdc51c48e", "status": "review_ready"},
    "skills/feitato/feitato-mode/playbooks/autonomous-run.md": {"sha256": "9d2e77edec6f40876b4af2c480fec31e997485b94234886fd170cc7dbd2a879f", "status": "review_ready"},
    "skills/feitato/feitato-mode/playbooks/autopilot-full.md": {"sha256": "4498c99b7b0ec030475fd8a72498f6bdf846de6776f6787a7bd39b4de5800492", "status": "review_ready"},
    "skills/feitato/feitato-mode/playbooks/bug-fix.md": {"sha256": "6192ac235512e36c5d384b438f251288cc001e35c0e1bc7a21fa33456a27887a", "status": "review_ready"},
    "skills/feitato/feitato-mode/playbooks/eval.md": {"sha256": "369958e41b052623ec2046c4477108d8ac7ccc46153b6543b2a476df0ad7877f", "status": "review_ready"},
    "skills/feitato/feitato-mode/playbooks/feature.md": {"sha256": "6d571a0e05ec1d34f3781c7db0ad88eb16521307cfba519c0982024430453013", "status": "review_ready"},
    "skills/feitato/feitato-mode/playbooks/multi-phase-plan.md": {"sha256": "484c5a63236ca3f91983beee3d0017f51bc7eaa4be49a0a0398c82e029371aa7", "status": "review_ready"},
    "skills/feitato/feitato-mode/playbooks/perf-issue.md": {"sha256": "9a6c9c94fabc3b2060374ca956db2973d9142a129c9222b16c02137898e1330c", "status": "review_ready"},
    "skills/feitato/feitato-mode/playbooks/prototype.md": {"sha256": "c2b0c26a6da20b55ce09bb816ba181ba045fb6682ef595d805af9a4d9c7ad540", "status": "review_ready"},
    "skills/feitato/feitato-mode/playbooks/refactoring.md": {"sha256": "dc809b1025732a0ee6cf514874ee8cdab46c8520adc3def95029c05df2eb1149", "status": "review_ready"},
    "skills/feitato/feitato-mode/playbooks/runtime-forensics.md": {"sha256": "b5b54963800ccf2c8cd62690e0efaf9ff2eecb92daff68c79a7492a62b3dc387", "status": "review_ready"},
    "skills/feitato/feitato-mode/playbooks/shipping.md": {"sha256": "5315cdc481c89cb7dfd541da2e0715d208d7d708cac33602156e5f388661844a", "status": "review_ready"},
    "skills/feitato/feitato-mode/playbooks/visual-parity.md": {"sha256": "569322e45470011f0a18490d8b26b3d9101defc55172d15d9647c1bbec5c7499", "status": "review_ready"},
    "skills/feitato/feitato-mode/references/pr-state.md": {"sha256": "98beadbed82dcb4b1f4ceb16f162884f7d2329ab0082352d6d7e5bb3d52d6e9c", "status": "review_ready"},
    "skills/feitato/feitato-mode/scripts/watch-pr/github.ts": {"sha256": "245f31b8c1c2305c7f1b72b36f26f18d4087fb11cd7479e1ca470916ac0e16e8", "status": "review_ready"},
    "skills/feitato/feitato-mode/scripts/watch-pr/policy.test.ts": {"sha256": "d4b0f2383416e327e85071db8d01754bc0c538e2656ca8044a12b77eeb243a69", "status": "review_ready"},
    "skills/feitato/feitato-mode/scripts/watch-pr/policy.ts": {"sha256": "fed6791fc4d6dea194720412b1daec014512ae722956955751084a00db43de5a", "status": "review_ready"},
    "skills/feitato/feitato-mode/scripts/watch-pr/render.ts": {"sha256": "3caa05d73ff276eebf859ab8e8d4b3c52bc49d27e98878b6a83b1337fcbd19ce", "status": "review_ready"},
    "skills/feitato/feitato-mode/scripts/watch-pr/types.ts": {"sha256": "2b728267ea359a8bcaadd48e135073f1792b94ce71ba28e3e7a769d664f42e02", "status": "review_ready"},
    "skills/registry.yaml": {"sha256": "edd0b24e3d0bcc6b40eaf5c39f8ea45c6f43bea551eb99bab83dd14f0bc294b5", "status": "review_ready"}
  }
}
```
