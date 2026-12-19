# Playwright MCP

用于 Codex CLI 验收授权的网页，例如打开本地开发地址、点击控件并确认操作后的状态。项目已有自动化驱动时优先使用项目驱动。Codex 桌面会话可直接使用已有浏览器能力。IDE 或 Electron 要用能操作目标窗口的驱动。

## 从 Kit 项目启用

确认当前 checkout 已受信任，本机有 Node.js 20 或更新版本、`npx` 和 Chrome。显式启用时 npx 查询 npm 的 latest 版本。从 Kit 项目内启动：

```bash
codex -c 'mcp_servers.playwright.enabled=true'
```

在该会话运行 `/mcp` 检查 Playwright 是否可用，再从网页取初始快照，操作一个控件并核对操作后的状态。结束时关闭本轮浏览器。Playwright 使用无界面的独立浏览器会话。需要登录时使用已有授权的测试账号和项目提供的测试入口。

## 维护

- [Kit 项目配置](../../../.codex/config.toml) 是启动命令、版本和工具清单的唯一配置源。平时保持关闭，只在本次网页验收开启。个人 MCP、登录资料和浏览器状态由本机管理。
- 遇到版本变化时核对 [上游发布记录](https://github.com/microsoft/playwright-mcp/releases)。新开 CLI 会话检查 `/mcp`，复跑「打开 → 快照 → 点击 → 回读」并核对实际所需工具仍可用。
- 如果首次启动受网络限制，在有授权网络的环境预热 npm 缓存后重试。Chrome 缺失时先补齐本机依赖。加载正常但目标打不开时，先核项目实例、地址和 Codex 运行环境。
- 临时回退时在单次会话中指定已验证的 npm 包版本。结束一次验收后，正常启动 Codex 即恢复默认关闭。
