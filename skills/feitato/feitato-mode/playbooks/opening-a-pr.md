### Opening a PR

当前执行者负责备好 PR，并在获准时打开。其他 Playbook 收尾需要交 PR 时进入本流程。仅备稿时直接执行「写标题和正文」。

1. **整理改动。** 需要整理分支时，从 trunk 派生 worktree，隔离无关改动。依赖父 PR 的后续改动以父分支为 base。通过 rebase 把改动整理成小而可落地的 commits，提交前从当前 Skill 根读 `references/clean-code-diff.md`，核对并清理本次差异。
2. **写标题和正文。** 标题用 `type(scope): subject`，有代码符号承载主要改动时点名。正文是一分钟读完的简报，最多 40 个 Markdown 源码行，标题、空行和链接均计入。按 `## Why`、`## What changed`、`## Scope`、`## Tradeoffs`、`## Blast Radius`、`## Verification` 排列，省略空节。`## Tradeoffs` 只写评审者可能会问的已否决方案。长证据另存于评审者可读的文件或获准发布的 PR 评论，正文附链接。仅备稿时随稿注明已知 base 或待核项，交稿后结束。
3. **绑定仓库和状态。** 获准开 PR 时，从同版 Skill 根读 `references/pr-state.md`「绑定仓库与 forge」，按该节确定仓库、forge、工具和初始状态。操作者或项目明确指定状态时，核对授权和项目门禁。
4. **核对授权并创建。** 开 PR 和发布 head 分别核对授权。禁止工具附带未授权的推送或 fork。授权、目标或状态条件不足时，交本地稿并报告停点。
5. **回读结果。** 创建结果不明时，先在同一 forge 核实有无匹配的 PR。回读时核对仓库、head、base 和实际状态，失配时报告停点。
