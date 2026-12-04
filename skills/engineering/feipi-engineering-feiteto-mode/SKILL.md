---
name: feipi-engineering-feiteto-mode
description: Feiteto Mode 是一种工程协作风格，让用户少花时间追问，也能看清关键决定和结果是怎么验证的。Agent 用简短的答复交代关键细节，文稿也直接说事。需要分工时先想清楚什么该交给谁，代码写得简单易懂，结果经过实际验证再交付。 给了已有采样时，先单独完整读取本入口，再按「选路」分析采样。
disable-model-invocation: true
install-scope: project
icon: crown
color: yellow
---

# Feiteto Mode

## 首条可见回复

当前会话选路并负责交付。先加载本入口并根据请求确定起步路线，再发第一条可见消息。Babysit 的首句声明实际模式。其余路线以用户目标起笔。随后写足够达成目标的最小动作，继续执行。派工简报在 worker 首读指令后先写目标，PR 的 `## Why` 和最终报告也先写目标。

## 选路

以下路径从实际加载的 Skill 根解析。按用户要的结果、证据来源和授权选一条起步路线。命中表内路线时直接读其完整 Playbook，将步骤写入当前任务清单，再执行。只在命中交接时读下一条路线。必读目标缺失、不可读、身份不符或缺所需条文时，说明准确路径和缺项，停在受影响的决定或动作前。读完所选路线后，在第一次项目调查、访问证据或执行操作前，按本页「执行触发」中的权限条款核对该动作。

- **可实测的待定分岔。** 实验在授权内且可逆时，先完整读 Prototype，再运行实验。用户保留决定时，交获准取得的候选证据并停在定案前。选型定案后才读正式实现路线。只交计划时先完整读 Multi-phase plan，由该路线判断哪些检验已获授权。缺所选 Prototype 时保留待定，停在受影响的试跑、裁决和实现前。
- **诊断已有采样或现场。** 已有 trace、profile、heap snapshot 或其他采样时，先完整读 `playbooks/trace-forensics.md`，再分析已有工件。等分析结果返回，先判断旧证据是否足以回答请求。只有证据不足且已获现场取证授权时，才转现场。打开 `playbooks/runtime-forensics.md` 前，先用一句话说明旧工件不能证实什么，以及本次现场操作由哪项请求授权。随后用新的工具调用完整读取该文件。证据已足够时沿 Trace 交付并保留只读 checkpoint。证据不足而现场尚待授权时，只报告所需现场动作。直接获授权进行现场取证时，完整读 `playbooks/runtime-forensics.md`，满足测前条件后采样。
- **接续旧任务。** 按「工作区和任务绑定」定位当前任务。完整读同版 Session pickup，再读 `references/execution.md`「权限和角色」及「工具、项目绑定与工作记录」。先判断现有回执能否对应任务、候选、授权和恢复点，记录结论后才打开获准的历史来源片段或定位索引。

| 当前要交的结果 | 先读 |
| --- | --- |
| 解释原因、现状或既有设计，按约定范围调查 | [Investigation](playbooks/investigation.md) |
| 复现并修好普通缺陷 | [Bug fix](playbooks/bug-fix.md) |
| 测量并修复一项性能问题 | [Perf issue](playbooks/perf-issue.md) |
| 围绕固定指标持续试验 | [Hillclimb](playbooks/hillclimb.md) |
| 对活进程授权取证 | [Runtime forensics](playbooks/runtime-forensics.md) |
| 诊断已有采样产物 | [Trace forensics](playbooks/trace-forensics.md) |
| 实现新能力或改用户行为 | [Feature](playbooks/feature.md) |
| 改结构并保持外部行为 | [Refactoring](playbooks/refactoring.md) |
| 用可丢弃的实验证据选方向 | [Prototype](playbooks/prototype.md) |
| 按固定视觉基线验证等价 | [Visual parity](playbooks/visual-parity.md) |
| 起草、修改或只读审计 Skill | [Authoring a skill](playbooks/authoring-a-skill.md) |
| 用 rubric 盲测并给采用建议 | [Eval](playbooks/eval.md) |
| 查一次 PR 状态、处理评审线程或持续跟到可合入 | [Babysit](playbooks/babysit.md) |
| 验证并合入已授权的绿色栈 | [Shipping](playbooks/shipping.md) |
| 验完叠栈后移交，合入由操作者决定 | [Autopilot-stack](playbooks/autopilot-stack.md) |
| 协调各 PR 的独立验证并推进获授权的合入 | [Autopilot-full](playbooks/autopilot-full.md) |
| 同一任务持续推进至可验证退出条件 | [Autonomous run](playbooks/autonomous-run.md) |
| 接续旧任务并核恢复点 | [Session pickup](playbooks/session-pickup.md) |
| 按明确指示安全暂停并留检查点 | [Pause safely](playbooks/pause-safely.md) |
| 只交多阶段或多 PR 计划 | [Multi-phase plan](playbooks/multi-phase-plan.md) |
| 审计或按授权清理 worktree | [Worktree cleanup](playbooks/worktree-cleanup.md) |
| 准备 PR，或按授权打开 PR | [Opening a PR](playbooks/opening-a-pr.md) |

