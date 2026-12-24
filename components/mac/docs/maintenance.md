# 日常检查与故障恢复

以下命令从仓库根目录执行。首次安装见 [setup.md](setup.md)。

| 用途 | 命令 |
| --- | --- |
| 日常发布配置和环境历史 | `./workbench install mac` |
| 新机一次装齐软件并发布配置 | `./workbench install mac --full` |
| 只更新软件，含缺失项 | `./workbench upgrade mac` |
| 共享 Homebrew 清单和本机 Brewfile.local | `./workbench upgrade mac brew` |
| Node/npm、Rust、Agent CLI、oh-my-zsh 和补全 | `./workbench upgrade mac tools` |
| Homebrew 桌面清单和原生应用 | `./workbench upgrade mac apps` |
| 检查配置差异 | `./workbench doctor mac` |
| 核对工具、脚本语法与配置来源 | `bash components/mac/bootstrap/check.sh` |
| 检查 Homebrew 清单 | `bash components/mac/bootstrap/brew.sh check` |
| 运行离线回归 | `bash components/mac/bootstrap/test.sh` |

## 失败后怎样继续

日常发布不运行 Homebrew 或软件升级。缺少 Git、Python 3.11+ 或 Stow 时先补齐工具。更新失败时可单独重跑对应组，已完成的项会核对并复用。`tools` 中的部分 Agent CLI 和 `apps` 中的桌面软件也使用 Homebrew。

从独立的 `iampkuhz/dotfiles` 升级时，直接运行 `./workbench install mac`，保留旧仓库直到安装完成。工作台从 `~/.zshrc` 确认旧仓库来源，迁移同一来源的配置链接，移除已退役的 Zsh 模块链接。旧仓库的文件不变，原链接目标记录在 `~/.local/state/feipi-workbench/mac-links-*/links.json`。个人扩展仍可放在 `~/.zsh_config/98-local.zsh`。

| 提示/现象 | 处理方法 |
| --- | --- |
| 安装时 Git 提示无法读取系统配置，如 `/opt/homebrew/etc/gitconfig` | 拉取新版后重跑 `./workbench install mac`。工作台确认系统配置访问被拒绝后，仅在列出源码和读取提交号时跳过它。无需用 sudo 安装或修改文件权限。日常 Git 命令和联网升级仍沿用原配置。 |
| CLT 无法定位 clang | 在系统界面完成 CLT 安装，再运行 `./workbench install mac --full` |
| `.zshrc` 或 Neovim 配置链接冲突 | 按报错中 `->` 后的路径核对来源。断链或未知链接原样保留。先用 `ls -ld ~/.zshrc ~/.zsh_config ~/.config/nvim` 查看链接，确认需要保留的内容后再处理 |
| `.zshrc` 来源不符 | 用 `workbench doctor mac` 确认状态。选择保留本机修改或发布仓库版本 |
| 新会话工具路径不符 | 见[共享环境](../../zsh/README.md)。Doctor 在干净 PATH 下验证两个非交互入口，个人启动脚本另在新会话核对 |
| 提示受管 Zsh 文件有本机修改 | 先保留手改内容，将交互扩展移到 `~/.zsh_config/98-local.zsh`，再恢复受管文件。可识别的旧存储工具 PATH 追加行自动备份，工具改由 `~/.local/bin/feipi-storage` 进入 |
| nvm default 无效 | 人工选择已有版本，例如 `nvm alias default <已安装版本>`，不以重装替代版本选择 |
| 已有 Rust 工具链但默认版本不可用 | 按提示执行 `rustup default <已安装版本>`，再重试 |
| oh-my-zsh 仓库有本地修改 | 自己审查和处理改动；升级不自动 stash/reset |
| 补全更新失败/输出为空/语法错误 | 原缓存保留，其他补全继续；排查提示中的对应工具后重跑 ohmyzsh.sh install |
| 部分终端插件未加载 | AWS 插件需要本地 CLI 和补全程序。缓存路径含中文时，优先通过用户私有临时目录的链接访问原缓存。若没有可用的 ASCII 入口，保留缓存补全，跳过 kubectl、docker、gh、helm、poetry、rust、uv 插件及其别名 |
| 桌面配置与仓库不同 | 可能是应用内主动调整；审查后选择同步回仓库或人工备份，再恢复；不自动覆盖 |

