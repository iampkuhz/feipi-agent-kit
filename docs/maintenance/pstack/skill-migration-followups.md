# Pstack 迁移收尾待办

[收尾统一审阅](pstack-unified-review.md)记录待审版本和 IDE 入口。[全树分组台账](pstack-group-review-register.md)和[逐路径台账](pstack-path-inventory.tsv)记录发布状态与固定范围。早期单文件证据见[审阅台账](file-review-register.md)。

正常使用 Codex 暂无新增配置。真实业务验收只在启用对应路线时安排。PR 自动跟进使用已有 CI 的真实 PR，产品控制和性能验收使用获准的目标环境与代表性操作，跨宿主角色和无人值守编排需要先选定实际宿主和任务。

| 事项 | 本轮实测 | 剩余验收条件 |
| --- | --- | --- |
| GitHub PR 门禁（启用后按需） | 正式 Watcher 只读回读两条上游开放 PR，head、base 和状态与 GitHub 一致。第三条没有检查结果，按预期阻断。合成 forge 的完成事件已自动唤醒真实本机 Codex 原会话，并通过同一 Watcher 回读固定队列。 | Kit 首次实际使用无人值守 PR 门禁时，选一条已有 CI 的 PR，观察当前 head 由 pending 变绿后唤醒、换 head 后旧绿失效、固定栈回读合入目标。真实写回须与该 PR 的授权一致。 |
| 实际操作面、性能和运行取证 | Chromium 的两项按下状态先测得各 2,692 像素差，修正后四项全零。报表 CLI 用正式测量 Skill 完成两轮门槛核对，两种实现各交替跑 7 次。Runtime 先核旧证据，再按条件授权用正式 CLI 入口做同进程三态对照，恢复并回收。约 15 MB 的 Trace 由子席约简成可复查 SQL。首轮主会话交付超时，后续只读短回执、SQL 摘要和源码完成接手核证。 | 本机 VS Code 的真实 Electron 窗口已验证编辑保存和集成 PTY 的方向键、Enter。客户产品实例与可比生产负载按实际目标验收。真实 macOS 上的 Codex CLI 已在同一轮完成派工、读取短回执和最终交接。 |
| 纯文本调用的 Feitato 首读 | 隔离项目加上首读规则后，Session Pickup 先核回执，再委派长历史查询。Prototype 在选型后进入 Feature，正式 CLI 自验后才读 PR 入口，实际交付了本地 PR 稿。 | Kit 项目入口加入了实跑过的首读规则。真实宿主的 Trace 已验证先读根入口和起步规约，再读取附带上下文。其他项目需在同类入口落规则后复验。真实宿主的 Prototype 文本调用已核对 Worker 首读，并实跑到 CLI 验收和本地 PR 稿。首轮 CLI 包装进程超时。实际接续同一会话后已正常交付并退出，单轮全流程的退场时限仍需验证。 |
| 宿主身份和多席分工 | 本机 Claude CLI 用已有登录在空项目完成无工具应答。OpenAI 和百炼两席独立运行同一任务，经 Claude Code 的百炼只读评委正确识别匿名反例。Codex 中断当前轮会同时停止探针。 | 启用跨宿主角色或无人值守编排时，在实际宿主用一个代表性任务检查角色、停止、唤醒和交接。 |
| 视频回顾 | macOS AVKit 和 VS Code Electron WebView 已实际播放 H.264 MP4。同一 WebView 的 VP9 WebM 夹具未通过。 | 明确要求在其他客户端内嵌播放时，用该客户端验收。 |
| Statechart macOS 与 Linux | 启动与清理统一走 POSIX 后，macOS 与 Linux arm64 各通过 229 项离线测试，各跳过 10 项需 TLC 的测试。两端另用真实 TLC 复验通过及反例退出码、报告和图，Linux 容器另测被中断后的进程组清理。缺 `ps` 的精简镜像会提前明确报缺。 | 维护 macOS 与 Linux 的本地验收入口和原生 TLC 对照。 |
| 发布与临时迁移 Skill 退场 | Feitato v5 已在 `9f1ccae` 入库，包括原第五至七批的 watcher 和 Playbook 改动。历史架构候选的行为核验及接续改动已随 `a2093dc` 入库，隔离安装及仓库级校验通过。 | 各目标项目需要时通过 Workbench 刷新安装并回读实际加载版本。历史审阅、复验与原工作树仍供核对来源。 |

[本轮实测证据索引](../../../tmp/pstack-grouped-20261205.11ij4iz0/followups.q4gmY8RQ/evidence-index.md)

[真实宿主证据](../../../tmp/pstack-grouped-20261205.11ij4iz0/real-host.2wiKiPyj/evidence-index.md)

[macOS 离线套件](../../../tmp/pstack-grouped-20261205.11ij4iz0/posix-only.jVFHVjlm/macos-offline.txt) · [macOS 原生 TLC](../../../tmp/pstack-grouped-20261205.11ij4iz0/posix-only.jVFHVjlm/macos-native.txt) · [Linux arm64 原生 TLC 和离线套件](../../../tmp/pstack-grouped-20261205.11ij4iz0/posix-only.jVFHVjlm/linux-checks.txt) · [缺依赖反例](../../../tmp/pstack-grouped-20261205.11ij4iz0/statechart-linux.lXgbkN9C/missing-ps.txt)
