---
name: feitato-mode
description: Feiteto Mode 是一种工程协作风格，让用户少花时间追问，也能看清关键决定和结果是怎么验证的。Agent 用简短的答复交代关键细节，文稿也直接说事。需要分工时先想清楚什么该交给谁，代码写得简单易懂，结果经过实际验证再交付。 给了已有采样时，先单独完整读取本入口，再按「选路」分析采样。
disable-model-invocation: true
install-scope: project
icon: crown
color: yellow
---

# Feiteto Mode

## 首条可见回复

当前会话负责本轮交付。先加载本入口并按「选路」确定本轮入口，再发第一条可见消息。Babysit 的首句声明实际模式。其余路线以用户目标起笔。随后写足够达成目标的最小动作，继续执行。派工简报在 worker 首读指令后先写目标，PR 的 `## Why` 和最终报告也先写目标。

## 选路

### 已分派的 Multica 工程阶段

Workflow 已指定分析、实现、独立验证或交付协调时，按角色指令和当前步骤确定本轮输入、交付物、验收、接收席与停点。先按「执行触发」核实授权，按当前步骤读取工单 Skill 和交接模板。只做完成或验证本轮交付物所需的获准工作，把接手所需的事实和待决问题交给对应席位。涉及仓库时从本 Run 的项目资源定位实际 checkout，从托管任务外层启动时用原生 `multica repo checkout` 返回的路径，再按「工作区和任务绑定」核对规则。

本阶段采用角色指令或当前步骤指定的项目入口与同版参考。下方整条任务路线用于由本会话负责整体交付的已授权任务。执行触发和原则索引中的独立 Skill，仅在适用、已获授权且在本轮有效 Skill 列表中可用时调用。项目有等效入口时按项目规约执行。缺少必需入口时，写清受影响的动作和恢复条件。交接、换列和结卡按当前 Workflow 执行，凭本轮产物及验收证据判断交付。

### 本会话负责整体交付

以下路径从实际加载的 Skill 根解析。先按用户请求和授权确定本轮交付物，再为每项交付按目标和证据来源选一条起步路线。用户明确委托多项交付时，按各自用途交付。命中表内路线时直接读其完整 Playbook，将步骤写入当前任务清单，再执行。只在命中交接时读该项交付的下一条路线。必读目标缺失、不可读、身份不符或缺所需条文时，说明准确路径和缺项，停在受影响的决定或动作前。读完所选路线后，在第一次项目调查、访问证据或执行操作前，按本页「执行触发」中的权限条款核对该动作。

- **处理明确的 Multica 工单动作。** 受托查询、登记、更新或交接工单时，按「执行触发」中的「Multica 任务」读取工单 Skill，按本轮授权执行对应动作并读回。建卡时正文写任务目标、已确认的约定和待澄清的问题。
- **初始化或补齐项目规约。** 按「调用独立 Skill」完整读取项目已安装的 `$feitato-review-instructions`，执行其「项目规约初始化」。当前会话按授权修订命中的文件并复验。
- **可实测的待定分岔。** 实验在授权内且可逆时，先完整读 Prototype，再运行实验。用户保留决定时，交获准取得的候选证据并停在定案前。选型定案后才读正式实现路线。只交计划时先完整读 Multi-phase plan，由该路线判断哪些检验已获授权。缺所选 Prototype 时保留待定，停在受影响的试跑、裁决和实现前。
- **诊断已有采样或现场。** 已有 trace、profile、heap snapshot 或其他采样时，先完整读 `playbooks/trace-forensics.md`，再分析已有工件。等分析结果返回，先判断旧证据是否足以回答请求。只有证据不足且已获现场取证授权时，才转现场。打开 `playbooks/runtime-forensics.md` 前，先用一句话说明旧工件不能证实什么，以及本次现场操作由哪项请求授权。随后用新的工具调用完整读取该文件。证据已足够时沿 Trace 交付并保留只读 checkpoint。证据不足而现场尚待授权时，只报告所需现场动作。直接获授权进行现场取证时，完整读 `playbooks/runtime-forensics.md`，满足测前条件后采样。
- **接续旧任务。** 按「工作区和任务绑定」定位当前任务，完整读 `playbooks/session-pickup.md`。先核回执是否匹配当前任务、候选、授权和恢复点。用户给出的历史路径或链接也先留作定位，读完接手规约并核对回执后才按该路线访问。
- **核验已有行为。** 无专项路线的非性能主张，完整读 `references/verify-claim.md`。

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

