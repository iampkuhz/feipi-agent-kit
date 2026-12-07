# Feitato 的 Codex 架构审阅记录

本页保留迁移审阅时的基线、候选和实测结果。文中的暂存及发布状态对应当时的 Git 版本。使用现行版本时，从[分组台账](../pstack-group-review-register.md)和[当前入口](../../../../skills/feitato/feitato-mode/SKILL.md)核对实际落点。

发布源是 `skills/registry.yaml`。Workbench 按项目安装后，Codex 从该项目的 `.agents/skills` 发现条目。任务开始时核对实际加载的精确 ID、文件路径和版本，避免同名副本或旧安装被当作本批入口。项目安装和模型发现分开验证。前者由 Kit 的注册与布局校验约束，后者由当前 Codex 运行取证。[Codex Skills](https://developers.openai.com/codex/skills)

## 运行关系与保存位置

| 契约 | 保存位置 | 实际核验 |
| --- | --- | --- |
| 注册、安装和包内引用 | `skills/registry.yaml`、Workbench、原 Skill 包 | 正常安装后核精确名称和实物，拒绝近名。证据区分注册、安装和正文读取。 |
| 独立 Worker 及同版本读取 | `skills/feitato/feitato-mode/worker.md` 和实际派工方 | 核首读、入口和路线的版本。分别核只读、限定写入及缺授权停点。 |
| 角色、模型和推理参数 | `feitato-configure-role-models` 与实际项目配置 | 核宿主识别的角色、实际可用模型和配置来源。未知角色或档位按调用方声明停点。公开配置字段只用于设计，实际生效以事件为准。[Codex Subagents](https://developers.openai.com/codex/subagents) |
| 继续、接续、自动唤醒 | `Autonomous Run`、`Session Pickup` 及其宿主说明 | 分列同轮等待、显式接续同一 thread、由真实宿主事件启动下一轮。能够恢复已有 thread 只证明有接续入口。真实自动唤醒另验事件来源、目标和停止能力。[Codex App Server](https://developers.openai.com/codex/app-server) |
| Transcript 归属和读取范围 | Runtime Forensics、Session Pickup、宿主映射 | 核归属、实际 thread/turn ID、用户允许的范围。证据无法归属时停止依赖动作。 |
| Forge | PR State、Babysit、Shipping 与 watcher | 对照实际 repo、PR、head/base 和状态。单独验证提交、排队、合入后的回读和写权限。 |
| 共用宿主证据和停点 | 保留在现有宿主映射附近。若第 5–7 批已覆盖目标内容，则沿原审阅。 | 状态或参数只有在实际被观测时才标通过。按本地合成、Codex 真实执行、目标宿主待验区分。 |

## 固定上游及正式落点

上游以 `41e400932eca14f289e7db717a70455256b6d388` 为准，整仓 2,202 条分属 27 个顶层路径。Pstack 正本 554 条、harness 生成镜像 541 条和 Team Kit 29 条保留逐文件处置。第三方 853 条按 142 个供应商目录纳入评估范围，其余 225 条按同级插件或分发基础设施归属。各组深度和路径数见[固定目录优先级](priorities.tsv)，Pstack 正本见[正式逐路径台账](../pstack-path-inventory.tsv)。逐路径证据起点为 Kit `c579bac` 和暂存树 `311c632f`。本轮 IDE 差异基于已同步的 `f40ae60`，现行主仓暂存树为 `cd84210`。发布与暂存的 registry 各有 71 项。

`f40ae60` 发布了 `feitato-control-ui`、`feitato-control-cli` 和 [Playwright MCP 的项目入口](../../../../tools/browser/playwright-mcp/README.md)。两个控制 Skill 已从正式提交安装，并由 Codex 按精确 ID 发现。正式 Feitato 调用的 51 个 ID 中还有 2 个未解析，分别是旧的 `control-ui` 和 `control-cli`。现行暂存已接到新 ID，51 个引用均解析成功。待批准的调用方变更决定这些路线何时正式接通。

- **Harness 541 条。** 固定生成器重跑得到相同的 mode 和 blob。Claude 子树 515 条同源、22 条只增旧宿主适配首读、2 条因发行树路径缺失而改链接、1 条生成插件清单。两份 Agent 定义和实际适配正文与原件同字节。源树另有 15 条未进入生成镜像。逐项处置按 Kit 各版本标明承接、待核契约或旧宿主兼容。[逐路径表](harness-path-delta.tsv) · [净语义和验证边界](harness-contracts.md) · [源树未镜像清单](harness-source-omissions.tsv)
- **Pstack 正本落点。** 逐条核了 554 个固定来源和历史发布对象。正式 Kit 中 541 条仍沿原登记路径，其中 7 条内容已随发布更新。另 1 条是迁到根 `THIRD-PARTY-NOTICES` 的上游 MIT，余下 12 条保留排除依据。按正式版与隔离合成版分别安装 Mode、Statechart，四份产物都包含完整的上游许可正文和 Kit 许可。
- **Team Kit 29 条。** 差异清理已作为包内参考发布，两类控制在第六批发布后可直接安装。CI watcher、审查和 Shipping 继续由现行路线承接。通用行为验证的同条件对照和缺证判定留最小包内候选。[逐路径表](team-map.tsv)
- **其余上游。** dyl-stack 是依赖 Pstack、Team Kit、Thermos 的上层工作流。orchestrate 依赖 Cursor SDK，只抽取能映射到当前 Codex 的编排契约。独立插件按任务场景排优先级，第三方各自评估。固定树和本机检出均未见 HoneyFS。[依赖报告](dependency-review.md) · [同名能力与可选依赖](dependency-review.md#新增去重与可选依赖) · [目录优先级](priorities.tsv) · [第三方目录](third-party.tsv)

## 已观察的 Codex 行为

- **安装与版本。** 实际项目 Workbench 检查指明 `codex/feitato-mode/SKILL.md` 有差异。其字节匹配首批 `668b3d9`。隔离区从当前发布树重新安装后核准精确 ID、发现路径与读取结果。实际任务开始前沿当前入口核对安装版本。现场存在待审差异时，先确定来源是否已获准。Codex 0.171.0 的本地请求实测完整注入精确 Skill 正文，也能按传入路径选中近名和外部链接目标。客户端在发起回合前核名称、原位路径、启用状态和字节，另核文本中显式调用的其他 Skill。
- **角色与隔离。** 本机 Codex CLI `0.171.0` 实际启动 verifier，记录模型 `gpt-6.2-sol` 和 `medium`。先读实际 Worker，再读 Mode 与 PR State。若缺首读文件则停在依赖动作前。只读写入探针被宿主拒绝。独立可写 Worker 在获准目录写入哨兵，越界负例中 Worker 按权限主动停止。同 cwd、同写入策略的独立宿主命令也实际拒绝并列目录写入。可写父回合下的子 Agent 即使加载了声明只读的角色文件，仍能读未分配夹具并写入哨兵。正式只读核验放在具备实际受限权限的根会话。
- **继续与回读。** 同一已知线程上两次显式回合通过。另在本轮自建临时线程等本地命令实际开始，用未知线程 ID 测得请求被拒绝，再用正确线程和回合 ID 得到 `interrupted`。同线程的新回合保留了夹具标记。相同项目 ID 的纯文本与结构化输入都命中 Investigation。该业务回放中纯文本命令流完整读到总入口，结构化的第一条可见文件读取是 Investigation。后续独立夹具用实际 App Server 请求核对了结构化入口的完整注入字节。临时线程拒绝完整回合历史读取。Codex 0.171.0 在 Linux 容器中退出后重启，使用同一线程 ID 从隔离存储恢复，分页读出首轮，随后完成下一轮。续轮输入只含新问题，发给本地模型回包服务的历史中确含首轮标记。
- **事件唤醒。** 隔离调用方收到 Linux 文件事件后才启动第二个 App Server，按同一线程 ID 接续一次。错误任务、未授权事件类型、重复事件、停止后的新事件都未启动新回合。此夹具只验证事件、接续和停止这段调用链。另用实际 GitHub watcher 的终态唤醒本机自建 Codex 线程，保留前轮上下文。绑定只允许同 repo、PR 和 head/base，拒绝错目标、变更的 head 和重复事件。Kit 自身 PR 与目标 IDE/Electron 的正式桥接仍待实际目标。
- **Forge 首查。** 本机快照已核缺批准停点。公开 GitHub 开放 PR #1440 的已发布与待审 watcher 快照均同直接 `gh` 读数一致，核了 head、base 分支名、状态和合并状态。#1439 实际没有可读 checks，默认首查进入 60 秒查询重试。只读 `check` 用现有 `--max-query-errors 1` 后，两版都返回终态 BLOCKER 7，正常例仍为 STATUS 0。已用 Workbench 安装参数候选，从 Codex 正常入口回放 #1439 的无 checks 情形。Babysit 读到同版路线，只执行一次 watcher，收到 BLOCKER 7 后结束。GitHub 状态来自夹具，实际 HTTP 读数由上述公开 PR 对照单独验证。首查候选只调整 `check` 的参数和停点。另复现了快速查询失败时，GraphQL 分页可能混入换 head 后的检查。隔离修复把首查取得的 head 传到每页，实际 CLI 回放在失配时拦下，稳定页和正常换 head 的等待序列仍通过。两个修订均留待相应暂存范围可接续时合并。公开 PR #1433 的 MERGED 状态、时间线和合入提交一致，当前 main 仍包含该提交。这项证据覆盖真实 GitHub 的历史合入回读。跟盯公开 PR #50078 时，同一 head/base 下从等待转为两个未解决评审线程的阻断。另一个 PR #50080 的必需检查仍待完成，watcher 到期退出。[持续跟盯样本](https://github.com/oven-sh/bun/pull/50078) [已合入 PR](https://github.com/cursor/plugins/pull/1433) · [正常开放 PR](https://github.com/cursor/plugins/pull/1440) · [缺 checks 对照](https://github.com/cursor/plugins/pull/1439)
- **Codex TUI。** 在 Linux arm64 隔离容器中运行 Codex CLI 0.171.0，通过独立 tmux PTY 验证输入、缩放、Esc 中断、续输和正常退出。管道启动报 `stdin is not a terminal`。模型使用本地固定回包。目标 IDE/Electron 的界面操作仍单独验收。
- **新宿主参考。** 现有调用方继续拥有运行规则。新增参考只说明 Codex 当前接口、证据和恢复条件，避开第五至七批的暂存文件。[Codex 执行契约](../reference-pack/codex-execution-contract.md)
- **长轨迹权限隔离。** 两个独立的 macOS App Server 根会话实测同一份 5,001 行夹具。主会话打不开源文件及其符号链接，核验者首读同版 Worker 后定位检查点。主会话收到短回执后复述恢复点，未调用工具。桌面默认接手的读序仍须在对应入口验证。[继续与回执](../reference-pack/codex-execution-contract.md#继续与回执)

## Agent 的正式执行落点

固定插件清单声明了 Skills 和 Agents。原 `/poteto-mode` 由接收任务的会话执行，发生委派时才进入专用角色。Kit 对应为 Feitato 总入口的派工段和同版 [Worker](../../../../skills/feitato/feitato-mode/worker.md)。原 `/no-comments` 的触发和执行分别由 [注释审阅入口](../../../../skills/feitato/feitato-review-code-comments/SKILL.md)及[受派规则](../../../../skills/feitato/feitato-review-code-comments/references/comment-review.md)承接。路径台账保留 Comment Sicko 参考资料，并补实际执行链。[源路径台账](../pstack-path-inventory.tsv)

本机原生回放中，小查询零派工。缺同版 Worker 时停在派发前。项目没有注册任务要求的 `comment_reviewer`，也没有替代授权时，未派工，主会话未代判。已注册的独立只读审阅者保留 SPDX 及源码支撑的 `RatingEnvelope` 公开契约，标出实际掩盖 `TS2322` 的指令，零写入且未越过已授权的业务文件。另一次宿主的 `no rollout found` 故障单列，与缺角色配置区分。

## 当时交审的三项

| 候选 | 做法与落点 | 审阅时看什么 |
| --- | --- | --- |
| [Codex 执行契约](../reference-pack/codex-execution-contract.md) | 拆开安装发现、Worker 执行、回接、Transcript 和 forge。放在现有宿主映射旁。 | 是否接受用宿主真实事件及回执验收。只读、限定写入和跨回合的已证范围分别看待。 |
| [通用行为主张核验](../../../../skills/feitato/feitato-mode/references/verify-claim.md) | Team Kit Verify This 的窄参考，补同条件对照和三态裁决。用 Workbench 实装后，在相同非性能夹具得到通过、未通过、证据不足三种结果。另以第 5–7 批的精确索引树演练总入口接入与 MIT 声明，原生跑出三种裁决。抽掉正式参考时准确报缺、未读近名页、未执行核验。71 项隔离布局通过。 | 是否接受只在没有专项路线时采用。现有 Benchmark 继续负责性能。实际入口接入和 MIT 声明应与已在原索引的总入口和声明合并后再发布。 |
| [Recall 和 Session Pickup](../../../../skills/feitato/feitato-mode/playbooks/session-pickup.md) | Recall 以精确项目 Skill 入口转接。Session Pickup 分别核历史、Git 内容和复验授权；只获准核对 HEAD 时仅确认候选身份。 | 按实装对照旧回执失配、回收历史许可和只有 HEAD 权限。候选仍能完成已获准的当前复验。长轨迹由同版 Worker 摘要回报；缺 Guard 或角色启动失败时停在正文读取之前。 |

## 验证与交审

每个候选绑定上游路径、正式基线、实际候选摘要、正常用例、缺条件停点和故障对照。第六批已发布，其余暂存和本轮候选各自维持批准边界。与已暂存路径有交集时，先列精确重叠和兼容结果，获准接续时按实际入库字节核对。
