# Pstack 迁移收尾待办

本轮逐文件迁移全部完成后办理。当前文件问题和恢复条件记在[审阅台账](file-review-register.md)。

## 批次收口待验

- [ ] **跨文件和跨 Skill 去重。** 沿实际调用检查重复职责、冲突条件和执行规则遗漏，把共用规则归到负责它的入口。
- [ ] **整包同版验收。** 合并获批版本后，从总入口及适用 Playbook 复验写作、测量、派工、权限和交付的实际读取量、停点和 Governance 依赖。
- [ ] **旧候选接入。** 待入库的会话接续、现场取证、接管和验收路线沿总入口及各自 Playbook 核对执行顺序。接入时清掉对已撤执行参考页的读取，保留原授权、停点和回执。
- [ ] **显式模型指令。** 合并核对各角色的型号、默认值、推理级别、调用覆盖及不可用时的回退，在实际宿主验证派工和 Eval 异厂商条件。
- [ ] **正式宿主与平台。** 实测派工、持续唤醒、受试轨迹、UI/CLI 驱动及 PR 状态和写回。复验发布范围内此前只有隔离证据的路径。
- [ ] **跨 Skill 依赖。** 从实际调用方核必需入口和缺失时的停点，补验 Trace forensics 的大工件约简和证据交接。
- [ ] **正式安装与退场。** 按已授权范围发布，开新会话核对真实加载版本。交接仍未结的事项及证据后撤下临时迁移 Skill。

### Autopilot Full / Stack r3

- [ ] **正式叠栈移交与 Full 分流。** Full `3c0aab4`、Stack `f7c466e` 均已按批准版入库。正式文件及共同输入的摘要与四项原生隔离用例一致，沿用整组移交、旧 CI 暂停、移交后只读唤醒和获权模拟合入的结果。接通正式 GitHub watcher 后，从实际 Skill 安装和 forge 复验只读首查、同一 PR 唤醒及当前 head、CI 和落地回读，旧 CI 用例需让全组继续等待。 [入库后同版核对](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/autopilot-full.md/refill-r3/evidence/publication-cross-check-01a241f4.json) · [watcher 依赖](../../../tmp/feiteto-terminal-20261203.2la0rqsa/records/coordination/autopilot-full-watch-pr-dependency.json)

### 正式目录的直接依赖

`2919282` 分批入库期间，以下引用目标尚未进入正式目录。待全部文件迁移完成后，从正式安装的 Skill 根核对实际路径，再沿各调用点复验正常选路及缺项停点。

- [ ] **Playbook 选路和交接。** 总入口指向尚待入库的 Authoring a skill、Autopilot-full、Autopilot-stack、Babysit、Feature、Hillclimb、Investigation、Pause safely、Perf issue、Refactoring、Runtime forensics、Session pickup、Shipping、Trace forensics、Visual parity 和 Worktree cleanup。另核 Prototype 转 Feature、PR State 交接 Babysit。 [总入口](../../../skills/engineering/feipi-engineering-feiteto-mode/SKILL.md) · [Prototype](../../../skills/engineering/feipi-engineering-feiteto-mode/playbooks/prototype.md) · [PR State](../../../skills/engineering/feipi-engineering-feiteto-mode/references/pr-state.md)
- [ ] **包内规则调用。** `references/bugbot-triage.md` 和 `references/principles.md` 尚待入库。沿总入口、Autonomous run 和 Eval 复验对应规则的触发、读取范围及停止条件。 [总入口](../../../skills/engineering/feipi-engineering-feiteto-mode/SKILL.md) · [Autonomous run](../../../skills/engineering/feipi-engineering-feiteto-mode/playbooks/autonomous-run.md) · [Eval](../../../skills/engineering/feipi-engineering-feiteto-mode/playbooks/eval.md)
- [ ] **GitHub watcher。** 正式目录尚缺 `scripts/watch-pr/watch-pr`。从同版 PR State 和 Shipping 复验只读首查、队列等待与最终回读，核对实际安装路径及调用参数。 [PR State](../../../skills/engineering/feipi-engineering-feiteto-mode/references/pr-state.md) · [Shipping 分支 Reference](../../../skills/engineering/feipi-engineering-feiteto-mode/references/pr-state-shipping.md) 正式归档 `16d2311` 的 Babysit 首查返回 `127`，[PR State 原配对已独立复现](../../../tmp/feiteto-terminal-20261203.2la0rqsa/records/coordination/pr-state-watch-pr-dependency-receipt.json)，缺启动器及同版运行依赖，包内脚本实施负责人待指定。原生唤醒与 GitHub 回读分别实测。

### Feiteto 包内测试入口

- [ ] **补齐可执行的 `tests/run.sh`。** 正式 Skill 目录缺少该入口。撤下执行参考页前后的隔离副本运行 Governance 校验均在这里停止。测试入口经审阅入库后，从正式 Skill 根复跑结构、选路及包内引用校验。

### Bug Fix r3

