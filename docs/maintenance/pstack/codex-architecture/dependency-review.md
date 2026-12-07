# Codex 迁入依赖与优先级

以固定上游 41e400932eca14f289e7db717a70455256b6d388 的 2,202 个 Git 路径为准。逐路径对照起点为 Kit `c579bac`，本次 IDE 候选基于已同步的 `f40ae60`，主仓暂存树 `cd84210` 另有 27 个路径。发布和暂存的 registry 都有 71 项。两条控制入口已发布，调用方的新 ID 仍在待审范围。

## 优先落点

- **P0 接通已存在链路。** Deslop 已由包内 Clean Code Diff 发布，GitHub watcher 已从真实安装对公开已合并 PR 做首次只读查。第 5 批 head/base 和第 7 批恢复及交接仍待审。第 6 批已发布两个控制 ID。沿先前 9 案、58 项 Bun/TypeScript、Chromium 和 tmux 隔离证据。正式开放 PR 的状态变化、原生唤醒、授权真实合入仍各需实测。
- **P1 核最小新能力。** Verify This 的可证伪命题、同环境 baseline/treatment 和三态裁决值得试一个薄参考。Prove It Works 有真实产物与缺证停止，Benchmark 有性能专用门禁，创建/维护验真入口已有本地 harness，盲评 Eval 面向另一个问题。
- **P1 便携编排先做可恢复状态。** 复用本机 Kit 与可见 Codex 生命周期接口。已实测临时任务的指定回合中断、持久线程跨进程恢复和隔离文件事件唤醒。运行状态先复用这些接口。实际候选仍以 Git head 和独立写入范围为准。

## Team Kit 逐路径

