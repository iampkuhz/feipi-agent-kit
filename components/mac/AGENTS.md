# Repository Guidelines

## 项目结构与模块组织
- `bootstrap/`：macOS、Homebrew、Rust 等初始化脚本。
- `docs/setup.md`：首次准备、固定依赖顺序与人工验收；`docs/maintenance.md`：日常命令、重试与维护边界。
- `zsh/` 保存 Mac 交互配置。共享入口、工具路径、受限的私有选项读取在 `components/zsh/`。路径和版本选择不依赖交互模块。
- `neovim/`：Neovim 配置根目录 `neovim/.config/nvim/`（Lua、`init.vim`、格式化配置、`lazy-lock.json`）。
- `qwen/`：发布 Qwen 的公开语言配置，主配置是参考模板。
- 根目录 `Brewfile`：共享依赖；忽略的 `Brewfile.local`：单机选择；`Brewfile.local.example`：按需示例。
- `tmp/`：临时目录，不作为配置来源。
- `desktop/`：HHKB/Karabiner 和 iTerm2 的小型 JSON 配置；不保存应用缓存、源码或凭据。

## 构建、测试与开发命令
- 仓库根 `./workbench install mac` 只发布本机配置和环境历史，用 Stow 链接到 HOME。来源检查由 `bootstrap/check.sh` 调用 `bootstrap/verify-config.sh`。
- `./workbench upgrade mac` 用 `bootstrap/run.sh` 补装和更新软件，可指定 `brew`、`tools` 或 `apps`。新机用 `./workbench install mac --full` 先安装依赖再发布配置。
- `bash bootstrap/brew.sh check|install|upgrade`：只管理根目录共享/单机 Homebrew 清单；安装时更新受管依赖，不主动 cleanup。
- `bash bootstrap/node.sh install|upgrade`：更新官方 nvm、默认 Node LTS 与 npm 工具，保留系统 Node 和项目版本。
- `bash bootstrap/rust.sh install|upgrade`、`bash bootstrap/ohmyzsh.sh install|upgrade`：安装同时更新稳定工具链及干净的受管仓库，不向 shell 启动文件追加内容。
- `bash bootstrap/check.sh`：只读检查 Bash 语法、可用时的 ShellCheck、关键命令和配置来源，不联网、不加载用户启动文件、不启动服务。
- `bash bootstrap/neovim.sh`：配置发布后联网更新 Lazy 插件、构建与有界等待，更新解析器与 Mason 工具，检查 Lua LSP、格式化及 Markdown 本机 HTTP 预览；失败非零，可修复后重跑。
- `bash bootstrap/apps.sh check|install`：检查或安装并更新桌面清单，禁用 Homebrew sudo。`Brewfile.apps.admin` 列出需要本人逐项审核的 PKG。`python3 bootstrap/verify-apps.py` 真实检查中英文 PDF 及默认 JDK。
- `bash bootstrap/desktop-extras.sh plan|check|install [all|flclash|omlx]`：更新本入口管理的官方稳定发布包，不依赖 Homebrew。`python3 bootstrap/verify-extras.py` 隔离验证 oMLX 文本及固定语音模型推理。

## 编码风格与命名规范
- Bash 脚本优先使用 `set -euo pipefail`；缩进 2 空格；函数用 `snake_case` 命名。
- Lua 配置遵循 `stylua` 默认风格；模块路径放在 `neovim/.config/nvim/lua/`。
- 新脚本文件使用小写、可读的命名（如 `bootstrap/tooling.sh`）。

## 配置新增与注释要求（重要）
- 任何新增配置必须附带中文解释说明，避免只写“裸配置”。
- 当出现首次使用的配置格式/语法（如某类 `zstyle`、`eval "$(tool init)"`、`export` 组合写法等），必须添加中文注释说明其语义与用途。
- 你对 Bash 命令熟悉，但对 Bash 脚本语义不熟悉：脚本里出现的关键流程（条件判断、循环、子进程、环境变量持久化等）要用简短中文注释解释。
- 注释尽量多，可以连续多行都有注释。但是对于非常简单、重复出现的格式，不需要重复注释

## 测试与验证
- `bash bootstrap/test.sh`：统一离线入口，要求已有 Zsh/Git/ShellCheck/shfmt。macOS 只抽查 Homebrew 的 tree 一个安装样本。C 与可用 UTF-8 locale 分别隔离回归，缺依赖不安装。
- `bash bootstrap/test-bootstrap.sh`、`bash bootstrap/test-completion-cache.sh`：替身验证阶段顺序与失败传播，以及补全生成失败时保全旧缓存。
- `bash bootstrap/test-links.sh`：在临时 HOME 中离线验证工作台发布的配置来源。
- `bash bootstrap/test-node.sh`：离线验证 NVM/Node/npm/npx 首次懒加载后保留 nvm 函数，系统 Node 回退、最新 LTS 迁移与重复更新。
- 每个脚本分别运行语法检查：`for script_file in bootstrap/*.sh; do bash -n "$script_file" || break; done`；`bash -n bootstrap/*.sh` 不会检查全部文件。
- 格式检查：`shfmt -i 2 -d bootstrap/*.sh`；ShellCheck 可用时执行 `shellcheck bootstrap/*.sh`。
- 离线测试不操作真实 HOME。通过后按本组件 `docs/maintenance.md`「提交前验收」在宿主机备份并验证受影响的入口。
- 保全任务开始前的未提交修改，按文件职责区分归属，工具或网络缺失如实报告。

## 提交与 PR 规范
- 现有提交信息简短直接（多为中文）；保持风格一致，不强制 Conventional Commits。
- PR 需包含：变更目的、影响范围（如 `zsh/`、`neovim/`）以及合并后的手工步骤。

## 安全与配置提示
- 避免提交密钥、认证状态和生成物；`.env` 保存在本机，示例文件仅放占位值。
- JSON 配置和 Neovim 回退基线 `lazy-lock.json` 必须可追踪，不用全局 `*.json` 隐藏真实配置。
- 可重建服务保存配置、Compose 与启动脚本，不提交或导出 Podman 镜像、容器和虚拟机。
- 当前桌面迁移仅限 Karabiner 和 iTerm2，不扩展到其他编辑器或中优先级设置。
- LiteLLM/PostgreSQL、SearxNG、Crawl4AI 的 Compose、启动和自启配置由 `feipi-agent-kit` 管理，不在本仓库重复维护。
- 初始化脚本会安装 Homebrew 和 Rustup 相关工具，仅在可信机器上运行。
