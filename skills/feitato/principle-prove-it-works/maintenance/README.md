# 维护入口

从 `cursor/plugins` 的 Pstack 迁入。固定提交为 `41e400932eca14f289e7db717a70455256b6d388`，原入口为 `pstack/skills/principle-prove-it-works/SKILL.md`。[仓库根目录的第三方声明](../../../../THIRD-PARTY-NOTICES)保留该提交的 `pstack/LICENSE` 原文。目标沿用正式调用 ID `principle-prove-it-works`，保留显式调用语义，按 Kit 默认安装范围分发到用户级。

上游 L3、L9 规定完成前直接验证实际 artifact 及观察方法优先，列出代理证据。L11 规定可行时写可复跑脚本，输出应可见，仅需后续审计时提交。Feiteto Mode 的 Refactoring、Hillclimb、Session pickup 和 Worktree cleanup 指定所核实际产物。

改动后沿上述正式入口核对正常触发、相邻情形和缺依赖时的停点。运行正文不加载本维护目录。

共用概念见[仓库术语表](../../../../rules/global/terminology.md)。