| 固定路径 | 上游契约 | Kit 落点 | 分层 | 最小处理 | 验证条件 |
| --- | --- | --- | --- | --- | --- |
| cursor-team-kit/.cursor-plugin/plugin.json | Cursor 1.2.0 插件发现与包内标识 | Kit skills/registry.yaml、agents/openai.yaml、workbench install skills | 正式另有安装机制；上游仅来源 | P3 来源登记，不移植 Cursor 清单 | 逐精确 ID 对照正式 registry、宿主加载与项目级排除 |
| cursor-team-kit/LICENSE | MIT 许可和原作者声明 | THIRD-PARTY-NOTICES；4497fe4 差异清理来源；第六批两 Skill 的安装许可 | 正式和暂存按各自来源路径 | P0 保留许可出处，不重复添插件 | 比对固定 Git blob 与有效声明；校验获批安装包包含声明 |
| cursor-team-kit/README.md | 团队工作流功能索引与安装说明 | docs/maintenance/pstack/reference-pack/host-capabilities.md | 正式宿主映射，暂存更新精确 ID | P3 只保留映射和来源 | 文档区分 Kit、待审、外部宿主三类，不把示例当入口 |
| cursor-team-kit/agents/ci-watcher.md | 当前分支绑定 PR，观察 PR attached checks，失败回报链接及证据 | feitato-mode/playbooks/babysit.md → references/pr-state.md → scripts/watch-pr/watch-pr | 正式首查；第五和第七批 head/base、恢复修订待审 | P0 收口既有实现，不迁 Cursor Task 角色 | 已合并公开 PR 首查有据；开放 PR 真实 CI 变化和授权唤醒、当前 head 严格对照才算联测 |
| cursor-team-kit/agents/thermo-nuclear-code-quality-review.md | 专席读取同版 diff、文件和质量 rubric | feitato-challenge-design-changes、feitato-coordinate-parallel-work、Feitato Worker | 正式有角色协议，同义热核席缺 | P2 仅按明确需要接可选只读 rubric | 同一 head 下独立席读同一简报，保留关键发现与误报反例 |
| cursor-team-kit/assets/avatar.png | Cursor 插件展示图 | Kit 新 Feitato 无此图分发 | 无运行依赖 | P3 不迁 | 确认安装仰赖文字身份而非插件图 |
| cursor-team-kit/rules/no-inline-imports.mdc | Cursor repo 特定的顶层 import 写法 | 项目 lint/AGENTS；feitato-apply-typescript-practices 只涵盖相关 TS 契约 | 部分覆盖，无 Kit 全局同规则 | P3 按目标项目现有 lint，不加全局义务 | 真实项目多入口用例与 lint 确认动态 import、延迟加载例外可用 |
| cursor-team-kit/rules/typescript-exhaustive-switch.mdc | Cursor repo exhaustive switch 规则 | feitato-apply-typescript-practices；各项目 TypeScript/lint gate | 正式有 TS 做法，语言规则由项目决定 | P3 按实际 union 职责复用，不复制 .mdc | 增加 union 变体实跑类型校验，应覆盖缺分支且不影响浏览器/Node 边界 |
| cursor-team-kit/skills/check-compiler-errors/SKILL.md | 运行项目构建和类型校验，保留实错 | Feitato 正式验证门禁；项目构建/类型检查；Workbench 只验 Kit | 正式可组合 | P3 保留项目默认命令，不拆专 Skill | 同一根、配置与产物运行真编译；区分既有错误、此次回归与宿主缺项 |
| cursor-team-kit/skills/control-cli/SKILL.md | 真实交互终端绑定、操作与取证，缺项停点 | skills/feitato/feitato-control-cli；Mode、Bug Fix、Runtime、Shipping | 第六批已发布，项目可直接安装；Feitato 调用方仍待审 | P0 接续现有调用，按目标 PTY 取证 | tmux 真 PTY 已验；管道不得替代交互，获准实际 TUI 复跑输入、缩放和输出 |
| cursor-team-kit/skills/control-ui/SKILL.md | 绑定实际浏览器、IDE 或 Electron 实例，操作后核结果 | skills/feitato/feitato-control-ui；Mode、Prototype、Visual Parity、Shipping | 第六批已发布，项目可直接安装；Feitato 调用方仍待审 | P0 接续现有调用，按目标操作面取证 | Chromium 点击与无障碍状态已验；目标项目 IDE/Electron 驱动、实例身份和授权另核 |
| cursor-team-kit/skills/deslop/SKILL.md | 最小清理本次差异，保留所需防护与既有行为 | feitato-mode/references/clean-code-diff.md；Mode、Opening a PR、Autopilot Full | 4497fe4 已发布并绑定来源 | P0 直接用已发布内部 Reference，不复制为 Skill | 既有实测覆盖父 PR base、仅备稿跳过、改动类型和暂存隔离、非授权停点 |
| cursor-team-kit/skills/fix-ci/SKILL.md | 定位失败的 PR 检查、回读日志并按授权修根因 | Babysit check/drive、PR State、Bug Fix、watch-pr | 正式有诊断读路；第五批补当前 head 和陈旧 base | P0 由已存在 route 承接，不新增独立写入口 | 对同一 head 检查和外部链接查真实错误；只读与修复权限分开 |
| cursor-team-kit/skills/fix-merge-conflicts/SKILL.md | 在可控范围确认与解冲突，验证构建和测试 | Shipping、Autopilot Full 的 stale base/rebase 门禁与项目 Git 规范 | 正式有放行和冲突停点，非交互配方未独立 | P2 只在有重复真实用例时提小配方 | 夹具验证保存双方行为、有效项目测试、受限写入；怀疑需人裁决时停 |
| cursor-team-kit/skills/get-pr-comments/SKILL.md | 查询既定 PR 评论并总结，回指来源 | PR State；references/bugbot-triage.md；当前 GitHub 工具的 review 列表、threads | 正式路由＋当前工具能力，不承诺所有 forge | P0 复用现有只读入口，不另造统一查询 | 同一 PR 分页，区分人工、Bugbot 与其他来源；仅查时零状态变化 |
| cursor-team-kit/skills/loop-on-ci/SKILL.md | PR checks 持续回读同次改动，诊断与修复交替 | watch-pr + Babysit/Autopilot；正式宿主事件 | 正式可首查，待审 Watcher 与恢复规则强化，Kit 真实唤醒条件未齐 | P0 收口现有 watcher/宿主事件，拒绝另起盲循环 | 验证等待确实醒回同 PR，换 head 停住旧证据，timeout 有恢复回执，未授合入时不合入 |
| cursor-team-kit/skills/make-pr-easy-to-review/SKILL.md | 只整理差异阅读与历史，改写前先获准，前后树可核 | Opening a PR + feitato-review-technical-docs + 略过清理的备稿分支 | 正式部分覆盖；history tree 证明是可选动作 | P2 重复出现时只补前后树摘要配方 | 实际先后 tree 一致、核心/机械差异清晰、未获准时不改写或推送 |
| cursor-team-kit/skills/new-branch-and-pr/SKILL.md | 新分支工作后开 PR，区分范围与授权 | 工作区绑定 + Feature/Bug Fix → Opening a PR | 正式路径覆盖 | P3 复用正式路由 | 隔离 worktree、目标 base、命名、项目门禁及创建授权实际可辨 |
| cursor-team-kit/skills/pr-review-canvas/SKILL.md | 读 GH PR 及差异生成按重要性分组的交互走查 | Feitato review evidence/中文交付；通用本地 HTML 或获准可视呈现 | 正式无交互式 PR Canvas 同等入口 | P2 有真实大 diff 需求才实现展示层；同类 top-level Canvas 不合并成两套 | 只读 PR 与长 diff/rename/删行/保密分支，核渲染转义和文件范围 |
| cursor-team-kit/skills/pr-review-canvas/renderer.js | 模板交互与 diff 呈现 | 无现成同 JS 实现；可以通用离线渲染 | 未迁 | P3 仅当通用展示缺必要交互时选最小逻辑 | 本机 HTML fixture 的键盘阅读、移动代码和恶意 diff 仅当数据测试 |
| cursor-team-kit/skills/pr-review-canvas/styles.css | Canvas 布局样式 | 通用 HTML 样式，无需另做 Skill | 未迁 | P3 默认不迁 | 若另做展示层，核键盘/缩放/差异可读性 |
| cursor-team-kit/skills/pr-review-canvas/template.html | 可注入的 HTML 壳 | 本地报告 artifact 可直接交付 | 未迁 | P3 默认不迁 | 若实现，验不把 PR 内容当 HTML 或可执行脚本 |
| cursor-team-kit/skills/review-and-ship/SKILL.md | 评审、测试、选择性提交、推送和 PR | Opening a PR、独立 verifier、Babysit 分流和 Shipping | 正式有路由；待审规则补证据和状态条件 | P0 沿现有职责接，勿把评审授权解释成合入授权 | 测试先于收口；实际写入获准；Shipping 逐条校验目标 trunk、head/CI 和合入回读 |
| cursor-team-kit/skills/run-smoke-tests/SKILL.md | 按真实项目 Playwright/应用烟测定位失败 | feitato-create-verification-skill、项目验证命令；已发布的 feitato-control-ui | 正式可创建维护 harness；真实 UI 验收仍需目标项目 | P2 只保留真实启动、操作及清理的项目配方 | 用目标应用、正确实例、种子数据；错误窗口反例；确定清理无残留 |
| cursor-team-kit/skills/thermo-nuclear-code-quality-review/SKILL.md | 高强度可维护性审核与发现清单 | feitato-challenge-design-changes 及非作者 verifier；Thermos 同路径 rubric 同 blob | 正式有机制，未接专属 rubric | P2 从实际失败提最小附加 rubric，不造重复 Agent 角色 | 同一候选独立阅 diff，使用已授权来源；删冗言/行数背离等不硬判真实问题 |
| cursor-team-kit/skills/verify-this/SKILL.md | 可证伪声称；同环境基线与 treatment；原工件对比和三态 verdict | principle-prove-it-works；feitato-create-verification-skill；feitato-verify-benchmarks；控制面 staged | 正式有原则、harness 与性能边界，未见通用三态同条件对照入口 | P1 优先验证薄通用对照 Reference 是否补缺；仅多消费者需独立入口才注册 | 同样数据/命令/环境、预测阈值、实际副作用，证据受污染或缺基线须 INCONCLUSIVE |
| cursor-team-kit/skills/weekly-review/SKILL.md | 按作者汇总一周提交、按研发主题整理 | Recall 授权历史只覆盖部分；项目 Git、Feitato Recap | 正式有相关能力，非等价专门入口 | P2 有重复周报需求才做只读配方 | 按时区、作者/仓库范围复核实际提交，去掉无授权历史和归因歧义 |
| cursor-team-kit/skills/what-did-i-get-done/SKILL.md | 按用户指定时段汇总自己完成的提交 | 项目 Git、feitato-recall-work-context 与 recap 按各自语境 | 部分覆盖 | P2 与 weekly 共用只读归集，勿注入聊天全史 | 实查时间窗和作者，核 PR 与回滚、未发布处理 |
| cursor-team-kit/skills/workflow-from-chats/SKILL.md | 从已授权聊天提炼跨场景习惯，建议可执行规则 | feitato-capture-working-style + feitato-reflect-session + Governance | 正式有显式提案和精确授权后的写入 | P3 复用守权限版本，不移植自动读文件或写用户配置 | 同一工作区多段证据、单次偏好反例，先展示拟议版本与落点，实际批准后才写 |

