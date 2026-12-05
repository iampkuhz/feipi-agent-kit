### Trace forensics

当前会话负责根据已有 artifact 给出诊断。把原件视为固定数据集，只读分析。现场采样属于 Runtime forensics。

1. **识别格式并选工具。** `cpuprofile` 和 `.json.gz` 可用 DevTools 或 trace parser，spindump 用文本工具，`heapsnapshot` 用 heap 分析工具。大 artifact 调用 `$principle-guard-the-context-window`，将解析交给 subagent，主会话只接回约简发现和可回查的依据。缺入口或无法派工时，报告缺口并暂停大工件解析。
2. **先生成可查询数据。** 将 trace 或 heap snapshot 导入 SQLite，按 sample、frame 或 node 逐条建行。数据可查询后再追查原因。
3. **沿证据追因。** 查耗时最多的 frame，沿 call tree 找热路径。从疑似泄漏对象沿 retainer chain 追到 GC root。分析 spindump 时，找出卡在 CPU 上运行或阻塞的线程及其等待原因。
4. **定位源码。** 用 artifact 自带的符号把热 frame 映射到文件、符号和行号。映射缺失时尝试解析符号，原件缺少所需符号时说明缺口。未取得映射的 frame 只作为线索。
5. **验证前后差异。** 已有成对采样时比较前后 artifact，差异支持该机制才记为已确认。只有单份采样或对照未能证实时，报告证据支持的最强假设。
6. **交付诊断并交接。** 交付带证据引用的诊断。原因明确后指出适用的修复路线。原因明确且获修复授权后，按问题类型从 Skill 根完整读取 `playbooks/bug-fix.md` 或 `playbooks/perf-issue.md`，再进入该路线。

**回复**列出 artifact 及格式、约简发现、源码位置或缺口、artifact 路径，以及是否由成对采样确认。只读诊断的 checkpoint 保持单行。

`throughput checkpoint: n/a, read-only forensics`
