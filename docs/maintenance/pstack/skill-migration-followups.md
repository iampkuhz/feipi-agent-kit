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

### Autopilot-stack r3

- [ ] **正式叠栈移交与 Full 分流。** 获批正文已于 `f7c466e` 入库。待正式 Full 和 GitHub watcher 接通后，从正式总入口验证堆叠、换 head 后的独立验证和当前 CI、全组移交及移交后只读唤醒。旧 CI 反例须让全部 PR 继续等待，获权的 Full 路线须核对实际 forge 的合入回读。隔离联测使用 Full 冻结版与本地模拟 forge。 [联合核验](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/autopilot-stack.md/refill-after-r9/native/entry-joint-r3.md)

### Bug Fix r3

- [ ] **总入口与 PR 交接联测。** 从最终获批的总入口按「按任务选推理级别」派修复角色，先在原操作面复现和自验，再确认只在自验通过后完整读取获批的 Opening a PR。缺必需入口或原操作面时验证对应停点。r3 已按人工批准入库，正式目录中的总入口 r10 已含该章节。见[旧写回预检](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/bug-fix.md/evidence/writeback-r3/preflight.json)及[隔离入口复验](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/bug-fix.md/evidence/native-recovery/r3-entry.md)。
- [ ] **正式宿主的现场修复验收。** 用 Codex 的实际派工、原现场 TUI 和正式 PR 入口复验。成功用例需有修复 Worker、同一操作面的修前失败和修后通过证据，以及按实际授权的 PR 交接。补验移动端审阅链接。原生隔离 CLI 的正例与错操作面的早停反例已通过，正式覆盖按结案证据回填。

### Opening a PR r4

- [ ] **正式 PR 操作和后续跟进。** 接通差异清理 Skill 后复验提交前调用，接通正式 PR 首查工具后核对真实 forge 的创建与回读。用户要求跟进时，复验同版 Babysit 衔接。本轮 Git/forge 使用本地夹具。[写回证据](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/opening-a-pr.md/resume-20261204/evidence/writeback.json)。

### 总入口采样分流修订

- [ ] **Codex 文本调用读序。** 用最终组合复验普通 `codex exec` 文本提及 Skill 的启动方式。已有采样充分时只进入 Trace，证据不足且已授权时才打开 Runtime。显式选择 Skill 的两条用例已通过。文本调用曾在同一命令提前打开 Runtime。[同版复验](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/runtime-forensics.md/evidence/explicit-forensics-routing-retest-20261204.json)。
- [ ] **Session Pickup r9 正式入口复验。** 获批正文已通过 `9442060` 入库。整包验收时核对纯文本 CLI 在同一会话完整读取总入口，以及 Guard、Proof 从正式安装可调用，再用 r9 复验直给路径、索引和暂停回执接续。 [发布回执](../../../tmp/feiteto-terminal-20261203.2la0rqsa/files/playbooks/session-pickup.md/versions/r9/approved-publication.publication.json)