## 依赖图与 Codex 接线

| 来源 → 依赖 | 实际读取点 | 可移植决定 |
| --- | --- | --- |
| dyl-stack → Pstack | dyl-mode/SKILL.md L18–20、L40–42 | 沿 Feitato Mode 取确切 Playbook、原则和授权。只单独验证确需的 root-cause、可逆原型或交付门禁。 |
| dyl-stack → Team Kit | dyl-mode/SKILL.md L20、L43；dyl-ready-pr L48 | Clean Code Diff 已在包内；控制入口已发布；verify 通用对照待补。原安装依赖改核项目的实际入口。 |
| dyl-stack → Thermos | dyl-review/SKILL.md L19、L35；dyl-ready-pr L17 | 深审用双席 Thermos 及 Cursor Bugbot。Codex 本地验证用现有 verifier 角色、同版 diff 和获准只读资料，缺专席单列。 |
| orchestrate → cursor-sdk | orchestrate/SKILL.md L9–15；scripts/package.json；plan/state schemas | 保留任务/base/dependencies、attempt、分支与有效 handoff。Cursor Agent ID、密钥、分支上拉、Slack 和 Andon 属各自适配层。 |
| harness → pstack | scripts/generate-pstack-harness-trees.mjs | 541 路径是生成镜像。用正式 Kit 安装与对照，记录 Claude 实际读到的入口。 |