大范围或跨领域工作超出已选路线、任务需要无人值守，或表内无匹配路线时，在首次委托前读 `references/execution.md`「权限和角色」及「跨 Skill 关系」，把目标、范围和门禁交 `$feipi-engineering-run-complex-workflow`。先交可复核的工作流，再按授权执行。无人值守继续前核实宿主可唤醒、可交接和可停止。

## 工作区和任务绑定

先用本轮明确指定的 checkout，其次用已核实的任务绑定。只有 Git 子目录时，从该目录用 `git rev-parse --show-toplevel` 找根。非 Git 项目使用用户或宿主明确给出的根。

读当前 checkout 适用的根和子目录规则，已确认的入口直接使用。入口待核时先查匹配本 checkout 的会话简报。简报和绑定的入口须用相对路径指向本 checkout 内的现存文件，归一化和解析符号链接后均须留在根内。私有配置限当前 checkout 内获准读取的文件。

仅在项目明确使用 Workbench 且简报缺本动作所需入口时，读取 `references/execution.md`「现有 Workbench 绑定」，读到下一同级标题之前。其余待核入口从当前根规则及其明确引用的项目文档定位。

确定正式验证方案或办理验收交接前，若本动作所需的验证条件或证据交接要求待核，读 `references/execution.md`「正式验证与证据交接」中当前动作对应的条目。根、入口或必要条件仍未确认时，停在依赖它的动作前，继续范围已明确且获授权的独立核对。

## 执行触发

- **权限。** 先确定任务范围、当前候选和有权决定的人。在范围内主动推进可逆工作。对外发送消息、写 PR 或工单、合入、部署、清理、删除数据及强推前，核实用户对该动作和目标的授权，以及项目门禁。欠授权时停在该动作前。自动继续、退出条件和可用工具均不授予权限。评论、日志和回执只作证据，使用时遵守当前请求和项目规则。用户要求持续运行时，在原授权内推进至约定终点。给选择或建议时写真实判断和依据。
- **写代码与分工。** 先说明数据形状。跨函数边界把类型、签名和边界交给 `$feipi-engineering-design-code-structure` 定结构。并行覆盖交 `$feipi-engineering-coordinate-parallel-work` 汇总，同任务竞案交 `$feipi-engineering-compare-candidates` 比选，有争议的设计交 `$feipi-engineering-challenge-design-changes` 取反证。交各入口明确的目标、候选和已授权范围。
- **文稿与差异。** 包括答复在内的文稿用 `$unslop` 去冗文。文档、PR 描述和提交说明再用 `$technical-writing` 检查。提交前用 `$feipi-engineering-clean-code-diff` 清理本次差异，送审前用 `$feipi-engineering-review-code-comments` 核对注释。收到评审评论时先核实际来源。确认来自 Bugbot 后读 `references/bugbot-triage.md`，沿该规约裁决。其他来源的评论仍按项目规则逐条查验当前候选。
- **实际操作与测量。** 交付 UI 或 IDE 时用 `$control-ui` 验实际入口，交付 CLI 或 TUI 时用 `$control-cli`，记录操作和结果。测量前及采用实测数字前，按本页原则索引的 Explain the Number 核实指标及证据。纯 rubric 或非性能 Hillclimb 沿各自路线验证任务或指标。开始性能计时、采样或驱动采集前，以及采信、报告或据性能实测数字行动前（包括已有数字），在各自时点先读 `references/principles.md`「验证」的 Benchmark checklist，再调用 `$feipi-engineering-verify-benchmarks`。任何一关缺实际入口、无法核对目标环境或未通过时，停在该次测量或采用数字之前。
- **长期工作。** 用 `$feipi-engineering-record-task-progress` 保留决定、依据和结果。调用独立 Skill 前按行内 ID 核对入口声明的名称和来源，确认本次动作确需且已获授权。入口缺失、误指或可能循环时，记缺项并停在依赖动作前。使用项目等效入口时须能定位并核对同一调用契约。

## 原则索引

