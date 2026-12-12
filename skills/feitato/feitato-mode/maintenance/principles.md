# 工程原则和 TypeScript 实践

24 条原则来自 Pstack 固定提交 `41e400932eca14f289e7db717a70455256b6d388` 下的 `pstack/skills/principle-*/SKILL.md`。TypeScript 实践与示例来自同一提交的 `pstack/skills/typescript-best-practices/`。许可见[仓库第三方声明](../../../../THIRD-PARTY-NOTICES)，项目安装随套件分发。

运行入口为[原则索引](../SKILL.md#原则索引)与调用相应原则的 Playbook。原则按独立 `principle-*` Skill 安装；Mode 和 Playbook 按 ID 读取同一正文。同步上游时以 `docs/maintenance/pstack/pstack-path-inventory.tsv` 的独立入口为落点。修改时沿原触发、条件、权限及缺项停点复验。通用原则与 TypeScript 示例分别按命中文件读取。回归用例集中在 `evals/cases.json`。

- [解释实测数字](../../principle-explain-the-number/SKILL.md)。上游 L3、L9–L12 规定测前决策、噪声下限、限制因素、其他解释及结果字段。L14 在性能分支调用 `benchmark-checklist`，在 Eval 分支核实际完成、跨轮次和模型差异以及场景。Feiteto Mode 总入口「实际操作与测量」直接调用 `feitato-verify-benchmarks`，由它规定测前与采用数字前的检查。
- [控制上下文用量](../../principle-guard-the-context-window/SKILL.md)。上游 L3 规定适用条件、批量委派和主会话摘要。L9–L12 规定上下文溢出的后果及限制每阶段文件和轮次。Feiteto Mode 的 Session pickup、Trace forensics、Runtime forensics、Hillclimb 和 Worktree cleanup 各自维护材料读取、派工授权和停点。
- [用真实产物验证结果](../../principle-prove-it-works/SKILL.md)。上游 L3、L9 规定完成前直接验证实际 artifact 及观察方法优先，列出代理证据。L11 规定可行时写可复跑脚本，输出应可见，仅需后续审计时提交。Feiteto Mode 的 Refactoring、Hillclimb、Session pickup 和 Worktree cleanup 指定所核实际产物。

TypeScript 的 branded type 在构造时验证品牌字段，防止混用不同领域的基础值。穷尽检查用 `never` 让新增变体必须处理。