当前桌面工具提供创建线程、按实际 ID 等待及消息接口。接口存在只证明可调用。新会话须用户显式要求，当前子任务优先会话内协作工具。项目绑定宿主、身份与权限。Kit Multica 工作入口已有 request-id、同输入去重、目标检查和读回，仍按实际项目绑定使用，ID 不与 Codex 原生线程互换。

### Orchestrate 的复用边界

固定树的 Orchestrate 有 84 条路径。它用 `@cursor/sdk` 派 Cursor 云 Agent，由本机命令重对计划、状态和 Git。Codex 暂沿现行 Feitato 派工与回执接线。下面三处与当前恢复问题直接相关。

| 上游路径（相对 `orchestrate/skills/orchestrate/`） | Codex 保存位置及约束 |
| --- | --- |
| `schemas/plan.schema.json`、`schemas/state.schema.json` | 任务、依赖、预期 base 和实际候选留在项目任务记录，工作区与线程 ID 绑定。角色或线程 ID 变更须实际重核，避免把新会话当成原领取。 |
| `scripts/core/branches.ts`、`scripts/core/handoff.ts` | 在现有 Worktree 与 Worker 回执中保留实际分支、候选和证据。继续前回读 Git；head 或 base 已变时暂停依赖旧证据的动作。 |
| `scripts/core/loop.ts` | 上游保存检查点后另行重启。Kit 用项目任务记录与 Session Pickup 保存恢复点，已实测 Codex 按持久线程 ID 接续。Cursor Agent 管理、评论队列、Slack 和 Andon 留在原适配边界。 |

本地多工作区接续先核同一任务回执里的原线程、原回合、实际 checkout、分支、base 和候选提交。遇到回执缺失、身份失配或 Git 状态变化，停在续跑前。使用迁移审阅窗口时，由同一个总控 checkout 调用预约和回执命令。现有锁按调用目录落地，各业务 worktree 给同一台账发预约会各自取得锁。本机真实两个 Git worktree、两条 Codex 持久线程和同一总控的双进程预约已验，只有原线程继续一次。外部写入、目标云事件和其停止通道按实际宿主另验。

## 各目录优先级

