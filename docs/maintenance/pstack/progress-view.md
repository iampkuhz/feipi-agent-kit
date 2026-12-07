# Pstack 迁移看板

[本机进度与下一步](http://127.0.0.1:8896/migration-progress.html) · [本机思维导图](http://127.0.0.1:8896/) · [私有导图快照](https://pstack-entry-mindmap.lissomegull512.chatgpt.site)

思维导图解释上游依赖、Kit 的安装链路和 Codex 选路。迁移看板说明哪些内容已有落点、哪些还在审、下一步由谁做。导图的私有站点保留发布时的快照。

## 导图怎么读

- 从「Codex 需要什么」选用法。普通解释和只读查 PR 走 Feitato Mode；需要复现界面或终端行为时，沿对应控制入口验实际实例。
- 从「代码与运行」看 Registry → Workbench → 项目级 Skill → Codex。上游的差异清理已在 Feitato 包内承接；界面与终端分别使用已注册的控制 Skill。
- 从「上游插件」和「上游 Skill 盘点」追来源。Claude 安装镜像、Dyl 评审叠加及 Orchestrate 的 Cursor 云派工各有入口，按具体宿主和用例判断是否需要。区分固定迁移范围、直接依赖和仅供参考的其他能力。

## 现状判断与下一步

- Codex 项目走 Kit registry 和 Workbench。图形交互用 control-ui，真实终端用 control-cli，两份入口及 Playwright MCP 已单独随 `f40ae60` 入库。
- 原统一审阅的 watcher 和 Playbook 已随 Feitato v5 入库。历史架构候选的行为核验与会话接续也已合入。以[分组台账](pstack-group-review-register.md)核对正式落点，按目标项目复验实际加载版本。
- 固定上游的路径处置表示已有正式落点、有据排除或尚待定位。发布与否以 Git 为准。Grok 专用入口已从工作区撤下，单列其 Git 状态。
- 真实 GitHub CI 唤醒、真实产品实例和跨宿主多席按各自使用场景补验。先复用已有实测证据。

## 数据来源

| 网页内容 | 权威来源 |
| --- | --- |
| 五组上游路径按落点、排除或待定位汇总 | [逐路径台账](pstack-path-inventory.tsv) · [分组台账](pstack-group-review-register.md) |
| 单文件批次的状态和审阅占位 | [文件审阅台账](file-review-register.md) 中的 `pstack-review-window` |
| 已入库、已暂存和工作区变化 | 当前 Kit 工作区的 Git HEAD、暂存区及工作区 |
| 当前判断、审阅重点、待验条件 | 本页 · [统一审阅](pstack-unified-review.md) · [收尾待办](skill-migration-followups.md) |

## 本机预览

总控从 Kit 根运行迁移 Skill 的 `scripts/render_progress.py`。输出是 Kit 根的 `tmp/pstack-progress/migration-progress.html`，由现有 `tmp/` 忽略规则覆盖。进度发生变化时重新生成该文件。

本机思维导图预览使用原可视化项目的 `work/preview/`，服务绑定 `127.0.0.1:8896`。在预览目录将 `migration-progress.html` 链接到当前 Kit 工作区生成的同名文件。搬迁到另一工作区时只重建这个本机链接。预览服务未开时可直接打开生成的 HTML。原导图及进度 HTML 都留在本地，Git 维护本页和渲染脚本。
