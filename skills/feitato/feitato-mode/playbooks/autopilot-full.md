### Autopilot-full

主会话裁定独立验证的 verdict。每个 PR 由一名 owner 从构建做到获准合入，实际落地的改动须有非作者的验证证据。

1. **确认授权。** 只要计划就交计划。先定本轮获准的队列和动作。操作者保留的事项和队列外 PR 最远到 merge-ready。
2. **派 owner。** 从 Feiteto Skill 根读 `references/pr-state.md`「绑定仓库与 forge」，整批沿用该绑定。按总入口「派工与回接」给每个 owner 可接手的独立工作区。owner 构建，获准开 PR 后通读同根 `playbooks/opening-a-pr.md`，尽早开 PR，让 CI 和机器人评审并行。跟进前通读同根 `playbooks/babysit.md`，用 drive 跟到 merge-ready。Babysit 报需 rebase 时，获准的 owner 按本路线改基并发布。

   **报告 code-ready head 和自验证据。** 发送 code-ready 前，从当前 Skill 根读 `references/clean-code-diff.md`，核对并清理本次差异，再用 `$feitato-review-code-comments` 审注释。rebase 到当前 trunk，用 PR 或远端仓库引用及完整 commit ID 报告 code-ready，再自验实际候选。候选变化时更新交接，能从原生 PR 或 CI 回读的字段直接引用。自验、当前 CI 和 Babysit 完成后交 merge-ready 回执。修复期间沿用该 base，除非 trunk 引入冲突、导致 CI 失败或已知同时改同一文件。推送 code-ready 或需 verifier 的后续 head 前，在已提交的 head 跑改动路径的检查。

   **留下可接手的记录。** 获准后尽早推送，用 `$feitato-record-task-progress` 在主会话可读处留决策记录。每个单元发布后再做下一个。派工人记录每个 agent 的 ID、状态及同类历史运行得出的失联阈值。只强推自己的分支，用 `--force-with-lease` 绑定自己最后推送或接手时核实的 SHA。发现他人推送，停写并上报。
3. **从 trunk 并行推进。** 各 PR 单独以 trunk 为 base，分别落地。有实际依赖时，由主会话先定顺序。Full 等前置落地并复验后再推进依赖项。需要基于父 PR 验证后移交时，按总入口选 Autopilot-stack。
4. **验证 code-ready SHA。** 用 `$feitato-coordinate-parallel-work` 派未参与实现的 verifier，复跑门禁、按操作面用 `$feitato-control-ui`、`$feitato-control-cli` 或任务指定的驱动实跑关键行为，并审 diff。全套只在 code-ready 和新增行为、重设计或新增大 diff 时跑。换 head 或沿用 verdict 前，按 PR 状态「验证证据与换 head」判定核验范围。主会话查到现场记录并复核 merge-ready 回执后才裁定。

   **以证据判阻断。** 按 PR 状态「首查、等待与阻断」判定，用当前 head 的失败运行或本次改错的发布文档行举证。其余发现列为后续事项。
5. **按落地结果放行 owner 合入。** 独立核验各项启动后，获准的 owner rebase 到当前 trunk，报告新 head 并等该 head CI 绿。核对下文的 trunk 影响后，才按 PR 状态「放行与落地回读」放行 owner 合入并回读结果。

   **判断 trunk 漂移。** 合入前 fetch trunk。冲突、双方同改文件或检查定义变化使落地版本未经验证时，rebase 并等新 CI。验证合成结果时，用当前补丁和刚 fetch 的 trunk。双方同改锁文件，只有合成结果的 frozen install 通过且本 PR 改动的包解析与 head 一致，才免因此 rebase。若 trunk 改了补丁的调用方或依赖（含版本），在合成结果上跑补丁检查，通过才放行。无影响则继续。合入准备后若需要第三次 rebase，停下交主会话排定顺序。
6. **处理门禁例外。** 按 PR 状态「放行与落地回读」处理放宽门禁、禁用或 soft-fail 检查及 forge 审批。需要本次会签时，owner 留会签定位供 verifier 核对。

   **定时审计委派。** 操作者明确启动后用获准的宿主唤醒每小时审计，直到委派清空。每轮重读 trunk 上的本路线。head 或 agent 漏报由该项负责人补记。逐一查到叶级，以实际副作用判断。等待主会话或操作者答复时处理请求。其余 agent 报错、无法开轮次或超阈值无新动作即卡死。owner 到首轮既未推送也未记进度，同样判卡死。立即派替补，无需等旧 agent 停完。仅有影响操作者的变化时用 `$feitato-recap-session` 汇报。
7. **收到 hold 立即停写。** 立即通知每个 owner 零写入。各 owner 向主会话回报进展，保留简报，等操作者解除。

**回复。** 用 `$feitato-recap-session` 交各 PR 状态与 verdict、实际合入、会签及理由、待操作者决定事项和暂缓的后续事项，附 PR 与工作记录链接。