| 目录 | 优先级 | 来源职责 | Kit 接口或落点 | 最小迁入和验证 |
| --- | --- | --- | --- | --- |
| pstack | P0 | 固定 554 路径，Feitato 模式、原则和 Playbook | 已发布 Feitato 和第六批控制入口；其余待审；554 路径台账 | 保留本轮冻结基线，发布后核备案与真实宿主分支 |
| cursor-team-kit | P0/P1 | 既有直接依赖和验证/发运工具 | 清理、watcher 与两条控制入口已发布；Verify This 通用缺口 | 沿精确引用核承接；只补同环境证据契约，不复制整个插件 |
| dyl-stack | P2 | 在 Pstack 之上增加个人工作门禁、短 PR review 与 Figma 验收 | Feitato Mode 路由，Design 及 Visual Parity；无 dyl-mode 等价入口 | 选择一个可测失败病例验证额外门禁收益；确认 Figma MCP 权限、产品驱动和授权，个人整套风格不自动迁入 |
| thermos | P2 | 按 diff 和角色分深度评审，可选 take-the-wheel 及准备合入 | Feitato 独立 verifier、Challenge、Shipping；无 Thermos 专用席 | 只移植能补漏的 rubric，验证同版、盲读与误报；评审交付不触发合入 |
| orchestrate | P1 | 树形规划、隔离分支、持久状态和结构化回执 | 当前 Codex 桌面线程工具、Git worktree，另有 Kit Multica adapter 所属工作流 | 先做本地同一 run 恢复、取消和幂等回读；外部写入和自动唤醒按授权另验 |
| cursor-sdk | P3 | 固定 Cursor agent API、认证、stream 与错误语义 | 现行 Codex + Kit 宿主入口；无 Cursor SDK 依赖 | 只把 portable 能力表移交给 Codex 接线，遇明确 Cursor 产品需求才核实际 SDK |
| advisor | P2 | 间隔请强模型看简报及完整 transcript | Feitato 派工与回接、Challenge、跨厂商 Eval | 若有独立意见需求只给精简获准材料；主线程持有裁决，检查隐私与厂商真实独立 |
| agent-compatibility | P1 | 检查启动、实际验证和文档可用于 Agent | Kit validate_skill_layout、workbench doctor、Governance；业务代码 startup 未同等全覆盖 | 验证一个真实项目入口与一组假正、缺认证用例；只迁新增启动/验证探针 |
| cli-for-agent | P1 | 可无交互 CLI、JSON 输出、可行动错误、幂等和 dry-run | Kit workbench/治理入口、已发布的 Feitato control-cli | 优先作为设计准则，新增工具才用同一 CLI 空权限、dry run、已执行重试回归验证 |
| continual-learning | P3 | Cursor Stop hook 读取增量会话并更新 AGENTS.md | 正式 Capture Working Style＋Reflect 显式提案 | 不启用自动写，若有请求仅做获准索引、水位和提案隔离 |
| create-plugin | P2 | 生成 Cursor 市场插件布局与 manifest | Kit Governance 脚手架和 Skill registry；Codex plugin 是不同部署入口 | 项目确需插件再按真实目标 IDE manifest 验证，只带需发布的 runtime |
| docs-canvas | P3 | 把文档转 Cursor 可导航 Canvas | Kit Markdown、diagrams 或获准的本地交付 | 已有报告够用；只在读者有交互需求时验证静态链接与离线查看 |
| pr-review-canvas | P2 | 按重要性显示 PR diff，提供核心/机械分组与解释 | 本地审阅稿及 GitHub PR 只读资料；无一比一 Canvas | 只按真实长 diff 需要复用一套渲染层，CSS/JS/模板以 Team Kit 文件为参考且检验转义 |
| grok-voice | P3 | 实时 STS/STT/TTS 与日志驱动的声音应用开发 | Kit 有视频读取而无该实时接入；不等同 | 需明确音频产品、密钥与目标宿主验证再评估 |
| origin-apps | P2 | Origin API 与 GitHub App 迁移；先取当前规范 | Feitato PR State 含 Origin 分流，但无此 API 应用开发包 | 常规 PR 操作复用现有适配；真有 App 转源时先核该宿主当前规格与授权 |
| ralph-loop | P3 | 循环喂同一提示的持续工作模式 | Feitato Autonomous Run、已授权宿主继续/停止 | 只保留同任务、可核退出谓词、停止和重复执行检查；不放行无限独立循环 |
| teaching | P3 | 学习路线、实践与复盘 | Feitato Teach Code 解释软件，未涵盖教学课程 | 只有学习设计任务才采用独立能力，测实际课程成果与来源 |
| harness | P3 | 生成的 Pstack Claude Code 宿主树，固定 541 | Kit 复用工作台多宿主安装；Claude 账号行为需真实会话 | 按正式源码生成和安装，完整对照叶文件，避免双副本漂移 |
| schemas | P3 | 插件及 marketplace schema | Kit harness/schemas 下正式 registry 校验 | 保留现有契约，只有新发布格式时加 host 专用最小校验 |
| scripts | P3 | 插件验证、Pstack 文档检查、Claude 镜像生成 | Kit scripts/harness、Governance、./workbench | 有回归才复用单个检查，勿复制专用生成器 |
| .github | P3 | 同 upstream 市场验证 CI | Kit 现行 registry、布局和项目级安装校验；正式 Git 树无 GitHub Actions 工作流 | 要发布时匹配 Kit 工作流门禁；由实际任务范围决定 |
| .cursor-plugin | P3 | Cursor marketplace 目录 | Kit registry 与审阅层入口 | 仅数据来源，目标 host 独立验证 manifest |
| .claude-plugin | P3 | Claude marketplace 目录 | Kit Claude 项目安装路径 | 只看真实已安装集合，市场目录不作为 Kit registry |
| 根 .gitattributes、.gitignore、README.md | P3 | 上游 Git 和目录约定 | Kit 仓库规则与官方资料索引 | 逐文件登记来源，沿用 Kit 的本地配置和生成目录边界 |
| third_party | P3（按任务再提升） | 142 个供应商目录、853 条；多以 manifest/MCP/说明为主 | 优先本会话已授权 app、Kit tools/runtime 或项目已有客户端 | 不批量迁；查确切子包许可、MCP URL/目标、授权和一条安全只读用例；逐子树见 TSV |

