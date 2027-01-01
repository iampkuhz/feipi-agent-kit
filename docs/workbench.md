# 工作台使用

从仓库根运行 `./workbench --help`。除 Linux 终端安装与检查外，确保 `PATH` 中的 `python3` 为 3.11 或更新版本。首次安装及 Podman VM、桌面授权和应用验收见 [Mac 安装指南](../components/mac/docs/setup.md)。换机重建服务见 [本地服务重建](setup-new-mac.md)。

## 安装和检查

在仓库编辑配置，用 `./workbench install <组件>` 发布独立运行副本，再用 `./workbench doctor <组件>` 检查程序、配置或运行状态。安装失败时，工作台尝试恢复原受管文件。正常结束后清理本次临时副本。

### Mac 日常发布与装机

已有环境拉取代码后运行 `./workbench install mac`，然后新开终端或 Agent 会话。只需本机有 Git、Python 3.11+ 和 Stow，不会运行 Homebrew、更新软件或下载插件。新机用 `./workbench install mac --full` 一次完成依赖准备和配置发布。

只更新软件用 `./workbench upgrade mac`。可在末尾加 `brew`、`tools` 或 `apps` 单独更新一组，详见 [Mac 维护指南](../components/mac/docs/maintenance.md)。软件更新不发布配置或改动环境历史。

### 工具版本怎么选

执行软件安装或升级时检查受管工具，缺失就安装，有更新就升级。默认使用软件源的最新稳定版，无正式发布的插件跟随上游维护分支。保留外部渠道的安装和本机修改。登录、普通使用和 `doctor` 不触发安装。版本选择和下载校验分开处理，签名、摘要、来源与运行能力检查仍生效。

| 适用范围 | 选择和校验 |
| --- | --- |
| 通用工具 | 不写固定发行号。由 Homebrew、npm、发行版或上游发布页选择版本。最低运行要求按下限校验 |
| Node | Mac 默认跟随 nvm 最新 LTS，允许跨 LTS 大版本。Linux 只更新管理器。项目可在自己的 `.nvmrc` 写 `24` 或 `24.10`，在项目内用 `nvm install` 取对应系列的新版本 |
| 含持久数据或成套发布的应用 | PostgreSQL 跟随 17 系列，跨大版本要迁移数据。OpenClaw 和插件按组件清单成套验证，版本要求只作用于该组件 |
| 项目构建及验收 | Mermaid、PPT 的 npm 锁文件、draw.io 渲染源码、状态机验证工具和 CI 镜像用于各自的构建或验收，独立准备。服务镜像属于部署定义，安装工作台不会重启或迁移运行中的服务 |

## 用户级 CLI

### 选装生活类 CLI

生活类 Skill 和 CLI 归入 `life` 组。常规装机和 `./workbench install skills` 跳过生活组，已选装的副本原样保留。只装 CLI 不会附带 Skill。显式选择 Skill 时，工作台先复用受管的兼容 CLI，缺少时自动安装。版本过低、入口冲突、PATH 不符或依赖安装失败时停止发布该 Skill。

| 目的 | 命令 |
| --- | --- |
| 只给 Codex 安装[百度网盘检索与整理](../skills/life/feipi-baidupan-retrieve-files/SKILL.md)及 bdpan | `./workbench install skills --agent codex --skill feipi-baidupan-retrieve-files` |
| 安装生活组 Skill 及其依赖 | `./workbench install skills --group life`，可追加 `--agent codex` |
| 检查已选装 Skill 和依赖 | `./workbench doctor skills` |
| 只装百度网盘 CLI | `./workbench install cli bdpan` |
| 安装当前生活组全部 CLI | `./workbench install cli --group life` |
| 检查本机版本和 PATH | `./workbench doctor cli bdpan` |
| 更新百度网盘或整组工具 | `./workbench upgrade cli bdpan` 或 `./workbench upgrade cli --group life` |
| 指定百度网盘版本 | `./workbench install cli bdpan 3.9.0` |

只需要百度网盘时，点名安装可避免今后装入其他生活工具。整组命令按各工具的默认版本执行。百度网盘支持 `latest` 和完整稳定版本号，最低要求为 3.9.0。

