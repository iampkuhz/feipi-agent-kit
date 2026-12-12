# 版本与变更记录策略

Skill 的 `agents/openai.yaml` 用顶层整数 `version` 记录自己的版本。影响其使用、触发、分发或维护的变更，当日首次递增 1。当天继续修改沿用版本。与实际目标 Skill 绑定的模板或校验改动也计入当日更新。

在 Skill 源码仓库根目录的 `CHANGELOG.md` 按日期倒序记录。Kit 自有 Skill 写 Kit 的记录，项目 Skill 写所属项目的记录。标题为 `## YYYY-MM-DD`，每个 Skill 当日合并为一行 `- <skill-id> v<version>：<摘要>`，摘要最多 24 个汉字。入口、命令或示例变化时检查 `README.md` 对应内容。
