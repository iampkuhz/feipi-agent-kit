# Linux 终端

以 Alibaba Cloud Linux 3 为主要目标，保留 Ubuntu 和 Debian 的安装路径。`install linux` 和 `doctor linux` 可用 Python 3.6 及以上版本。其他工作台命令仍需要 Python 3.11 或更新版本。

## 安装与验证

将 Kit 的 Git 工作区放到能持久保存的用户目录，例如 `/home/admin`。以日常账号从仓库根目录运行。一期用户更新主干后也执行以下命令。首次下载需要访问 GitHub、阿里云镜像和 SDKMAN! 服务。

```bash
./workbench install linux
./workbench doctor linux
```

用安装完成时打印的命令启动。系统已安装 Zsh 时运行 `zsh -l`，用户目录安装时运行 `~/.local/bin/zsh -l`。

- Alibaba Cloud Linux 3 优先复用现有 Git、Zsh 和 Python。没有 `python3` 命令时使用系统的 `/usr/libexec/platform-python`，不替换 DNF 的解释器。
- 阿里云普通账号缺少 Zsh、zip 或 unzip 时，从官方 OS 和 updates 索引选取当前架构的最新包。校验索引摘要、RPM 签名和软件包身份，解包到 `~/.local/share/feipi-workbench/` 的独立版本目录，通过 `~/.local/bin` 切换入口。需要系统的 RPM Python 模块、`rpmkeys` 和 `rpm2archive`，无需 sudo。
- 缺少其他系统包时，脚本按发行版使用 DNF、YUM 或 APT。再次安装只复查本入口补装并记录的包。仅安装或更新系统包时可能需要 sudo。云终端跨实例保留文件还取决于 HOME 的持久化设置。

若提示 `.zshrc`、`.zshenv` 或 `.zprofile` 存在 `.zwc` 缓存，请先将这份编译缓存移到备份位置再重试。Zsh 可能优先执行它，导致新配置无法生效。

工作台保留原登录 Shell。试用后输入 `exit` 返回。若希望以后登录自动进入 Zsh，在系统允许时自行运行 `chsh -s "$(command -v zsh)"`，重新登录生效。

### 安装提示有本机改动

`~/.zshrc` 是运行副本的链接。编辑这个入口也会改变 `~/.local/share/feipi-workbench/linux/dotfiles/.zshrc`。更新仓库后重新安装，工作台会列出和上次发布记录不一致的文件。

1. 想先检查时，按回车退出，原配置继续生效。在 Kit 根目录运行提示中的 `git diff --no-index` 命令，左侧是仓库版本，右侧是本机版本。输出可能包含个人设置，只在本机查看。
2. 确认使用仓库版本时，重新运行 `./workbench install linux` 并输入 `y`。工作台先将有改动的受管文件按原目录结构备份到 `~/.local/state/feipi-workbench/linux-backup-*/`，校验成功后再发布。请记下终端打印的具体目录。
3. 运行 `./workbench doctor linux` 检查结果。备份不会自动执行。需要保留的环境变量按用途迁到 `~/.env.shared` 或 `~/.env.interactive`，再打开新的 Zsh 会话。

无交互终端时，发现本机改动会保留原配置并返回非零。确认允许备份并替换后，可运行 `./workbench install linux --backup-and-replace`。这个选项不能接管外部链接、未登记的文件或安装期间新增的改动。遇到未登记的文件，请先核对路径，将个人文件移出运行目录后再重试。

## 编辑器和版本管理

在新 Zsh 中运行以下命令。安装只提供管理工具，不下载或指定 Python、Node、Java 等运行时，不安装容器工具、Rust 或 AI 组件。

| 用途 | 检查方式 | 日常使用 |
| --- | --- | --- |
| Neovim | `nvim --version` | `vi` 和 `vim` 也打开 Neovim。沿用 Mac 的相对行号、两空格缩进、Ctrl-J/K 移动四行和空格后按两次 w 切换折行 |
| Python | `pyenv --version` | `pyenv versions` 查看，`pyenv local` 选择项目版本。编译新版本需另备编译器和相应开发库 |
| Node | `nvm --version` | `nvm ls` 查看，`nvm use` 按项目的 `.nvmrc` 切换 |
| SDKMAN! | `sdk version` | `sdk list` 查看可用的 SDK。为兼容系统 glibc，使用官方 Shell 命令，可能显示上游关于原生命令的迁移提示 |