**HoneyFS。** 固定上游、当前本地插件 HEAD 与实际检出均没有匹配路径或已查文本引用。该检出两条既有 Pstack 修改也未命中。保持未定位，等确切仓库和路径再查来源、许可与使用必要性。

[第三方逐目录清单](third-party.tsv) · [Team Kit TSV](team-map.tsv) · [上游目录优先级](priorities.tsv)

## 新增去重与可选依赖

### Thermos 的移动与恢复

| 固定路径 | 真实关系 | Kit 处置 |
| --- | --- | --- |
| cursor-team-kit/agents/thermo-nuclear-code-quality-review.md | 5080d38e 的移动来源，6e3d2ea5 又恢复 Team Kit 入口 | 保留来源，不注册第二席位 |
| thermos/agents/thermo-nuclear-code-quality-review-subagent.md | 移动后的角色，命名和正文有实质差分 | 如真要深审，选明确项目角色，核同一 head、职责、输入授权 |
| cursor-team-kit/skills/thermo-nuclear-code-quality-review/SKILL.md | 经移动与恢复，固定树与本机 HEAD 都有，blob ac76a2bc… | 同一份质量 rubric 只登记一次 |
| thermos/skills/thermo-nuclear-code-quality-review/SKILL.md | 与 Team Kit 的 Skill 字节相同 | 优先记录 Thermos 调用链，Kit 现有 Challenge 与 verifier 负责执行 |
| thermos/agents/thermo-nuclear-review-subagent.md 与 thermos/skills/thermo-nuclear-review/SKILL.md | 另一个正确性/安全评审职责 | 与质量席分责，只有受邀深审才试实际独立证据 |
| thermos/skills/thermos/SKILL.md | 深审编排及附加模式 | 按现有 Feitato 派工、回接和 Shipping 各自的授权执行 |

本地所有 refs 还可见 21584169 的中间 PR 收窄，但它不是固定提交的祖先。固定树不能总结为 Team Kit 已删除两个入口。

### 一项 PR 走查能力，两种实现

| 固定路径 | 实际驱动与资产 | 最小决策 |
| --- | --- | --- |
| pr-review-canvas/skills/pr-review-canvas/SKILL.md | name 为 pr-review-canvas，先读 Cursor 内置 Canvas Skill 和 SDK。借宿主组件呈现按重要性重排的 PR diff | 仅有真实目标 Canvas SDK 且用户需要这种呈现时采用该线路 |
| cursor-team-kit/skills/pr-review-canvas/SKILL.md | 同名但不同 blob。由 gh 取数据、本地装配 HTML，内带 renderer.js、styles.css、template.html | Codex 有真实交互长 diff 场景时先评估此自包含实现，可离线审查输入转义与展示 |
| cursor-team-kit/skills/pr-review-canvas/{renderer.js,styles.css,template.html} | 三条只在 Team Kit 的固定路径。移动代码高亮和普通 HTML 模板 | 作为一项能力的可选运行资源，不单独注册 |