- [ ] **总入口与 PR 交接联测。** 从最终获批的总入口按「按任务选推理级别」派修复角色，先在原操作面复现和自验，再确认只在自验通过后完整读取获批的 Opening a PR。缺必需入口或原操作面时验证对应停点。r3 已按人工批准入库，正式目录中的总入口 r10 已含该章节。见[旧写回预检](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/bug-fix.md/evidence/writeback-r3/preflight.json)及[隔离入口复验](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/bug-fix.md/evidence/native-recovery/r3-entry.md)。
- [ ] **正式宿主的现场修复验收。** 用 Codex 的实际派工、原现场 TUI 和正式 PR 入口复验。成功用例需有修复 Worker、同一操作面的修前失败和修后通过证据，以及按实际授权的 PR 交接。补验移动端审阅链接。原生隔离 CLI 的正例与错操作面的早停反例已通过，正式覆盖按结案证据回填。

### Opening a PR r4

- [ ] **正式 PR 操作和后续跟进。** 接通差异清理 Skill 后复验提交前调用，接通正式 PR 首查工具后核对真实 forge 的创建与回读。用户要求跟进时，复验同版 Babysit 衔接。本轮 Git/forge 使用本地夹具。[写回证据](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/opening-a-pr.md/resume-20261204/evidence/writeback.json)。

### Visual Parity r1

- [ ] **正式宿主三项接通后复验。** 从获批 r1 走实际控制入口，补验 control-ui、control-cli 和共享写入原则涉及的分支，逐项记录真实驱动、操作面及停点。隔离 Chromium 的同视口有差和修复无差用例已通过。 [入口证据](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/visual-parity.md/fixture/entry-evidence.md)

### Feature r4

- [ ] **现行总入口与生产 Skill 联测。** 从正式入口复验已准的 Prototype 转 Feature、用户保留选型和错误操作面。核对 Worker 完整首读、主会话验证先于读取 Opening a PR，以及仅备稿时的授权停点。接入生产叶 Skill 与 Arena 后补验正常选路和缺项停点。 [候选与发布后联测项](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/feature.md/refill-6414eac/r4/publication-followup.md)

- [ ] **已入库版篇幅抽核。** Feature r4 同一分词器计量 591 → 984 Token，增幅 66.5%。后续若按授权修订，优先核设计、领域建模与提交分段三处 Skill 引用是否重复解释目标条文，保留调用条件、交接门槛和本地例外。 [同版计量](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/feature.md/evidence/refill-6414eac/r4-token-count.json)

### Babysit r6

- [ ] **正式自动评审和 PR watcher 联测。** 接通 Bugbot Reference 与正式 GitHub watcher 后，复验自动评审选路和原生首查、唤醒。 [发布回执](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/babysit.md/receipts/written-back-refill-6414eac-r6.json)

### Perf Issue window-10-r1

- [ ] **正式测量门槛和持续试验联测。** 获批候选 `4cd28eae` 已于 `02e5503` 入库。待 Principles Reference、Explain the Number、Benchmark 和项目操作面的控制入口接通，从正式根复验 Perf 首次测量与采用已有性能数字前的核验和缺项停点。沿已入库的 Hillclimb 复验持续试验分流。 [入口证据](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/perf-issue.md/evidence/window-10/fixture/entry.md)

### 总入口采样分流修订

- [ ] **Codex 文本调用读序。** 显式 Skill 输入的两条用例已通过。普通 `codex exec` 纯文本提及 Skill 时，条件授权用例在首次命令中一并读取总入口和 Runtime，早于 Trace、旧工件及证据充分性判断。仅在最终隔离组合上复验该文本入口，预期先读取并判断旧工件，再依据有效授权首次打开 Runtime。 [同版复验](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/runtime-forensics.md/evidence/explicit-forensics-routing-retest-20261204.json)
- [ ] **Session Pickup 的纯文本首读。** r8 结构化补叶隔离双路通过，正式纯文本仍需同会话完整总入口正文和两项实际可发现的独立原则。总入口原配对定位到 Kit 的本机 CLI 启动调用层。接通后沿正式纯文本同版复验回执裁定与来源放行顺序。 [总入口协调](../../../tmp/feiteto-terminal-20261203.2la0rqsa/records/coordination/session-pickup-cli-root-load-r7.json)
- [ ] **Session Pickup 两项正式原则。** 正式分发需提供 Guard the Context Window 与 Prove It Works 的注册、安装实物和可发现证据。各正式提供者尚待落实。 [r8 依赖交接](../../../tmp/feiteto-terminal-20261203.2la0rqsa/records/coordination/session-pickup-r8-dependencies.json)
- [ ] **Session Pickup r9 正式入口复验。** 获批正文已通过 `9442060` 入库。整包验收时核对纯文本 CLI 在同一会话完整读取总入口，以及 Guard、Proof 从正式安装可调用，再用 r9 复验直给路径、索引和暂停回执接续。 [发布回执](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/session-pickup.md/versions/r9/approved-publication.publication.json)
- [ ] **Bugbot 总入口的错路径停点。** 正式根声明路径缺失时曾读取近名文件。总入口隔离版仅改第 65 行。Bugbot 原配对的六项组合复验已通过，错路径准确报错、零近名正文读取并在专项裁决前停止。证据已回交总入口，正式版本仍待该版人工审阅及写回。 [同版交接](../../../tmp/feiteto-terminal-20261203.2la0rqsa/records/coordination/bugbot-root-wrong-path-r5.json)