补全先生成临时文件，成功且通过 Zsh 语法检查后替换；错误输出不混入补全。
补全失败作为非致命警告计数，不把已安装的主题和插件判为失败；没有旧缓存时不会凭空生成可用缓存。
已有桌面配置的处理见[桌面与开发验证](#桌面与开发验证)。

## 软件更新范围

普通工具随稳定渠道更新。Node 跟随最新 LTS，Markdown 预览仅构建时使用 Yarn Classic 以兼容插件锁文件。

[`config/node-version`](../config/node-version) 默认写 `lts/*`。写 `node` 跟随最新正式版，`24.x` 或 `24.10.x` 只在对应系列中更新。项目专用版本写到项目自己的 `.nvmrc`，不修改工作台默认值。
原生桌面包按官方最新稳定发布检查 SHA-256，保留来源未知的应用。
Homebrew 引导脚本的完整性摘要只约束首次执行的脚本，Homebrew 自身通过 `brew update` 更新。
不移除其他版本的 Python。

```bash
# 安装或更新受管项，可单独重试；前置条件见 setup.md
bash components/mac/bootstrap/brew.sh install
bash components/mac/bootstrap/node.sh install
bash components/mac/bootstrap/rust.sh install
bash components/mac/bootstrap/ohmyzsh.sh install

# 兼容原有的单独升级入口
bash components/mac/bootstrap/brew.sh upgrade
brew upgrade --cask codex
bash components/mac/bootstrap/node.sh upgrade
bash components/mac/bootstrap/rust.sh upgrade
bash components/mac/bootstrap/ohmyzsh.sh upgrade
```

安装默认跟随各管理器的最新稳定渠道。Homebrew 在安装时处理清单内已有包的升级，仅检查时关闭自动更新。保留外部渠道和项目运行时。不主动 cleanup，
也不要用 `brew bundle dump --force` 覆盖共享清单。
oh-my-zsh upgrade 只允许干净仓库 `git pull --ff-only`。显式执行 `bash components/mac/bootstrap/neovim.sh` 更新并验证 Neovim 插件。
本机运行锁位于 `stdpath("state")/lazy-lock.json`，仓库中的同名文件保留为可选回退基线。

| 工具归属 | 维护约定 |
| --- | --- |
| Homebrew | 多机共用放根 Brewfile；单机软件放忽略的 Brewfile.local |
| Node/npm | 官方 nvm 更新至最新正式版，默认 Node 跟随最新 LTS，更新受管 CLI，按旧版补齐 npm 版 OpenClaw；保留系统 Node 和非 npm 管理的同名工具 |
| Rust | rustup minimal + rustfmt；安装器使用 --no-modify-path，不追加 shell 配置 |
| Python | Homebrew Python + uv；业务项目使用自己的锁文件与环境，pyenv 按需 |
| Java/Ruby | 不设默认依赖；JDK/SDKMAN/rbenv 按项目要求准备 |
| 容器 | 只默认安装 Podman/Compose 命令；不启动虚拟机或服务，不导出镜像 |

使用非默认 NVM_DIR、CARGO_HOME、ZSH 等目录时，需要让后续终端保持相同配置；不能只在某次安装临时指定。
不会从旧机恢复全部 pip/npm 包。Homebrew JDK 的注册与 PATH 按对应 `brew info` 提示处理。

## Markdown 文档转换

`./workbench upgrade mac brew` 从共享 Homebrew 清单安装 Pandoc。已有环境可单独执行 `brew install pandoc`，再用 `pandoc --version` 检查。
IntelliJ IDEA 在 **Tools → Markdown → Configure Pandoc…** 中配置 Word 导入和导出。手动配置时使用 `$(brew --prefix pandoc)/bin/pandoc` 的展开路径。

导出带 GitHub Alerts 的 PDF 时，先生成独立 HTML，再用 Chrome 打印为 PDF。`gfm+alerts` 会识别 `[!NOTE]`、`[!TIP]` 等标记。

```bash
pandoc --from=gfm+alerts --standalone --embed-resources \
  --metadata title="文档标题" README.md -o README.html
open -a "Google Chrome" README.html
```

有文档样式表时，可给 Pandoc 加 `--css=样式文件.css`，样式会随 HTML 一起封装。Chrome 使用桌面应用清单中的安装，打开 HTML 后按 `⌘P` 并选择「另存为 PDF」。

## 桌面与开发验证

桌面仅限 HHKB/Karabiner 和 iTerm2。Brewfile.local 可选 iterm2、karabiner-elements、font-jetbrains-mono-nerd-font。
安装时保留 `~/.config/karabiner/karabiner.json` 和 `~/Library/Application Support/iTerm2/DynamicProfiles/dotfiles.json` 已有的普通文件。缺少哪一项就用 Stow 补入该项模板。若应用通过工作台链接改写了配置，重装时会把改动保存在原路径的独立文件里。无需先删除文件。

`./workbench doctor mac` 会列出沿用的本机配置，只检查这些文件是否仍在原位。仓库管理的链接仍核对来源和内容。外部链接、目录占位等冲突仍需核对。

Karabiner 模板包含 HHKB-test，设备匹配 vendor 1278 / product 33。更换键盘需核对编号。使用 iTerm2 模板时在应用里选择 Dotfiles。工作台不替换其他 Profile，不恢复会话、认证或偏好数据库。应用权限、字体和按键均需人工验收。

## 提交前验收

先按[验证范围](../../../docs/governance/kit-ci.md#范围与依赖)对待提交内容做沙箱回归。Mac 组的 `test.sh` 要求已有 Bash、Zsh、Git、Stow、ShellCheck、shfmt、Neovim 和 Homebrew 安装的 `tree`。
它逐文件检查 Bash 语法，运行 ShellCheck/shfmt，再执行链接、Node、总入口和补全缓存离线测试。
可单独执行 `test-links.sh`、`test-node.sh`、`test-bootstrap.sh`、`test-completion-cache.sh` 定位失败。
测试使用隔离 HOME 和本地替身，Homebrew 只核验 `tree` 的安装回执和实际输出。

沙箱通过后，在日常 Mac 账号下对同一份代码执行实际操作。检查已有配置和备份，保留真实 HOME、Git 配置、PATH 和系统权限。涉及配置发布时，以下命令会更新本机运行副本和 ENV 监听。核对安装、检查结果及新登录 Shell 的子进程。

```bash
./workbench install mac
./workbench doctor mac
/bin/zsh -lc 'git rev-parse --verify HEAD && python3 -c "import subprocess; subprocess.run([\"node\", \"--version\"], check=True)"'
```

涉及 Homebrew 时，宿主机只用共享清单中的小工具 `tree` 验证单包安装，已装则复用。不要用全量装机、全量升级或桌面应用下载代替回归。

```bash
printf '%s\n' 'brew "tree"' | HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_CLEANUP=1 brew bundle install --no-upgrade --file=-
tree --version
```

真实插件、GUI 或业务项目有改动时，在其目标环境补验对应操作。宿主机验证失败时，修复后从受影响的沙箱检查重新开始。两阶段和 `git diff --cached --check` 都通过再提交。
