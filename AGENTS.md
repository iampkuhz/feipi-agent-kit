# Feipi Agent Kit

个人工作台与 AI 工程助手仓库统一从 `./workbench` 进入。保留既有 skills / tools / rules / commands 职责。Mac、Multica、OpenClaw、OpenClash 集成在 `components/`。

## 强约束

1. **中文优先**：面向用户的输出和 Agent 编写的中间产物中的自然语言默认使用简体中文。详见 `rules/global/language.md`。
2. **规则先行**：先遵循 `rules/` 和 `skills/agent/skills/feipi-skill-govern/`，再实现。
3. **职责分离**：`skills/`（Agent 能力）| `tools/`（外部服务封装）| `rules/`（行为规范）| `runtimes/`（运行时框架）。
4. **默认行为优先**。脚本和工具采用适合常规场景的默认行为。仅当现有默认或配置无法满足、调用方确需不同且无法自动判断时，才新增最小的命令行参数、环境变量或配置项。批量安装默认显示下载与安装进度。

## 规则加载顺序

一般任务手工依次加载 `AGENTS.md`、`rules/README.md`、适用规则，再按需读目标 Skill 的 `SKILL.md`。

编写 Agent 指令时，按 `skills/agent/skills/feipi-skill-govern/references/entry-writing.md`「包内执行引用」写仓内路径和必要章节，按渠道要求提供可点击的交付入口。

Pstack/Feiteto 上游核查、迁移或续审时，启用 `$feipi-pstack-migrate-agent-skills-tmp`，从 Skill 根读 `references/intake.md`「接手与开工」。

Feitato/Pstack 交审、回看或重发按迁移 Skill 根的 `references/handoff.md`「交审交付」，以仓库路径和可复核的 Git diff 交付。禁止为交审打开或激活 VS Code、其他编辑器或图形差异窗口。

显式以普通文本启用 `feitato-mode` 时，定位当前项目安装版，单独完整读 `SKILL.md`，再按「选路」单独完整读同版起步 Playbook。读完两份后，首次项目调查、证据访问、写入或测试前补读适用仓规及工具协议，按路线核权。必读项缺失、不可读、身份不符或缺条文时，报准确路径及缺项，停在依赖的决定或动作前。

历史或采样路径先仅作定位。按「选路」处理接手旧会话（Session pickup）、已有采样（Trace forensics，另核附带上下文）及获准的未定方案比较（Prototype）。长轨迹交获准的只读子席。

## 工具使用协议

启动阶段，仅可先做定位和加载启动说明（含工具规约）所必需的只读操作。首次实际操作前必须查阅 `docs/governance/tool-usage.md`。使用低 token 成本的命令组合，禁止一次性读取大文件或全量扫描仓库。

## Skill 路径与平台兼容

- Skill 与脚本不得依赖开发者机器上的绝对路径。由脚本自身位置推导 skill/repo 路径（如 `BASH_SOURCE`、`__file__`、`import.meta.url`）；用户目录、缓存和临时目录从环境变量、系统 API 或显式参数取得。
- 研发环境为 macOS，运行环境为 macOS 和 Linux。Skill 安装和自带校验覆盖这两个平台，兼容 macOS 系统 Bash 3.2、BSD 工具及常见 Linux Bash/GNU 工具。平台专属能力必须探测后使用，并提供可理解的跳过或失败信息。
- 不把 `rg`、GNU 专属参数或其他非基础工具当作隐含前置条件。确需外部依赖时，先检查依赖并说明如何安装。
- 测试通过 `mktemp` 或系统临时目录 API 创建唯一目录，只清理本次创建的路径；禁止写入或清理固定的共享临时路径。
- Skill 治理校验需扫描 skill 的脚本与测试代码；仓库级验收需覆盖 registry 中全部 skills。静态扫描通过不等于已在 macOS 与 Linux 都完成真实运行验证。

## Git 提交与远端同步

- 没有创建 commit 时，不要求推送。
- 一旦创建本地 commit，应在同一任务中推送当前分支到对应跟踪远端，并核对本地 `HEAD` 与远端跟踪分支一致（ahead/behind 均为 0）。
- 提交前精确检查暂存范围，只提交本任务改动；保留工作区中与任务无关的改动。
- 推送失败时先根据认证、网络或分支状态排查；不得宣称远端已同步。确实无法推送时，保留本地提交并明确报告差异和阻塞原因。
- Kit 对每个外围来源仓库只记录一个长期主干，即该仓库的 `main` 或 `master`。外围仓库可在任意分支开发。获准写回时，先获取远端主干，把本次变更合入并验证，再推送主干并回读确认本地与远端一致。

## 完成定义（DoD）

改动须对应用户目标，执行必要验证并报告结果，代码和文档同步更新，遵循 `rules/` 和 `AGENTS.md`。

仓库改动须落到正式工作区，并能从 Git diff 审阅。独立候选用于验证。

## 运行与私有边界

- 通过 `workbench install` 显式发布仓库配置，运行 `workbench doctor` 检查状态。
- 不把旧独立仓库重新作为运行来源；来源记录见 `docs/workbench-plan.md`。
- 私有数据原位保留，恢复遵守 `docs/workbench.md`；数据库停写或使用原生一致性导出。
- 记忆、会话、密钥、登录态和订阅保留在私有位置。换机时手动配置 `~/.env`，项目和文档用仓库外的一次性复制脚本。SSH 密钥、主机记录、设备身份和登录状态留在原机，新机独立授权。

## 用户个人配置

以下文件为用户个人本地配置，必须保持原样，不得修改：

- `.claude/settings.local.json` — Claude Code 本地配置
- `.mcp.json` — MCP 服务配置

## 参考

- [CLAUDE.md](CLAUDE.md) — 详细说明
- [docs/agent-handbook.md](docs/agent-handbook.md) — 操作手册
- [docs/governance/tool-usage.md](docs/governance/tool-usage.md) — 工具使用规范
- [rules/README.md](rules/README.md) — 行为规则
- [skills/agent/skills/feipi-skill-govern/SKILL.md](skills/agent/skills/feipi-skill-govern/SKILL.md) — Skill 治理
