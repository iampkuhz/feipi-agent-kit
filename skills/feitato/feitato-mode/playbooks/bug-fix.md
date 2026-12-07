### Bug fix

**主会话负责计划、审查和自验，派 subagents 调查和修复。** 按已加载入口「按任务选推理级别」为各项工作选角色和 reasoning level。

每处交付改动都须有运行证据。撤回被证伪的假设带来的改动，只交证据支持的最小修复。

1. **亲自复现。** 按 matching surface（实际出现缺陷的操作面）选控制 Skill。UI 或 IDE（含 Electron）用 `$feitato-control-ui`，CLI 或 TUI 用 `$feitato-control-cli`。直接操作未触发时，合成触发输入、收紧条件或加 instrumentation 再试。即使调试规约让用户复现，也先用控制能力推进到极限。取得原操作面的 repro 后再实现。确实触达不了目标时，说明具体原因并请用户复现，先停在实现和验收前。
2. **逐轮排除假设。** 用受影响子系统的 trace 和 `$feitato-trace-design-rationale` 查到的 regression 历史提出假设。每轮选能排除最多候选的分界，用运行证据裁决。状态不清就加 instrumentation 或日志，运行时读取。长时间或难解的排查先定可验证退出条件，按宿主可用的事件或心跳唤醒同一任务，推进到有证据的结论。
3. **用运行证据确证机制后定修法。** 跨函数边界时先用 `$feitato-design-code-structure` 定结构。设计有争议时才用 `$feitato-challenge-design-changes` 做 fan-out 取反证。有便宜且明确的本地测试路径时，用 `$feitato-verify-bug-fix-with-tdd` 先实际跑出预期失败，再让修复 subagent 按已配置的修复模型和明确范围实现。测试昂贵、依赖大量集成或路径不清时跳过新增测试，仍须复跑原 repro。
4. **在原操作面自验。** 复跑原 repro，确认它已通过。结果不确定或操作面不匹配时标明未验收，继续有授权的核查。单测只证明覆盖分支的行为。
5. **按可验证顺序编排 commit。** 用 `references/principles/sequence-verifiable-units.md` 编排获准的提交。已有失败 repro 工件可提交时，让它先于修复进入 Git 历史。
6. **交接 PR。** 同面自验通过后，从 Skill 根完整读 `playbooks/opening-a-pr.md`，按该路线和实际授权推进。

**回复。** 写明故障表现、根因、修复和验证方式，原样附上原 repro 修前失败、修后通过的输出。
