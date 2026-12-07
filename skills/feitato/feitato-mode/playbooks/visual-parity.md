### Visual parity

当前执行者负责逐像素等价，以冻结的 baseline 为规格，用图像 diff 验收。

1. **冻结本轮 baseline。** 在任何迁移前，用视觉回归 harness 截取待迁组件的各个状态。对齐两套实现时也截取目标实现的对应状态。截图或 harness 未就绪，停在迁移前，等价待证。
2. **守住固定验收口径。** 冻结后禁止修改 harness 或 baseline，禁止为通过 diff 重构组件。发现冻结输入有变动或怀疑 baseline 有误，立即停下请操作者裁决。
3. **先迁共享原语，再逐个迁移组件。** 共享原语完成后才迁依赖它的组件。获准并行时，先按 `references/principles/separate-before-serializing-shared-state.md` 拆开写入，每个组件一个 owner，各用独立 worktree。
4. **按组件复验到零差。** 驱动实际渲染入口。UI、IDE 或 Electron 用 `$feitato-control-ui`，交互 CLI 或 TUI 用 `$feitato-control-cli`。按相同状态、视口及其他影响像素的条件，与该组件的 baseline 做图像 diff。截图不可比时，先恢复相同条件再取证。任一状态非零即失败，定位像素差、修正实现，并用冻结的口径复跑，直到各状态零差。
5. **按组件或安全批次交接 PR。** 对通过的组件逐个或按安全批次，从 Skill 根完整读取 `playbooks/opening-a-pr.md`，按该流程及授权办理 PR。

**回执。** 列出已迁移组件、各自的 diff 结果、baseline harness 的位置及剩余工作。
