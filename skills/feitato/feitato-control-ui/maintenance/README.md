# 维护入口

来源为 Cursor Team Kit 的 `cursor-team-kit/skills/control-ui/SKILL.md`，固定 Git 提交 `41e400932eca14f289e7db717a70455256b6d388`。MIT 许可和著作权见[仓库第三方声明](../../../../THIRD-PARTY-NOTICES)。

Feitato 在实际操作 Web、IDE 或 Electron 界面时显式调用 `feitato-control-ui`。临时探针由项目现有驱动或本机浏览器工具提供。Kit 的 [Playwright MCP 运维说明](../../../../tools/browser/playwright-mcp/README.md) 供维护者核对 CLI 网页备用驱动。本包只分发操作说明和入口元数据。

改动后复验项目中存在匹配驱动、存在相似的非目标窗口、目标或驱动缺失。用实际应用的前后状态闭环，浏览器、IDE 和 Electron 的宿主证据分别记录。