当前无新走查需求，保持两种实现为参考。将来只在确定实际宿主和一份长 diff 后选择其中一个。Codex 可用统一拟定 ID feitato-pr-review-canvas，验实际 PR 的只读绑定、rename、删行、移动、键盘可读性和外部内容转义。审阅稿中的文本与渲染器的宿主权限分开。

### Dyl 与 Origin

- **Dyl 深审。** dyl-review 的深档增加 Thermos 两席和 Cursor Bugbot，浅档无需 Thermos。dyl-ready-pr 自身要求 Pstack、Team Kit 与 Thermos，复用 Babysit。Kit 的现有 verifier 工具与角色只在实际授权和可用情况下承担相应证据。
- **Dyl Figma。** build-figma 额外要求 Figma 插件、已接通的 MCP、实际设计节点和 Team Kit 控制。我方若做同类任务，先证明 get_design_context 与截图可用，再绑定本项目真实原生组件和控制驱动。视觉判断需实际 Figma baseline 与同态产品截图。用户未提出真实 Figma 目标时保持文档映射。
- **Origin。** 固定 Shipping L5 默认 gh。origin 可执行且能解析此仓库时，本轮同一 forge 走 Origin。Origin 探测失败且已确认是 GitHub 时用 gh 并记录，仓库或 forge 仍不明时停。Kit 已发布 PR State 和 Shipping 分支参考已有这条选择和结束回读。现场 PATH 找到 gh 2.105.0，origin 匹配为零。只查了版本与 gh pr view 帮助，结论限这台宿主。
- **origin-apps。** 固定 9 路径是 manifest、许可、Origin API 与 GitHub App 移植指导。没有可执行 CLI 路径。它不会补 Shipping 的 origin 命令。遇到真正 Origin App 需求才核目标 API、授权方式和只读实际响应。

### 精确五个小插件

| 固定目录 | 已有 Kit 接口和正证 | 差异与最小处理 |
| --- | --- | --- |
| continual-learning（8） | Capture Working Style 与 Reflect 都按已授权 transcript 提炼。已有两面测试证明提案、仅临时生成和明确批准后的项目副本写入能区分 | Stop hook 自动写 AGENTS.md 是额外机制。保留手动能力，用户确实提出自动维护存储时才核只读水位、追加去重、失配和审批 |
| advisor（14） | Challenge 接具体设计或改动并找独立可复查反证，Configure Role Models 核实际账号可用。Feitato 模式管理各席权限和回接 | Cursor 会话状态、失误后自动触发和全量 transcript 传递有独立权限。具体咨询时复用独立 brief 与实际有权的不同模型，未新增全局 hook |
| agent-compatibility（10） | Workbench doctor 与 harness 主要查 Kit 自身组件和安装一致性，验证 Skill 能给产品一个实际 harness | 原文另评冷接手、局部验证与文档指向是否一致。本轮只对这三者的诊断边界给窄候选。固定 scanner 是包外调用，未下载 @latest 或给虚拟总体分 |
| cli-for-agent（4） | 当前 Workbench 和 Multica 已有明确命令帮助、幂等 request-id 与结果回读。正式治理与获准的项目 CLI 门禁继续有效 | 现有命令能作为例子。团队确需新增机器可读 CLI 时检查非交互帮助、stdin/stdout、明确错误、dry-run 无副作用、重试幂等。语义设计与 Control CLI 的真实 TUI 验收分开 |
| ralph-loop（10） | Autonomous Run 在已给范围内推进到原可核判据，暂停和 Session Pickup 管真实停续，同任务记录由 Progress 维护 | 上游每个 Stop 再发同句、可默认无限次。沿已发布有限判据与授权机制，继续核真实事件能否回到同一任务，不启用额外 hook |

Agent Compatibility 候选只针对已有工具可能遗漏的「文档启动失败而实际有可用替代」这一差异。隔离夹具的两个项目是同一程序。实际启动、各自 loopback 端口的应用就绪响应与局部验证均取回。第二份 README 的旧参数失败，正确入口实际启动，结果分别保留。佐证只限定本机小型夹具，用户实际需要此类审计时再确认任务首读和范围。