配置默认使用 `~/.pyenv`、`~/.nvm` 和 `~/.sdkman`。已有安装沿用原目录和默认版本。自定义目录时，在安装和启动前导出相同的 `PYENV_ROOT`、`NVM_DIR` 或 `SDKMAN_DIR`。若已有目录不完整，先备份并核对提示的路径，工作台不会清空重装。

Neovim 复用已有的可执行文件。缺失时从 [Neovim 兼容构建](https://github.com/neovim/neovim-releases) 安装到用户目录。空配置使用 `~/.config/nvim/init.lua` 指向运行副本，遵循 `XDG_CONFIG_HOME`。已有 init.vim、init.lua 或链接目录会保留。默认配置不依赖外部插件。

在 Kit 根目录的新 Zsh 中检查以下行为。

- Spaceship 提示符显示当前目录和 Git 分支。若分支图标显示方框，检查本地终端字体是否支持 Powerline 字形。
- 运行 `gst` 查看 Git 状态。输入 `print workb` 后按 Tab，应该补全为 `print workbench`。执行一次，再输入相同前缀，按 → 接受历史建议。观察命令行语法高亮。
- 再次运行安装和检查。配置和依赖均未变化时，无需重新下载，也不会产生第二份备份。

## 配置与恢复

- 发布[共享环境](../zsh/README.md)的 `.zshenv`、`.zprofile` 和 Linux 交互入口 `~/.zshrc`。原来的普通文件先备份到 `~/.local/state/feipi-workbench/linux-backup-*/.zshrc`，安装时打印准确位置。已有外部链接会中止发布。已有 `~/.zsh_config` 和 `~/.oh-my-zsh` 保持原样。使用自定义 `ZDOTDIR` 时，先确认 Zsh 实际读取的是 HOME 下的入口。
- 入口通过相对链接指向 `~/.local/share/feipi-workbench/linux/dotfiles/`。共享和交互选项分别来自 `~/.env.shared`、`~/.env.interactive`，可按需自行创建。旧 `~/.env` 只按兼容清单读取。Linux 不安装 macOS 的历史任务。不要把凭据写入 Kit。
- 插件只启用 Git、zsh-autosuggestions、fast-syntax-highlighting。保留本机的语言和编辑器环境变量。
- 在 [zsh](zsh) 和 [neovim](neovim) 中修改公开配置。再次执行安装时，[ohmyzsh.sh](bootstrap/ohmyzsh.sh) 检查四个同源 Git 仓库的默认分支，[releases.py](bootstrap/releases.py) 查询四个工具的官方稳定版。下载包按发布资产校验 SHA-256，pyenv 和 nvm 按正式标签取回 Git 对象。已有工具在上游不可达时可离线复用，输出会标明未核实更新。
- 管理器只替换受管代码。用户安装的运行时、SDK、项目选择及其他来源的安装会保留。发现受管程序文件被手工修改时，升级会停止。登录和 `doctor linux` 不查询更新。
- 配置发布失败会尝试还原原入口、配置副本和回执。已安装的软件包和下载的依赖会保留。需要手动还原时，先运行 `readlink ~/.zshrc` 确认仍指向上述工作台入口，移走该链接，再从安装时打印的备份位置复制原文件到 `~/.zshrc`。原先没有该文件时只移走链接。

## 维护者回归

在已有 Git、Zsh 和 Python 3.11+ 的开发机运行。每次选一条命令，容器验证已包含离线回归。

| 场景 | 仓库根目录命令 |
| --- | --- |
| 日常修改和 Kit CI，临时 HOME、本地 Git 依赖、失败回滚 | `python3 scripts/harness/kit_ci.py linux` |
| Alibaba Cloud Linux 3 官方镜像，普通账号和系统 Python | `python3 components/linux/tests/verify.py --containers` |

容器模式只验证 Alibaba Cloud Linux 3，兼容原命令末尾的 `alinux3`。开发机需要能联网且已启动 Podman。只复用系统依赖镜像，每轮新建容器和独立 Git 副本，检查安装、离线复装、原文件与版本选择、Zsh 登录、插件、版本管理命令和无界面 Neovim 配置。成功仅输出耗时摘要，失败显示末尾诊断并返回非零。
