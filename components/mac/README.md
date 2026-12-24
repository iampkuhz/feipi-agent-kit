# iampkuhz dotfiles

日常操作统一从仓库根目录 `./workbench` 进入；本目录命令供组件维护与显式源码调试。应用、回收与恢复见 [工作台手册](../../docs/workbench.md)。原独立仓库仅留作历史回退。

保存 Mac 研发环境的依赖声明、Zsh/Neovim 配置和 HHKB/iTerm2 小配置。
共享依赖在本目录 `Brewfile`，完整应用清单在 `Brewfile.apps`，单机选择在忽略的 `Brewfile.local`。

| 我现在想做什么 | 读哪份说明 |
| --- | --- |
| 新 Mac 先装什么、怎么确认、按什么顺序执行 | [首次安装与依赖顺序](docs/setup.md) |
| 检查配置、处理安装失败、补装或主动升级 | [日常检查与故障恢复](docs/maintenance.md) |

## 常用入口

已有 Mac 拉取配置后，只需在仓库根目录执行 `./workbench install mac` 并新开终端。按需选择以下入口。

```bash
./workbench install mac         # 本地发布配置和环境历史
./workbench upgrade mac         # 仅补装和升级软件，可在末尾加 brew、tools 或 apps
./workbench install mac --full  # 新机一次装齐依赖并发布配置

# 安装后新开终端
./workbench doctor mac
bash components/mac/bootstrap/check.sh
bash components/mac/bootstrap/brew.sh check
```

本地发布需要 Git、Python 3.11+ 和 Stow，保留原有冲突检查与回滚。补装和升级软件时可[按组选择](docs/maintenance.md)。全量更新依次处理 Homebrew、Node/npm、Rust、Agent CLI、oh-my-zsh、桌面清单和原生桌面应用。
Agent CLI 的安装渠道、升级方式及账号准备见 [首次安装](docs/setup.md)。

`./workbench install mac` 用 Stow 将运行目录中的 Zsh、Neovim 和 Qwen 语言配置链接到 HOME。Karabiner 和 iTerm2 已有的个人配置原位保留，缺少时补入仓库模板。[共享 Zsh 配置](../zsh/README.md) 先准备开发工具，`.zshrc` 只加载交互模块和原有个人扩展。`bash components/mac/bootstrap/check.sh` 核对链接与源码。系统授权及按键在应用中验证。
修改初始化脚本后执行 `bash components/mac/bootstrap/test.sh`，在隔离 HOME 中验证 Bash、Zsh 和安装顺序。

密钥、认证、模型、缓存和生成物不入 Git；临时分析放 `tmp/`，不作为配置来源。
LiteLLM/PostgreSQL、SearxNG、Crawl4AI 的服务定义与启动配置归 `feipi-agent-kit`，本仓库只准备机器依赖。