macOS 和 Linux 的 arm64、amd64 平台需要 Python 3.11+ 和 curl。工作台按[百度官方安装脚本](https://github.com/baidu-netdisk/bdpan-storage/blob/main/skills/baidu-drive/scripts/install.sh)的 SHA-256 校验安装器，在临时用户目录运行。默认由官方安装器选版，核对程序版本后切换 `~/.local/bin/bdpan`。指定已安装的健康版本会跳过下载。其他来源的同名入口会保留。

安装和检查不登录网盘、不迁移授权，也不会安装第三方 Skill。新开对话后可请 Agent 检索个人文件、逐层浏览带提取码的分享，或选择一个文件转存并下载。首次使用按百度提示在本人浏览器授权。检索命中不代表能直接下载应用目录外的文件。分享文件通过 `/apps/bdpan/` 下独立目录中转，默认保留副本。清理只处理本任务核实过的副本。任务回执保存在用户的 `$XDG_STATE_HOME/feipi-baidupan`，默认位于 `~/.local/state/feipi-baidupan`。

同一个 Skill 还支持[盘点与整理个人目录](../skills/life/feipi-baidupan-retrieve-files/references/folders.md)。此功能需单独准备 [bdp 和 BaiduPCS-Go](../skills/life/feipi-baidupan-retrieve-files/maintenance/README.md#可选目录依赖)，使用独立浏览器扫码会话。目录变更默认只预览。

### OpenCLI

第一次用 OpenCLI，按 [README 的三步说明](../README.md#opencli-快速开始)安装并连接 Chrome。工作台使用官方 npm 包 [@jackwener/opencli](https://www.npmjs.com/package/@jackwener/opencli)。一台电脑上的同一用户只需安装一份。

### 检查 OpenCLI

先确认浏览器能连通，再按需检查具体网站。**只想交给 Agent 继续处理时，完成前两行即可。**

| 检查什么 | 在终端运行 | 通过条件 |
| --- | --- | --- |
| 本机命令 | `./workbench doctor cli opencli` | 显示受管入口 `~/.local/bin/opencli`、实际路径和版本，未报告 PATH 冲突 |
| 浏览器 | `opencli doctor` | `data` 里的 `daemonRunning`、`extensionConnected`、`connectivity.ok` 都是 `true`，`daemonStale` 和 `extensionOutdated` 都是 `false` |
| 小红书身份（按需） | `opencli xiaohongshu whoami --window background` | `logged_in` 为 `true`。此命令检查创作者站点，具体笔记和下载权限还要分别验证 |

OpenCLI 2.1.0 在扩展断开时也可能返回退出码 0 和顶层 `ok: true`。判断是否接通要看上表中的浏览器字段。只需告诉 Agent 检查结果，保留完整输出在本机。

| 遇到的问题 | 处理方法 |
| --- | --- |
| 找不到命令或命中了其他版本 | 在当前终端运行 `export PATH="$HOME/.local/bin:$PATH"`，再检查本机命令。若尚未安装，回到[安装步骤](../README.md#opencli-快速开始) |
| `extensionConnected` 为 `false` | 在目标 Chrome 个人资料中打开 `chrome://extensions/`，确认已安装并启用 [OpenCLI](https://chromewebstore.google.com/detail/opencli/ildkmabpimmkaediidaifkhjpohdnifk)。保持 Chrome 打开，重跑 `opencli doctor` |
| 多个 Chrome 个人资料同时连接 | 用 `opencli profile list` 确认目标。需要设置默认值时运行 `opencli profile use <别名或上下文ID>` |
| 服务版本过旧或扩展已启用仍断开 | 等正在执行的浏览器任务结束后运行 `opencli daemon restart`，再检查连接。扩展过旧时先在 Chrome 更新扩展 |
| 小红书明确要求登录 | 运行 `opencli xiaohongshu login --window foreground`，在打开的官方页面自行完成登录。重跑 `opencli xiaohongshu whoami --window background` 后回到原对话。限流、验证码或资源无权访问时停止重试，说明实际提示 |

### 哪些操作会打开 Chrome

| 入口 | 浏览器行为 |
| --- | --- |
| `./workbench install cli`、`upgrade cli`、`doctor cli` | 管理本机程序和版本，不启动浏览器页面 |
| [视频读取](../skills/media/video/feipi-video-read-url/references/opencli.md) | 站点身份、搜索、详情及下载前的资源核对使用后台窗口。媒体下载由独立下载器处理 |
| [小红书笔记](../skills/media/notes/feipi-xiaohongshu-read-note/references/rendered-note.md) | 直接取证和经视频入口转交的 `--opencli` 请求共用后台页面读取逻辑，用完释放本次会话 |
| 本人手动登录 | 用户执行登录命令后在前台操作，完成后由 Skill 在后台复查 |

两个 Skill 只对自动调用的 OpenCLI 子进程设置 `OPENCLI_WINDOW=background`，不改终端或 Chrome 默认配置。后台模式仍会创建页面，窗口是否可见取决于 Chrome 和扩展。手动调用 `opencli browser` 时可按[官方窗口选项](https://github.com/jackwener/OpenCLI#configuration)加 `--window background`。

### 选择 Chrome 个人资料

首次使用建议沿用已登录小红书的 Chrome 个人资料。运行 `opencli profile list`，只有一个资料连接时，OpenCLI 会自动选中它。`default: false` 表示没有手动指定默认值。保持 `OPENCLI_PROFILE` 未设置即可。

需要区分多个账号时，先在 Chrome 中确认各自登录的网站。日常资料的 OpenCLI 别名可用 `personal`。如果希望把自动化和日常浏览分开，可另建名为 `Feipi Media` 的 Chrome 个人资料，在其中单独启用扩展并登录所需网站，别名用 `feipi-media`。无需按网站或项目分别创建资料。

以日常资料为例，将下方的 `<contextId>` 换成列表中已确认的标识。起别名只影响本机 OpenCLI。第二条命令仅为这一次身份检查指定资料，账号信息留在本机。

```bash
opencli profile rename '<contextId>' personal
opencli --profile personal xiaohongshu whoami --window background
```

多个资料同时连接且希望 Kit 默认使用其中一个时，运行 `opencli profile use personal` 或 `opencli profile use feipi-media`，再用 `opencli profile list` 核对目标的 `connected` 和 `default`。未指定资料的其他 OpenCLI 命令也会沿用这一选择。详见[官方个人资料说明](https://github.com/jackwener/OpenCLI#4-optional-name-your-chrome-profile)。

### 试一次只读查询

想自己试用时，可以搜索三条公开笔记。看到候选列表，说明这次查询成功。交接前可以跳过此步。

```bash
opencli xiaohongshu search '自然风景' --limit 3 --window background -f table
```

查当前版本的小红书命令用 `opencli list --site xiaohongshu --limit 100`，单条用法见 `opencli xiaohongshu search --help`。其他站点和取证流程见[媒体查询与登录](../skills/media/video/feipi-video-read-url/references/opencli.md)。

### 安装和升级版本

以下写法适用于 OpenCLI。安装和升级均支持同样的版本写法。通配范围加引号，避免 Shell 展开。

| 目标 | 命令示例 |
| --- | --- |
| 首次安装最新稳定版 | `./workbench install cli opencli` |
| 升级到最新稳定版 | `./workbench upgrade cli opencli` |
| 指定精确版本，可回退 | `./workbench install cli opencli 2.1.0` |
| 取 2 系列最高稳定版 | `./workbench upgrade cli opencli '2.x'` |
| 取 2.1 系列最高稳定版 | `./workbench install cli opencli '2.1.*'` |

工作台按语义版本选择 npm 已发布的稳定版，重复命中健康版本时跳过。在 `~/.local/share/feipi-workbench/cli` 隔离安装，不运行 npm 生命周期脚本。候选版本自检通过后原子替换工作台链接，保留其他来源的入口。启动器使用安装时的 Node，移除该 Node 后重装即可修复。

## 安装后怎样生效

| 安装目标 | 行为和生效方式 |
| --- | --- |
| `mac` | 将 dotfiles 发布到 `~/.local/share/feipi-workbench/mac/dotfiles`，用 Stow 链接 Zsh 入口和模块、Neovim、Qwen 语言配置。保留已有的 [Karabiner 与 iTerm2 本机配置](../components/mac/docs/maintenance.md#桌面与开发验证)，缺少时补入模板。[共享开发环境](../components/zsh/README.md)供终端和 Agent 使用，私有配置在本机维护 |
| [`linux`](../components/linux/README.md) | 在 Alibaba Cloud Linux 3 安装 Zsh、Oh My Zsh、Spaceship、Neovim、pyenv、nvm 和 SDKMAN!。备份原有普通文件 `~/.zshrc`，将入口链接到独立运行副本。安装和检查支持 Python 3.6+。用安装结束时打印的命令试用 |
| `skills` | 发布到已安装客户端，下次新建对话时发现 |
| `codex` | 将两个命名 Profile 发布到 `CODEX_HOME`（默认 `~/.codex`）。启动 CLI 时显式选择 |
| `services` | 检查 Podman 和 Compose，发布服务定义。按需执行 `service <名称> up` 或 `restart` |
| `openclaw` | 安装锁定程序及插件并发布配置。用 `./workbench service openclaw up` 启动网关 |
| `openclash` | 校验并应用路由覆写模块。有变化时由路由器流程重启并恢复选择，内容相同时直接接管。SSH、API 和真实网络验收见 [OpenClash 手册](../components/openclash/README.md) |

`upgrade mac brew` 和 `install mac --full` 也通过 Homebrew 安装 Multica CLI。用官方 CLI 将本机执行机接入 Multica Cloud。详见 [Multica 使用说明](../components/multica/README.md)。

### 单个 Skill 发布

同时指定客户端和 Skill 名称，只更新 Codex 中的家庭健康 Skill。

```bash
./workbench install skills --agent codex --skill feipi-health-maintain-family-records
```

### Skill 清理与安装日志

省略 `--skill` 和 `--group` 的批量安装会清理已确认来自本仓库的退役入口。遇到与 `skills/deleted-skills.txt` 所列名称相同、来源无法确认的旧入口时，安装器会保留该入口并打印 `[保留]`。按名称或分组发布时跳过这两项处理。手动删除前请核对目标路径和来源。

终端明细中，`[新增]` 用绿色，`[更新]` 用蓝色，`[删除]` 和 `[警告]` 用黄色。颜色从标签覆盖到行末，包括同一行的名称、路径、版本变化和说明。`[跳过]` 整行用弱灰色，`[保留]` 整行用终端默认前景色。小计和总计只为非零的新增、更新、删除和警告计数着色。

重定向的输出流使用纯文本。设置 `NO_COLOR=1` 或 `TERM=dumb` 会关闭终端配色。

## 用户、项目和会话配置

| 范围 | 工作台管理 | 各自维护 |
| --- | --- | --- |
| 用户 | `components/codex/profiles/` 定义 Codex Profile。`feipi-develop` 允许写入工作区，默认无网络，扩权由用户审批。`feipi-review` 只读。共享 Skill 与 OpenClaw 受管配置由各组件发布。 | 本机维护 Codex 基础 `config.toml`、账号、模型、项目的信任决定、个人插件和 MCP。OpenClaw 的登录、状态、渠道身份和密钥留在本机私有位置。 |
| 项目 | `templates/agent/projects.json` 按 Git 远端身份登记项目。`project init` 在目标 checkout 生成 `tmp/feipi-agent-kit/project.json`，记录相对路径和模板摘要。 | 项目维护 `AGENTS.md`、`.codex/config.toml`、角色、Hook、规格、验收用例和 Gate。 |
| 会话 | `templates/agent/` 提供开发、只读审阅和验证简报。启动命令显式声明本次权限，CLI 参数优先于已信任项目的默认设置。 | 任务、候选、授权、正式验收身份和凭证来自本轮与项目实际系统。 |

首次安装 Profile 后，传入目标 checkout 的根目录或子目录来初始化绑定。

```bash
./workbench install codex
./workbench doctor codex
./workbench project init ../lexiflow
./workbench project doctor ../lexiflow
./workbench session review ../lexiflow
```

运行会话简报给出的 Codex CLI 命令，从目标 checkout 开启新会话。复用现有对话前，核对其实际工作区和权限，再传任务简报。跨独立会话或子 Agent 的写入交接见 [Feitato 派工前核对](../skills/feitato/feitato-mode/references/project-tool-boundary.md#派工前核对)。正式验收按项目角色、候选和 Gate 执行。[Codex 配置优先级](https://learn.chatgpt.com/docs/config-file/config-basic)

新增项目时，在 `templates/agent/projects.json` 登记相对于目标项目根目录的四个入口。每个 checkout 或 worktree 都要初始化，且绑定路径必须被 Git 忽略。`project init` 保留内容相同的绑定及其时间戳。`project doctor` 报告过期绑定，重新初始化即可刷新。Profile 更新用 `install codex` 发布。命令会报告同名个人配置、本机漂移、路径越界或未知项目。项目要随仓分发 Skill 时，见 [单项项目安装](agent-handbook.md#安装或更新-skill)。

### 在本机独立审阅和验证

在跨版本升级、权限变更或正式交付前，先确定基线和候选提交。两个提交都须在目标项目的本机 Git 仓库中可读。以当前项目的最近一次提交为例：

```bash
base=$(git rev-parse --verify 'HEAD^')
candidate=$(git rev-parse --verify HEAD)
./workbench session review . --base "$base" --head "$candidate"
```

运行简报末尾的命令，开一个独立的 Codex CLI 会话，再把简报交给该会话。简报中的差异和文件读取指令使用完整提交 SHA。启动参数将本地命令限制为只读，并关闭扩权审批。需要限制远程写入时，审阅会话也须停用有写权限的连接器。

项目 Gate 需要写测试产物时，用同一个候选 SHA 在本机运行。确保本机 `codex sandbox --help` 提供 `--permission-profile`。下面以 Kit 的 Harness 检查为例，在 `--` 后填入目标项目规定的 Gate 命令。

```bash
receipt=$(mktemp)
./workbench verify --head "$candidate" -- bash scripts/harness/doctor.sh > "$receipt"
```

`verify` 用本机 Codex CLI 的沙箱直接运行命令。它从候选提交创建一次性 Git 副本，写入限于本轮临时目录，网络关闭。副本没有 Git 远端。Gate 日志写到标准错误，标准输出给出候选 SHA、命令、环境版本与退出码。退出码为 `0` 表示该命令成功。需要联网、私有数据或连接器的 Gate 按项目已有入口验收。

按项目规则把回执连同验收身份写入现有记录。候选提交变化后，以新的 SHA 复跑受影响的检查。

### 从需求推进到合入 Kit 主干

在本项目 checkout 先运行 `./workbench project init .`、`./workbench install feitato .`，再用对应的 `project doctor` 和 `doctor feitato` 核对绑定、套件和角色。Kit 的两个项目角色与套件模板使用同一份内容，修改模板时同步项目角色。

先按 `AGENTS.md`「Git 提交与远端同步」锁定本轮交付目标和停点。默认交付到 `origin/main`。明确只做本地运行、提交或合并时，按要求记录实际 checkout、分支或产物、验证命令与结果，在该停点验收。需要跨 Run 验收时，交接可取回的候选。远端主干交付还要记录仓库、目标分支、PR 范围和用户验收条件。已有 PR 按 Feitato 的 `Shipping` 推进，从开发到合入的一批独立 PR 走 `Autopilot-full`。由同一负责人维护 PR 和已核验的 head，进入下一轮前在现有任务记录留下 PR、head、验证结果和待办。接手时沿 `Session pickup` 继续。

#### 建卡与创建 PR

Multica 工程任务由分析席在工单正文写明交付停点和理由，沿用已确认的授权。范围不变时无需再请示。一个独立交付指定一张主工单，相关卡引用它，避免多席重复开 PR。Kit 的 Multica 交付若缺工单，先按项目归属核对并登记，登记本身不重复派发。没有工程工单的普通贡献保留原入口。

| 已约定的停点 | 创建时怎么处理 | 如何验收 |
| --- | --- | --- |
| 合入主干 | 写明改动为什么需要进主干，按工程交付步骤锁定仓库和目标分支，关闭并回读单卡 PR 自动结卡 | 独立验收、审查与 CI 通过后核实远端主干 |
| 仅交 PR | 写明草稿、试验或对照用途、验收条件和保留理由，核对仓库及目标，关闭并回读单卡自动结卡 | 按约定核验该候选，不启用自动合并。改变目标须有新的授权依据 |
| 无需 PR | 查询、仅登记、本地验证或仅推开发分支按约定停点执行 | 交回对应结果与证据，不为留痕创建 PR |

实现席在首次推送前查主工单、已有交接和远端分支，按仓库、目标分支、范围和实际来源辨认同一交付。返修沿用活动 PR 和分支。已合入先核主干，已关闭先查决定，不用旧分支重开。没有匹配项才建 PR。标题或分支带可公开的完整工单号，正文写停点、理由、验证计划。公开仓库不复制私有工单内容。

创建或接手后立即核对两端，再送独立验证。

1. 从 GitHub 回读同一仓库的 PR URL、目标分支、源分支与完整 head。创建超时先按源仓库、分支和工单号查已有 PR，结果不明不重发。分支名、标题或正文中的编号只用于查找。链接与原授权冲突时只暂停相关动作。
2. 用 `multica issue pull-requests "$issue" --output json` 查这张卡，核对 `auto_complete.issue_disabled` 和实际关联。已同步但未关联时，核对归属和移除历史后仅补绑一次，再读回。显式取消的关联不得擅自恢复。

   ```bash
   multica issue pull-requests link "$issue" "$pr_url" --output json
   multica issue pull-requests "$issue" --output json
   ```

3. 未接入 GitHub 或 PR 尚未同步时，在原卡静默记录完整 PR 链接、目标、head 和关联现状，并核实 PR 侧的工单号。沿工单协作 Skill 保护修订、引用和读回。未查到原生关联时标注手工回链，不依赖平台 PR 事件或自动结卡。无需等待集成即可按实际 GitHub 候选复验。
4. 实现席确认远端可取回、无遗留未交付差异，交回写域。验证席核对主工单、停点、PR、base、head 和试合并树。更新候选时刷新原卡并重验受影响范围，原回执不能代签。仅交 PR 的任务在约定处结束。

#### 合入与收尾

协调席只对要求合入的任务推进合并。合入前核对 PR 目标为 Kit 的 `main`，并确认当前 base、head 及试合并树与独立验证相符。发现候选变化时先复验受影响范围，再核对 `Kit verification` 和适用项目门禁。只用 Merge commit，保留已验 head 和原提交的祖先关系。在 GitHub 网页选择 **Create a merge commit**。CLI 显式传合并方式和已验 head。

```bash
gh pr merge "$pr" --repo iampkuhz/feipi-agent-kit --merge --match-head-commit "$reviewed_head"
```

本机用 Feitato Watcher 跟进 GitHub PR 时，终端需要能找到 Bun 和已登录的 GitHub CLI。已有当前 head 的独立验证和合入授权，需要等 `Kit verification` 时，对同一 PR 启用 Merge commit 自动合并。

```bash
gh pr merge "$pr" --repo iampkuhz/feipi-agent-kit --auto --merge --match-head-commit "$reviewed_head"
```

若 PR 仍在等待自动合并，回读 `autoMergeRequest.mergeMethod`，确认值为 `MERGE`。Merge commit 方式被平台阻止时，记录阻断及恢复条件，改用其他合并方式须经用户明确授权。若候选 head 变化，重新核对独立验证和放行条件。

合入后回读 PR 的状态、目标分支和合入提交。确认合入提交已进入远端 `main`，且其第二父提交是本次已验 head。协调席核对证据和独立验收回执，在原卡记录实际结果。缺审批、CI 或独立验证时，留下阻断及恢复条件。

GitHub 按仓库设置回收合入后的远端源分支。分支消失不能证明合入，受保护或仍有消费者的分支保留也不影响已证实的交付。实现席负责自己创建的本地分支和工作树，先确认已交付、可恢复、无未保存内容且没有使用者，再按既有授权回收。托管目录交平台管理。协调席只记录需要保留的例外及归属，不跨席删除目录，不为清理另起一次运行。

## 项目 MCP

Kit 项目共用的 Codex MCP 配置在 `.codex/config.toml`。项目维护来源、版本、暴露工具和更新后的验证方法。Playwright 默认关闭，网页验收时在 Codex CLI 按需启用。个人连接和凭据在本机管理。安装、检查和升级见 [Playwright MCP](../tools/browser/playwright-mcp/README.md)。

## 共用进度和计时

新脚本可复用 [progress.py](../tools/runtime/progress.py)，无需安装第三方包。在仓库根运行 Shell 命令时使用 `python3 tools/runtime/progress.py 核对 -- git diff --check`。工具透传子命令的标准输出和退出码，把进度写到标准错误。需要多阶段计时的 Python 脚本从脚本所在路径定位 `tools/runtime`，导入 `Progress`。

```python
with Progress() as progress:
    with progress.stage('读取', len(items)) as bar:
        for item in items:
            inspect(item)
            bar.advance()
            progress.count('items')
stats = progress.record()
```

阶段可并行，计数可在线程中更新。总耗时使用单调时钟，阶段耗时分别计量。完成后按需用 `save_record(directory, stats)` 和 `history(directory)` 存取本机最近 20 条摘要。调用者指定专用目录和非敏感字段。首次接入见 [Multica 计划](../components/multica/README.md#阅读计划)。

## 命令与参数

尖括号表示必填，方括号表示可省略。各层命令支持 `--help`，例如 `./workbench service litellm logs --help`。

| 命令 | 参数与行为 |
| --- | --- |
| `workbench doctor [组件]` | `mac / linux / skills / services / openclaw / openclash / codex`。省略时，Linux 检查终端和有回执的其他非 Mac 组件。Mac 沿用原检查范围，Codex 以安装回执为准 |
| `workbench install <组件>` | `mac / linux / skills / services / openclaw / openclash / codex`。仅 `skills` 可选 `--agent <客户端>`、`--skill <已注册名称>` 或 `--group life` |
| `workbench install mac [--full]` | 默认只发布本地配置。`--full` 先安装和更新软件 |
| `workbench upgrade mac [分组]` | 仅更新软件。可选 `brew`、`tools` 或 `apps`，省略时更新全部受管软件 |
| `workbench install cli opencli [版本]` | [按用户安装](#安装和升级版本)，默认取最新稳定版 |
| `workbench upgrade cli opencli [版本]` | 更新到指定版本或范围内的最高稳定版 |
| `workbench doctor cli opencli` | 检查本机命令和 PATH。[浏览器和站点检查](#检查-opencli)另行执行 |
| `workbench install cli bdpan [版本]`、`upgrade cli bdpan [版本]`、`doctor cli bdpan` | [按需安装、更新或检查百度网盘](#选装生活类-cli) |
| `workbench install cli --group life`、`upgrade cli --group life` | 显式选择生活类 CLI，不与工具名和版本混用 |
| `workbench install feitato [项目目录]` | 整套安装 Feitato Skills 和两个 Codex 角色，打印规约初始化提示词 |
| `workbench doctor feitato [项目目录]` | 只读核对套件文件、角色和安装归属 |
| `workbench project init [目录]` | 从项目 Git 根目录生成本机配置。省略目录时使用调用位置 |
| `workbench project doctor [目录]` | 只读检查项目身份、配置版本与现有入口 |
| `workbench session <模式> [目录]` | 生成 `develop / review / verify` 会话简报和 Codex CLI 启动命令 |
| `workbench session review [目录] --base <基线> --head <候选>` | 生成固定两个提交的只读审阅简报 |
| `workbench verify --head <候选> [--project <目录>] -- <命令> [参数]` | 在本机临时副本中运行已提交候选的 Gate，输出 JSON 回执并返回退出码 |
| `workbench multica plan`、`workbench multica apply` | 只读盘点，或交互安装、升级和验收。见 [Multica 说明](../components/multica/README.md) |
| `workbench service <服务> <操作>` | 管理工作台托管的服务，见下表 |

`--agent` 支持 `codex / cursor / claudecode / qwen / qoder / openclaw`。`--skill` 和 `--group` 互斥，都可搭配 `--agent`。用户级安装会跳过 `install-scope: project`。常规安装跳过生活组和 Feitato，单项安装也会拒绝 Feitato 成员。使用 `workbench install skills --skill <已注册名称>` 单项安装其他项目级 Skill 时自动选择 Kit 项目，Codex 读取项目的 `.agents/skills/`。通过底层安装器安装到其他项目时，使用 `scripts/install_skills.sh --dir <项目目录> --skill <已注册名称>`。普通 Skill 可省略该标签，保持可装到用户级。Cursor 的用户级 Skill 安装到 `~/.cursor/skills/`，通过 Skill 的 `icon` 显示 Custom Mode 徽章。`agents/openai.yaml` 的大小图字段都写出选定图标的文件名，安装器按这个名字复制同名的 [Codex 图标母版](../assets/skill-icons/README.md)。

Feitato 安装和检查从目标目录定位 Git 仓库根。可传绝对路径、相对路径或仓库子目录。省略目录时使用当前 Git 项目。从 Kit 安装到另一项目时运行：

```bash
./workbench install feitato /path/to/project
./workbench doctor feitato /path/to/project
```

`doctor feitato` 首行用绿、黄、红标出套件通过、待处理或归属冲突，无颜色时保留状态文字。
通过表示 Skill、角色和派工配置已同步，Git 已忽略本轮受管路径。项目规约初始化和项目自身的 Gate 按目标仓库的流程验收。

同一事务安装 registry 中全部 Feitato Skill 到目标项目 `.agents/skills/`，安装
`feitato_worker` 和 `feitato_comment_reviewer` 到 `.codex/agents/`。安装回执在
`.agents/feitato-install.json`，集中记录套件成员和角色归属。许可证和第三方声明汇成一份
`.agents/feitato-notices.txt`。两份文件由安装器生成，无需逐项维护。
安装器和 Doctor 让 Git 检查本轮受管的 Skill 目录、`.agents/.install.lock`、安装回执、许可声明和角色。逐项规则、通配规则和项目本机 exclude 已覆盖这些路径时，项目根 `.gitignore` 保持原样。安装器只为 Git 尚未忽略的受管路径在根 `.gitignore` 末尾追加逐项规则。`.codex/config.toml` 仅在内容与安装器生成的单行派工开关完全一致时纳入检查。项目如果后来要共享这份配置，可以移除对应规则后提交。已跟踪的文件仍由项目管理，安装不改 Git 暂存区。
需要创建、重构或审计 Skill 时，Feitato 使用本机全局安装的 `feipi-skill-govern`。该依赖由机器配置提供。
现有连接器、个人配置和其他角色原样保留。
同名非托管角色仅在字节相同的情况下沿用。目标项目的 `.codex/config.toml` 缺少 Codex 派工开关时，安装器在保留现有配置的前提下加入 `features.multi_agent_v2 = true`，兼容 `[features]`、`["features"]` 和内联表等写法。显式禁用或角色归属冲突时报告路径并停止。

派工时，Mode 按目标仓库的协议准备交接、验证和回执。两个角色从同版 `worker.md` 接续，并按目标仓库的格式回报。安装过旧版角色时，用同一安装命令更新受管副本，再运行项目自己的 Gate。

套件安装只核文件、配置与归属，分别报告套件和规约初始化状态。它不启动 Codex，目标项目的 `AGENTS.md` 和其他规约保持原样。

首次安装后，在输出所示的目标仓库新开 Codex 会话，粘贴两条 `---` 之间的提示词。按 Codex 的项目级信任机制加载项目配置。`$feitato-mode` 沿 `AGENTS.md` 递归核对项目规约和引用文档，在提示词授权内修订已证实的流程重叠并保留项目合同及门禁。你可以在提示词中缩小写入范围。根规约或读链改动后，从新会话核对加载并跑一个小型验证任务。

升级沿用同一安装命令。先运行 `doctor feitato` 查看计划。安装器以 Kit 当前注册表和实际打包内容对比目标安装副本：

- 当前新增的成员直接安装。内容、文件权限或包内路径变了的受管 Skill 整包替换，源包已经删除的文件也随旧副本移除。相同的包跳过。
- 升级 V1 时，根据旧来源标记或链接确认归属。迁移链接时，Git 忽略判定以安装后的 Skill 目录为准。原 Kit 已移走时，可以用 V1 安装回执和旧来源标记确认复制的 Skill。安装器整包替换旧副本，移除注册表已退役的受管 Skill 和内容仍与回执一致的退役角色，最后写入 V2 回执。逐份许可证、声明和来源标记随旧副本移除。以后按 V2 回执核对归属。
- 项目自有入口原样保留。遇到归属不明的同名 Skill 或已改动的现役角色，先报告冲突。受管 Skill 中的项目定制请移到自己的规则或独立 Skill，整包替换会覆盖原副本。

目标仅记录安装归属，无需维护发行版本号、每版差异表或手写退役清单。安装失败或收到终止信号时，安装器回滚本轮改动并保留安装期间被项目改写的路径。原文件无法安全恢复时，终端会给出仍保留的备份及 `paths.json` 的位置，以便按原路径查找备份。升级后只需按实际规约变更决定是否重新审阅。

| 服务 | 操作 |
| --- | --- |
| `litellm / searxng / crawl4ai / fastmcp / diagrams / otel / omlx / openclaw` | `up / down / restart / status / logs` |
| `litellm logs [范围]` | 默认查看网关日志，也可指定 `postgres` 或 `all` |
| `podman` | `check / ensure` |
| `startup` | `check / install / start` |

OpenClaw 使用原生 LaunchAgent。`service openclaw up` 按需注册或启动网关，并等待就绪。正在运行的网关直接复用。

修改 `components/mac/config/omlx-service.json` 后运行 `./workbench service omlx restart`。工作台将受管键合并到 oMLX 数据目录的 `settings.json`，保留 API key、模型目录和缓存等本机值，再重启 Homebrew 服务并检查端口和 `/v1/models`。默认只监听 `127.0.0.1:8037`。启动及查状态无需 sudo。

## `.env` 本地历史

`./workbench install mac` 将 `~/.env`、`~/.env.shared` 和 `~/.env.interactive` 原样保存在 `~/.local/state/feipi-workbench/env-history/` 的同名文件中，权限设为 `0600`，按原名建立相对链接。三份文件在同一个 Git 提交中记录，原有单文件历史继续保留。首次安装可创建空文件。已有有效的自定义 vault 链接继续使用。两份现有文件内容冲突时，安装保留两份并报错。

macOS 用户 LaunchAgent `com.feipi.env-history` 在安装、登录和文件变更时记录内容，每分钟补查。没有图形登录会话时，下次登录再加载任务。

历史保存在 `~/.local/state/feipi-workbench/env-history.git`，仓库权限为 `0700`，无远端并禁用 Git 传输协议。历史含凭据原文，仅供本机使用。旧 env vault 历史仍可在原路径查看。快速连写或休眠期间的修改以任务读到的稳定版本为准。

```bash
git --git-dir="$HOME/.local/state/feipi-workbench/env-history.git" \
  log --date=iso --format='%h %ad' -- .env .env.shared .env.interactive
```

用 `git --git-dir="$HOME/.local/state/feipi-workbench/env-history.git" show <提交编号>:.env` 取出某一版，将输出重定向到权限为 `0600` 的本机文件。

## 换机传输

全新重建时，将凭据手动写入新机的 `~/.env`，设为仅当前用户可读写（`chmod 600 ~/.env`）。已有 env vault 链接时，更新它指向的文件。按需恢复 `.env.shared` 和 `.env.interactive`，用仓库安装三个 Zsh 入口和受管配置。新 Mac 使用自己的 SSH 密钥和授权。

一次性脚本 `tmp/copy-data.sh` 已被 Git 忽略。它只复制 `~/Documents/life/` 下的 `child-growth-diary`、`家庭健康`、`2028.装修/home-renovation-playbook-2028` 和 `2030.房地产`。

在新机仓库根运行 `bash tmp/copy-data.sh`，输入旧 Mac 的用户名和 IP。脚本用 SSH 和 rsync 列出过滤前后的普通文件数和逻辑大小，按 B、KB、MB、GB 等单位显示。任一目录过滤后为空即停止。输入 `y` 后才复制到新机 HOME 的对应位置。传输排除临时文件、密钥、设备身份、登录状态和模型权重，复制后按同一过滤规则核对内容。

家庭私仓用 00-Inbox 保留原件、10-Diary 保存日记、40-Records/care 保存按日照护记录。换机应恢复私仓 main 与独立备份，核对历史、原件和来源引用。由共享 Python 环境在家庭仓根运行 `python3 -B -m growth.reader --root "$PWD" --full` 重建离线页。