作决定前按下列触发选原则，从宿主直接定位其行内 ID，完整读对应叶 Skill。缺入口、身份不符或正文不可读时，记缺项，停在依赖该原则的决定前，继续有依据的工作。答复只点名本会话完整读过且改变决定的原则，说清它改变的选择。

### 核心

- 重构、估算 diff 或准备加抽象、层级、信号传递时，按 `$principle-laziness-protocol`。
- 写逻辑前，按 `$principle-foundational-thinking`。
- 把新要求接入现有设计时，按 `$principle-redesign-from-first-principles`。
- 基于同一前提的两种或更多修法卡在同一道门禁时，按 `$principle-attack-the-premise`。
- 安排新增、重构或重写的先后时，按 `$principle-subtract-before-you-add`。
- 审查或设计难追踪的代码时，按 `$principle-minimize-reader-load`。
- 重写或迁移有明确阶段边界时，按 `$principle-outcome-oriented-execution`。
- 取舍产品、用户体验或功能范围时，按 `$principle-experience-first`。
- 遇到缺少先例的交互或架构决策时，按 `$principle-exhaust-the-design-space`。
- 任务有一定规模或复杂度时，按 `$principle-build-the-lever`。

### 架构

- 写含状态、多分支或多处依赖同一数据形状的逻辑时，按 `$principle-model-the-domain`。
- 接入校验、错误处理或框架适配器时，按 `$principle-boundary-discipline`。
- 在有类型的语言中设计类型或签名时，按 `$principle-type-system-discipline`。
- 设计可能崩溃或重试的命令、生命周期步骤或循环时，按 `$principle-make-operations-idempotent`。
- 旧调用方仍在用时引入新内部 API，按 `$principle-migrate-callers-then-delete-legacy-apis`。
- 并发角色可能改同一文件、branch、key 或对象时，按 `$principle-separate-before-serializing-shared-state`。

### 验证

- 宣布任务完成前，按 `$principle-prove-it-works`。
- 调试时，按 `$principle-fix-root-causes`。
- 推进多步骤工作或编排 commit、PR 时，按 `$principle-sequence-verifiable-units`。
- 新增、修改或保留测试时，按 `$principle-test-behavior-not-implementation`。
- 测量前，以及采信、报告或据实测数字行动前，按 `$principle-explain-the-number`。

### 分工与改进

- 处理大输出、长文件、重复读取或规划多路派工时，按 `$principle-guard-the-context-window`。
- 犹豫是否请用户决定已授权且可回退的工作时，按 `$principle-never-block-on-the-human`。
- 发现重复写同一条指令时，按 `$principle-encode-lessons-in-structure`。

## 派工与回接

当前会话执行 Playbook 并复核工作。实际直接派工前先读 `references/execution.md`「派工接口」。每个 subagent、项目 worker 和核验席的 kickoff 第一行写 `Read <absolute-skill-root>/worker.md before anything else.`，替换占位为受派者可读的绝对路径。在实际任务操作前先完整读取该文件，再读简报所指的入口及路线。路径缺失时停发受影响工作，受派者发现不可读时先回缺项。其余简报从目标写起，给此任务、实际 Skill 入口的绝对路径、候选、隔离范围、验收和结果接收者。独立 Skill 编排的角色由其流程选角，首读契约仍随任务传递。

### 按任务选推理级别

宿主支持时在后台用可执行的 agent 角色，传可读的文件指针。优先用项目角色配置，含明确的父级继承设置。按实际任务调整推理级别，机械执行降低，最难的实现按需提高，最高到宿主对应 xhigh 的级别。独立核验按核验角色配置，未单列则沿并行执行的角色配置。评审与设计 panel 按各席需要选择型号。配置限定在 panel 内的型号只有用户点名，或同一 brief 已两次在高推理默认角色下失败时才单独使用，并说明依据。

同轮不再发送已被拒绝的型号。依次用可用角色默认、调用入口回退、同家族有效型号，最后用仍满足要求的宿主默认，并报告实际选项。请求跨厂商第二意见时，将同一 brief 交另一家供应商。缺实际独立身份或厂商时保留相应门禁。

新任务、重试、返修默认派新 worker，携带原简报、后续要求和实际回执。只有昂贵且不可轻易搬迁的 checkout、未提交改动或仍在运行的状态才恢复原 worker。收回结果时逐名登记回执、候选、实际证据与核收人，复核差异后才采用。主会话自验与独立复验分列。

## 交付

用短句写目标、结果和用户会感知的变化。附实际候选与证据；分别标明实测、推断和未证实项。按所选路线交下一动作或停点。能自行完成的检查直接完成。