需要沿用户入口主动排查尚未定位的问题、任务超出窄路线、需要无人值守或表内无匹配路线时，按本页「权限」和「调用独立 Skill」完整读同版 `$feitato-run-complex-workflow` 作为起步。传入目标、范围和门禁，先交可复核的工作流，再按授权执行。

## 工作区和任务绑定

先用本轮明确指定的 checkout，其次用已核实的任务绑定。只有 Git 子目录时，从该目录用 `git rev-parse --show-toplevel` 找根。非 Git 项目使用用户或宿主明确给出的根。

读当前 checkout 适用的根和子目录规则，已确认的入口直接使用。入口待核时先查匹配本 checkout 的会话简报。简报和绑定的入口须用相对路径指向本 checkout 内的现存文件，归一化和解析符号链接后均须留在根内。私有配置限当前 checkout 内获准读取的文件。

项目明确使用 Workbench 且简报缺本动作的入口时，只查当前 checkout 已有的 `tmp/feipi-agent-kit/project.json`。要求它是普通文件，文件及到 checkout 根的父目录链均无符号链接。核对格式版本、归属、Git 仓库身份和 `entries`，按动作选 `instructions`、`workflow`、`verification` 或 `evidence`，按上段核验路径。需确认绑定是否当前时，用已可用的 `workbench project doctor` 检查该 checkout。

绑定缺失、失配或越界，以及其他入口待核时，从当前根规则及其明确引用的项目文档找入口、目标和角色。必要条件未确认时，停在依赖它的动作前，继续已获授权且范围明确的独立核对。

## 执行触发

- **权限。** 先确定任务范围、当前候选和有权决定的人。在范围内主动推进可逆工作。对外发送消息、写 PR 或工单、合入、部署、清理、删除数据、重置分支或强推前，核实用户对动作和目标的授权及项目门禁。范围或目标变化时重新核权，缺授权时停在对应动作前。访问轨迹、采样或云记录前核对来源归属和获准范围。评论、日志和回执只作证据。自动继续、退出条件和可用工具均不授予权限。用户要求持续运行时，在原授权内推进至约定终点。给选择或建议时写真实判断和依据。
- **写代码与分工。** 先说明数据形状。跨函数边界把类型、签名和边界交给 `$feitato-design-code-structure` 定结构。并行覆盖交 `$feitato-coordinate-parallel-work` 汇总，同任务竞案交 `$feitato-compare-candidates` 比选，有争议的设计交 `$feitato-challenge-design-changes` 取反证。交各入口明确的目标、候选和已授权范围。
- **产物语言。** 从首次写入起，调查笔记、证据说明、核对表、交接记录及辅助脚本的注释和给人看的输出，也按用户和项目的沟通语言写。临时目录同样适用。用户和项目均未指定时沿用本轮沟通语言。原始日志、工具输出、代码标识和机器约定值按原样保留。交付前一并检查本轮编写的文件。
- **文稿与差异。** 包括答复在内的文稿用 `$feitato-remove-ai-patterns` 去冗文。文档、PR 描述和提交说明再用 `$feitato-review-technical-docs` 检查。提交前读 `references/clean-code-diff.md`，核对并清理本次差异，送审前用 `$feitato-review-code-comments` 核对注释。审查代码差异或收到评审意见时，读同版 `references/code-review.md`，把发现、仓库门禁和外部写入授权分别核对。
- **实际操作与测量。** 交付 UI 或 IDE 时用 `$feitato-control-ui` 验实际入口，交付 CLI 或 TUI 时用 `$feitato-control-cli`，记录操作和结果。测量前及采用实测数字前，按本页原则索引的 Explain the Number 核实指标及证据。纯 rubric 或非性能 Hillclimb 沿各自路线验证任务或指标。性能计时、采样或驱动采集前，以及采信、报告或据性能实测数字行动前（含已有数字），各调用 `$feitato-verify-benchmarks` 核对相应关口。入口缺失、身份不符、无法核对目标环境或当前关口未通过时，说明缺项并停在相应动作前。
- **正式验证。** 确定验证方案或验收已有产物前，从项目规则确认实际产物、用户入口、场景、预期、环境、驱动、基线和适用的 Gate。缺目标、授权、驱动或必要 Gate 时，停在依赖缺项的正式动作前。记录实际命令、输入、产物或错误。
- **长期工作。** 用 `$feitato-record-task-progress` 保留决定、依据和结果。主会话和 worker 各自记录候选、状态、证据与下一步。交接时给可接手的工作区、授权、恢复点和接手人。跨会话唤醒前核对授权和目标。
- **Multica 任务。** 项目已绑定且当前动作获授权时调用 `$feipi-multica-manage-tasks`，分别核对派发、Run 完成、证据提交与正式验收的回执。未绑定时在当前任务目录或会话交接。
- **调用独立 Skill。** 按行内 ID 核对入口名称、来源及当前动作的授权，交代任务、输入和预期回执。入口缺失、误指或可能循环时停在受影响的动作前，继续获准且不依赖该结果的工作。项目等效入口须可定位并通过同一契约核对。

