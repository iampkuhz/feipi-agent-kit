# Worktree cleanup · 清理 worktree 和模拟器

当前会话负责审计占用，并按授权清理 worktree 和适用的模拟器资源。只读请求交审计结果。

1. **记录容量并审计。** 记录目标卷的 `df -h`。按 `references/principles/build-the-lever.md` 从 Skill 根运行 `scripts/worktree-audit.sh`，以本次 checkout 和实际 PR base 为输入。仅在目标为远端默认分支时沿用 `origin/HEAD`，否则用 `-b` 指定已核实的 base。按 `references/principles/encode-lessons-in-structure.md` 从 `git worktree list` 取得完整登记路径，排除主 worktree。核对大小、年龄、合入、未提交内容、PR 状态、最近使用会话及建议分组。获准的慢速 transcript 扫描在后台进行。只读审计使用本地引用，刷新引用须另有授权。
2. **核对实际占用。** 按 `references/principles/prove-it-works.md`，从用户或获准的会话接口取得置顶、进行中的会话，逐路径核对。建议为 `safe` 的在用路径也保留。按正确 base 核实合入。squash merge 须核同一 PR 的实际合并状态、目标与 head。保留 head 仍供开放或草稿 PR 使用的路径。
3. **分派近期或存疑项。** 对 `verify-recent-chat` 和其他存疑路径，按 `references/principles/guard-the-context-window.md` 派只读 worker 核获准 transcript 片段，回会话状态、worktree 路径及证据定位。追查活跃或置顶会话的后台竞案、复现所用的同级 worktree。
4. **裁决未提交内容。** `wip:N` 先展示已暂存及未暂存的 tracked diff，等用户裁决。`scratch:N` 逐项列出可丢弃的 untracked 路径。只移除本轮授权内、审计完整、已合入、确认空闲且 head 可从保留引用恢复的 worktree。未提交或 ignored 内容的处置不明确时保留。
5. **逐路径移除并回读。** 动手前重核 Git 登记、head、改动、合入和占用。有变化就暂停该路径，重新裁决。确认当前执行权限覆盖待移除目录和对应的 Git 登记，任一处未确认时留置该项。优先用 `git worktree remove`，保留 branch。需强制移除或只剩获准丢弃的 ignored 构建产物时，先查清失败原因及影响，按实际授权处理。对 `git worktree prune` 先做 dry run，紧贴执行核对完整清单。存在范围外或新变化的登记时暂停 prune。回读目录、worktree 登记、引用及同一卷容量。移除报错或目录与登记不一致时，报告已发生的变化并停在失败项。
6. **按授权清理模拟器和缓存。** 平台支持 `xcrun simctl` 时，分别核对 `--set testing` 中的 XCTestDevices 克隆、默认集的不可用设备、旧 runtime ID 及依赖。整个作用集都获准时才批量处理。部分获准时按获准 ID 操作。需要继续腾空间时，按本轮授权逐项核对占用、归属和恢复方式。Xcode 的 `DerivedData`、`iOS DeviceSupport` 和包管理器缓存各按实际用途判断能否重建。状态备份、工作区快照及仍在用的资源按数据保留，除非本轮明确核准该项。处理后回读清单。

**回复。** 交同一卷前后容量及可确认的回收量、实际移除项，以及每项保留的原因和相关会话或改动。
