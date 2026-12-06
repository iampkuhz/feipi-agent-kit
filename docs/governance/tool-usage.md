# 工具使用规范

Codex 与 Claude Code 在本仓库分析或编辑时都须遵守本规范。Codex 按仓库根 `AGENTS.md` 的「工具使用协议」读取。Claude Code 从仓库根 `CLAUDE.md` 的「渐进式加载」找到 `AGENTS.md`，再按同一协议读取。

先窄后宽、局部优先、按需读取、输出截断。禁止裸全量读取大文件或全量扫描仓库。Read 工具一行适用于提供该工具的宿主。用 shell 时按对应操作限制执行。

| 操作 | 默认上限 | 推荐 | 禁止 |
| --- | --- | --- | --- |
| 文件清单、目录遍历 | 50 条，`find -maxdepth` 不超过 3 | `rg --files <path>`、`ls -la <path>`、`find <path> -maxdepth 2 -type f \| head -n 50` | `cat -R`、`find -exec cat`、Read 逐个读目录、裸 `find . -type f` 或 `tree .` |
| `rg` 搜索 | 100 行，超限先用 `-l` 缩范围 | `rg -n <pattern> <path>`、`rg -C 2`、`rg -l` | `grep -rn` 全仓库后 `cat`、大文件 `cat` 后管道 `grep` |
| `sed -n` 行范围 | 100 行，明确需要更多上下文时可扩展 | `sed -n '10,30p'`、`head -n 20`、`tail -n 20` | |
| Read 工具 | 100 行 | 用 `limit` / `offset` | Read 全文读取超过 200 行的文件、连续多次 Read 同一文件的不同部分 |
| `jq` JSON 提取 | 50 行 | 用精确路径，如 `jq '.key'`、`jq 'keys'`。YAML 按局部读取处理 | `cat` 大型 JSON，如 5MB+ session 快照 |
| `tail -n` 日志 | 100 行 | `tail -n 50`，用 `rg -C 5 'ERROR'` 查错误上下文 | `cat` 整个日志文件 |
| Git Diff | 先 `--stat`，单文件不超过 200 行 | `git diff --stat`、`git diff -- <file>`、`git log --oneline -n 10` | 无限范围的 `git diff` 或 `git log` |
| 测试输出 | 100 行，失败详情不超过 20 条 | | |
| Session 抽样 | top 5 文件，每个最多 10 条 message | `find -exec stat` 统计大小、`jq` 提取元数据、`rg -l` 定位 | `cat` 或 Read 整个 5MB+ session 文件 |
