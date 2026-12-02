# Skill 图标素材库

这里存放 Codex 图标母版。每种图案保留一张方形透明 PNG，现有母版为 256 × 256 px。提交原创图稿或允许随仓库分发的图稿，并保留所需的来源与许可。新建 Skill 默认用 `code.png`。

| Git 内容 | 维护位置 |
| --- | --- |
| Cursor 原生图标名与颜色 | 各 Skill 的 `SKILL.md`。可用名称以[版本化图标表](../../skills/agent/skills/feipi-skill-govern/references/cursor-icon-names.txt)为准 |
| Codex 图像文件 | 本目录。多个 Skill 可以共用同一张图 |
| 图案名称、形状与用途说明、同义词 | `catalog.json`。记录 ID 对应同名 PNG，支持治理 Skill 按用途检索 |
| Skill 选用了哪张 Codex 图 | 各 Skill 的 `agents/openai.yaml`。两个字段都写出 `./assets/<图标 ID>.png` |
| Skill 源码中的图像关联 | `assets/<图标 ID>.png` 是指向图库同名母版的相对符号链接 |

给已有 Skill 换图时，通过图标 `bind` 命令同时更新宿主字段和图像链接。共享母版更新后，指向它的 Skill 会在各自下一次安装时取得更新。如果只想改动其中一个 Skill，另存一张母版并绑定该 Skill。

校验入口会拒绝缺失或越界的链接、仓库 Skill 私存的图标副本、两个宿主字段指向不同路径、以及文件名与母版不一致。`./workbench install skills --agent codex` 会按 YAML 配置复制 PNG，安装副本可以独立搬运。Cursor 原始字体、候选图册、尺寸预览和安装副本都属于工作区产物。完整规则见[治理规范](../../skills/agent/skills/feipi-skill-govern/references/frontmatter-policy.md#skill-图标与宿主适配)。

选图时浏览全量清单。Cursor 的版本化全集和 Codex 母版由 `skill_icon_catalog.py list` 一次列出，关键词检索可用于快速定位。命令和绑定方式见[治理 Skill 的选图入口](../../skills/agent/skills/feipi-skill-govern/references/skill-icons.md)。


以下维护命令均从 Kit 仓库根运行。

## Codex 桌面端显示验收

在 macOS 桌面版 `26.1120.50957` 已实测本地 Skill 的自定义图标。打开 **Settings → Plugins → Skills**，点击右上角 **Browse directory**，在目录的 **Skills** 中搜索已安装的目标，查看卡片左侧是否显示选定的 PNG。也可通过 `codex://skills` 打开 Skills。验收记录应注明客户端版本和实际查看的入口。 [OpenAI 桌面端入口](https://learn.chatgpt.com/docs/app/commands#skills)

该版本在以下两处为本地 Skill 统一显示通用方块图标。

- **Settings → Plugins → Skills** 的启用开关列表。
- 聊天输入框的 **`$` Skill 选择器**中标记为 **Local file** 的条目。

这两处由客户端决定图标，不读取 `agents/openai.yaml` 的 `interface.icon_small` 和 `interface.icon_large`。出现方块时使用目录卡片验收；更换 PNG 或重新安装无法改变这两处的显示。

## 发现 Cursor 新图标

收到换图需求且现有候选不足、或仓库准备支持新版本时，检查目标版本的真实安装包。可以使用已安装应用、应用资源目录或官方安装 ZIP。从 Homebrew 下载时可用 `brew fetch --cask cursor`，再用 `brew --cache --cask cursor` 定位下载包。该检索只读取安装包。

```bash
python3 scripts/repo/discover_cursor_icons.py "$cursor_bundle" --query '监控 performance latency' --snapshot "$scratch/cursor-names.txt"
```

结果包括构建版本、增加/移除的名称和命中用途的新增候选。新名称能直接按原生名与拆词搜索。需要服务于中文意图时，在 `cursor-icon-keywords.json` 为合适的图形补通用名、说明和中英文同义词。选入新名称前核对字形是否贴合用途、目标部署版本是否支持，并核对移除的名称是否已被现有 Skill 使用。更新 `cursor-icon-names.txt` 后跑仓库全量校验。若安装包结构变化而脚本无法追到徽章的名称校验表，继续使用经验证的快照，定位新结构后再更新。

## 新绘 Codex 图标

先用目录检索是否有准确的复用图。需要原创图稿时，选一个能表达主要用途的轮廓，并赋予稳定的英文 ID、易懂的中文名称、图形与用途说明及检索同义词。推荐描述具体到可视元素，例如「屏幕与脉冲线，表示持续观测服务状态」。

- 母版保留一张 256 × 256 的透明 PNG。设计用 32 × 32 网格，四周透明，圆角底板距边缘 1 格，圆角半径 8 格。
- 主图使用白色线稿，统一约 2.15 格线宽与圆角端点。主体通常放在 6–26 格内，允许一个强调色细节。沿用渲染器中的配色，按用途选颜色。优先表达单一动作或对象，缩至 16、24、40 px 检查轮廓和对比度。
- 可以手绘或用矢量编辑器起稿。`render_skill_icon.py` 接收主体与可选点缀的 SVG path `d` 值，统一生成底板、线宽、颜色和分辨率。该命令使用 `rsvg-convert`。先将试稿写入临时区，核对灰白/深色背景和小尺寸显示。

```bash
python3 scripts/repo/render_skill_icon.py "$scratch/monitoring.png" --palette blue \
  --main 'M7 8h18v16H7Z' --accent-path 'M9 17h4l2-5 3 8 2-3h3'
```

图稿合适后，把一张 PNG 和 `catalog.json` 中同 ID 的记录放进目标仓库图库。再次用用途搜索确认能找到它，再绑定到目标 Skill 并校验。共享图稿需要局部修改时使用新 ID，旧母版留给仍使用它的 Skill。