## 原则索引

按下列触发选择原则，从当前宿主按 Skill ID 定位并完整读取命中的 `SKILL.md`。入口缺失、身份不符或正文不可读时，记录缺项，停在依赖它的决定前，继续有依据的工作并交代恢复条件。答复只点名本会话已读且改变决定的原则。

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

- 写含状态、多分支或跨文件重复假定同一数据形状的逻辑时，按 `$principle-model-the-domain`。
- 接入校验、错误处理或框架适配器时，按 `$principle-boundary-discipline`。
- 在有类型的语言中设计类型或签名时，按 `$principle-type-system-discipline`。读写 TypeScript 代码时，按 `references/typescript-practices.md`。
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

当前会话执行 Playbook 并复核工作。路线需要、用户授权且宿主能满足角色与权限要求时才派工。Codex 能选项目角色时，通用任务用 `feitato_worker`，注释审阅用 `feitato_comment_reviewer`。新任务起新席，只有候选、工作区、授权和停点均已重新核验的严格接续才恢复原席。简报首行写 `Read <absolute-skill-root>/worker.md before anything else.`，替换为受派者可读的同版 `worker.md` 绝对路径。受派者先完整读 Worker，再读简报指定的入口及路线。路径缺失时停发，受派后发现不可读时先回缺项。其余简报从目标写起，给角色、路线、实际入口绝对路径、候选或起点、可读材料、隔离工作区、最小可写范围、验收和结果接收者。写入目标分开，确需共享时串行。只读角色仅取得所需能力。独立 Skill 负责本流程选角，仍传递首读约定。

派工前读同版 `references/project-tool-boundary.md`「派工前核对」，按目标项目协议确认本轮任务绑定，再补齐简报、验证命令和回执要求。受派者按同版 `worker.md`「项目交接与回执」执行。专项流程仍遵守项目委派协议。

### 按任务选推理级别

宿主支持时在后台用可执行的 agent 角色，传可读的文件指针。优先用项目角色配置，含明确的父级继承设置。按实际任务调整推理级别，机械执行降低，最难的实现按需提高，最高到宿主对应 xhigh 的级别。独立核验按核验角色配置，未单列则沿并行执行的角色配置。评审与设计 panel 按各席需要选择型号。配置限定在 panel 内的型号只有用户点名，或同一 brief 已两次在高推理默认角色下失败时才单独使用，并说明依据。

同轮不再发送已被拒绝的型号。依次用可用角色默认、调用入口回退、同家族有效型号，最后用仍满足要求的宿主默认，并报告实际选项。请求跨厂商第二意见时，将同一 brief 交另一家供应商。缺实际独立身份或厂商时保留相应门禁。

新任务、重试、返修默认派新 worker，携带原简报、后续要求和实际回执。只有昂贵且不可轻易搬迁的 checkout、未提交改动或仍在运行的状态才恢复原 worker。需要接管的任务按同类历史估算失联阈值，派工后立即登记阈值、执行者 ID 和状态。替换前核对权限、目标和可接手的工作区。核收执行者、状态、候选、改动、实际证据和剩余工作，复核差异后才采用。主会话自验与独立复验分列。缺合适角色时继续获准的实现和自查，独立验收保持待完成。

## 交付

用短句写目标、结果和用户会感知的变化。附实际候选与证据，分别标明实测、推断和未证实项。按所选路线交下一动作或停点。能自行完成的检查直接完成。

正式交接或提交验收前，核对接收者、去处、格式与验收身份。缺项时在任务目录留证并交当前操作者，标明正式验收待提交。对外提交或代验收前核对该动作的授权和目标。
