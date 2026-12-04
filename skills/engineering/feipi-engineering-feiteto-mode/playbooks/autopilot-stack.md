### Autopilot-stack

主会话协调各 PR 验证，验完交操作者合入。从同版 Feiteto Skill 根通读 `playbooks/autopilot-full.md`，按下列例外执行。

1. **按依赖选 base。** 仅确有依赖时以父 PR 分支为 base，开 PR 按 `playbooks/opening-a-pr.md`。报告 code-ready head 前，根 PR rebase 到 trunk，上层 rebase 到直接父分支。下层换 head 后 restack 上层，`git patch-id` 未变且原验证仍覆盖时沿用 verdict。
2. **验完移交。** 任一 PR 的当前 head 尚未验过或 CI 未绿时，整组继续核验，禁止单条移交。全部达标后停止推进，整组交操作者合入。每次循环唤醒都写明本文件路径并重读，所有执行者禁止合入。移交后，收到操作者指示才能再推送。

**回复：** 逐条列 PR 和 verdict。整组仍待验时，只报各条的进度和缺项，各条都标为待整组移交。
