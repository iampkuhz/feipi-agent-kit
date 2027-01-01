# Feipi Agent Kit

从仓库根目录运行 `./workbench`，管理本机工具、Agent Skills 和服务。配置在仓库维护，执行 `./workbench install` 下的对应命令后生效。

[OpenCLI 快速开始](#opencli-快速开始) · [安装和检查](docs/workbench.md#安装和检查) · [命令速查](docs/workbench.md#命令与参数) · [按任务找文档](docs/README.md)

## OpenCLI 快速开始

**已经装好 OpenCLI？从第 2 步开始。** 只使用 OpenCLI 时无需配置 `~/.env`、API Key 或 Podman。

1. **安装命令行工具。** 准备 Python 3.11+、Node.js LTS 和 npm。在仓库根目录执行一次，所有项目共用最新稳定版。

   ```bash
   ./workbench install cli opencli
   ```

2. **连接 Chrome。** 在平时使用小红书的 Chrome 个人资料中安装并启用 [OpenCLI 扩展（Browser Bridge）](https://chromewebstore.google.com/detail/opencli/ildkmabpimmkaediidaifkhjpohdnifk)，保持浏览器打开。

3. **验证连接。** 在终端运行以下命令。

   ```bash
   opencli doctor
   ```

   查看输出的 `data`。当 `daemonRunning`、`extensionConnected` 和 `connectivity` 里的 `ok` 都为 `true`，且没有版本告警时，就可以交接。只看最外层的 `ok` 会误判。

回到原对话说 **“OpenCLI 已连接，继续验证小红书。”** 媒体 Skill 会在后台检查站点身份和目标内容，无需另建 Chrome 个人资料。需要登录时，由你在浏览器里完成，无需发送账号信息或 Cookie。

[连接失败或需要登录](docs/workbench.md#检查-opencli) · [选择版本](docs/workbench.md#安装和升级版本) · [官方中文快速开始](https://github.com/jackwener/OpenCLI/blob/main/README.zh-CN.md#快速开始) · [官方内置命令索引](https://github.com/jackwener/OpenCLI/blob/main/README.zh-CN.md#内置命令)

## 工作台入口

| 想做什么 | 从这里开始 |
| --- | --- |
| 配置新电脑 | [Mac](components/mac/docs/setup.md) · [Linux 终端](components/linux/README.md) · [恢复本地服务](docs/setup-new-mac.md) |
| 安装或更新 Skill | [安装单个 Skill](docs/workbench.md#单个-skill-发布) · [浏览常用 Skills](#skills) |
| 选装生活类 Skill 和 CLI | [百度网盘检索与整理](docs/workbench.md#选装生活类-cli) 默认跳过。运行 `./workbench install skills --group life` 联装 bdpan，单装 CLI 用 `./workbench install cli bdpan` |
| 启停本地服务 | [服务命令](#服务) · [验证服务](docs/verification/README.md) |
| 配置 Agent 或网络组件 | [Codex](docs/workbench.md#用户项目和会话配置) · [Multica](components/multica/README.md) · [OpenClaw](components/openclaw/README.md) · [OpenClash](components/openclash/README.md) |

## 环境配置

使用需要密钥的服务时，手动配置 `~/.env`。已有本机私有 vault 时，维护其实际文件。仓库根的 `.env.example` 仅供参考。LiteLLM 只自动加载 `~/.env`，Crawl4AI 和 SearXNG 直接使用仓库里的服务配置。

新机只恢复配置、模板和启动入口，镜像重新拉取、缓存重建。详见[新 Mac 服务重建](docs/setup-new-mac.md)。

## 服务

| 服务 | 用途 | 启停 | 详情 |
|------|------|------|------|
| LiteLLM | 本地 AI 模型网关，提供 OpenAI 兼容统一接口 | `./workbench service litellm up` / `./workbench service litellm down` | [tools/gateway/litellm/](tools/gateway/litellm/) |
| SearXNG | 私有化元搜索引擎 | `./workbench service searxng up` / `./workbench service searxng down` | [tools/search/searxng/](tools/search/searxng/) |
| Crawl4AI | 网页抓取与内容提取 | `./workbench service crawl4ai up` / `./workbench service crawl4ai down` | [tools/crawl/crawl4ai/](tools/crawl/crawl4ai/) |
| OTel | 本机日志采集与清洗 | `./workbench service otel up` / `./workbench service otel down` | [tools/gateway/otel/](tools/gateway/otel/) |
| oMLX | 本机 Apple Silicon 推理服务 | `./workbench service omlx status` / `./workbench service omlx restart` | [配置](components/mac/config/omlx-service.json) |
| draw.io | Podman 本地渲染与中文图表预览 | `bash tools/diagram/drawio/drawio.sh ensure` | [tools/diagram/drawio/](tools/diagram/drawio/) |

## Skills

用 `$feitato-mode` 启用工程协作。工程原则和 TypeScript 实践随 Mode 安装，由 Agent 按任务读取。已有项目运行 `./workbench install feitato <项目目录>` 升级，安装器会移除已退役的受管入口。详见[原则索引](skills/feitato/feitato-mode/SKILL.md#原则索引)和[宿主配置规范](skills/agent/skills/feipi-skill-govern/references/frontmatter-policy.md#调用策略与宿主适配)。

写作 Skill 从 `feipi-writing-refine-text` 更名为 `feipi-writing-compose-text`。在原检出目录拉取主干后运行 `./workbench install skills`，更新受管副本并清理旧入口。单独选装不会清理旧名。使用 Feitato 的项目再从 Kit 根运行 `./workbench install feitato <项目路径>`。

例如「用 `$feipi-writing-compose-text` 把讨论写给已经了解方案、但担心维护成本的负责人」。原 `$feitato-remove-ai-patterns` 已并入，限定措辞时可说「只校订这段话」。只安装 Feitato 时，项目套件自带同一份校订规则。

| Skill | 用途 |
|-------|------|
| [feipi-health-maintain-family-records](skills/health/feipi-health-maintain-family-records/SKILL.md) | 家庭报告归档、健康事件、问题跟踪与按需监测；[双端使用与维护](docs/family-health-skill.md) |
| [feipi-skill-govern](skills/agent/skills/feipi-skill-govern/SKILL.md) | 创建、重构或审计 Skill，判断规约增删，比较新旧行为并验证分发 |
| [feitato-mode](skills/feitato/feitato-mode/SKILL.md) | 显式启用工程协作，按需分工、做最小改动并实测 |
| [feitato-control-ui](skills/feitato/feitato-control-ui/SKILL.md) / [feitato-control-cli](skills/feitato/feitato-control-cli/SKILL.md) | 在获准的实际界面或交互终端验证行为，仅项目级显式启用 |
| [feipi-requirements-define-scope](skills/collaboration/feipi-requirements-define-scope/SKILL.md) | 独立整理需求目标、验收、范围和变更，不依赖具体平台。 |
| [feipi-multica-manage-requirements](skills/collaboration/feipi-multica-manage-requirements/SKILL.md) | 通过 [Multica 需求管理员](components/multica/README.md#跨项目受理需求) 查重、建卡、补充或推进。 |
| [feipi-multica-operations](skills/collaboration/feipi-multica-operations/SKILL.md) | 管理 Multica 项目、工单和进展，生成与核验[原生引用和提及](skills/collaboration/feipi-multica-operations/references/mentions.md)，支持单卡诊断（read --diagnose）和工作区巡检（health）。[设计依据](docs/multica-project-skill.md) |
| [feipi-video-read-url](skills/media/video/feipi-video-read-url/SKILL.md) | [通过 OpenCLI 查找视频](skills/media/video/feipi-video-read-url/references/opencli.md)、提取字幕、转写本地音视频、按需取帧和总结 |
| [feipi-reading-create-bilingual-html](skills/content/feipi-reading-create-bilingual-html/SKILL.md) | 将英文文章和视频做成离线中英对照 HTML，保留原图、图解、关键帧和时间锚点 |
| [feipi-image-localize-text](skills/media/feipi-image-localize-text/SKILL.md) | 局部汉化图表、截图或视频帧，保留原图、数据与图形结构 |
| [feipi-xiaohongshu-read-note](skills/media/notes/feipi-xiaohongshu-read-note/SKILL.md) | 核对小红书笔记正文、图序和视频证据，依赖同级视频 Skill |
| [feipi-mermaid-generate-diagram](skills/diagram/feipi-mermaid-generate-diagram/SKILL.md) | Mermaid 六类图、通用语法与本地渲染验收 |
| [feipi-plantuml-generate-diagram](skills/diagram/feipi-plantuml-generate-diagram/SKILL.md) | PlantUML 架构图、时序图、思维导图及通用作图唯一入口 |
| [feipi-drawio-generate-diagram](skills/diagram/feipi-drawio-generate-diagram/SKILL.md) | draw.io 可编辑图表、Podman 本地渲染与图包校验 |
| [feipi-techreport-ppt-skill](skills/content/presentations/feipi-techreport-ppt-skill/SKILL.md) | 技术报告 PPT 单页 |
| [feipi-writing-compose-text](skills/content/writing/feipi-writing-compose-text/SKILL.md) | 根据读者已有认识和写作目的，从讨论、要点或原稿撰写文章、技术说明与汇报，拟自然回复，按需审阅或仅校订 |
| [feipi-interaction-review-output](skills/content/delivery/feipi-interaction-review-output/SKILL.md) | 审查手机与聊天渠道的展示、产物访问和用户操作；与文字精炼同级独立 |

## 许可

Feipi Agent Kit 自有内容采用 [MIT 许可](LICENSE)。第三方内容的来源、版权和许可见[第三方声明](THIRD-PARTY-NOTICES)。
