# 维护入口

从 `cursor/plugins` 的 Pstack 迁入。固定提交为 `41e400932eca14f289e7db717a70455256b6d388`，原入口为 `pstack/skills/principle-explain-the-number/SKILL.md`。[仓库根目录的第三方声明](../../../../THIRD-PARTY-NOTICES)保留该提交的 `pstack/LICENSE` 原文。目标沿用正式调用 ID `principle-explain-the-number`，保留显式调用语义，按 Kit 默认安装范围分发到用户级。

上游 L3、L9–L12 规定测前决策、噪声下限、限制因素、其他解释及结果字段。L14 在性能分支调用 `benchmark-checklist`，在 Eval 分支核实际完成、跨轮次和模型差异以及场景。Feiteto Mode 根入口「实际操作与测量」及 `references/principles.md`「验证」规定性能双时点与实际目标环境，Kit 配对运行 ID 为 `feitato-verify-benchmarks`。

改动后沿上述正式入口核对正常触发、相邻情形和缺依赖时的停点。运行正文不加载本维护目录。

共用概念见[仓库术语表](../../../../rules/global/terminology.md)。
