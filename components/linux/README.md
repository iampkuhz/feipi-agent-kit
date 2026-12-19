# Linux 终端

支持 Alibaba Cloud Linux 3、Ubuntu 和 Debian。`install linux` 和 `doctor linux` 可用 Python 3.6 及以上版本。其他工作台命令仍需要 Python 3.11 或更新版本。

## 安装与验证

将 Kit 的 Git 工作区放到能持久保存的用户目录，例如 `/home/admin`。以日常账号从仓库根目录运行。首次下载主题和插件需要访问 GitHub。

```bash
./workbench install linux
./workbench doctor linux
```

用安装完成时打印的命令启动。系统已安装 Zsh 时运行 `zsh -l`，用户目录安装时运行 `~/.local/bin/zsh -l`。

- Alibaba Cloud Linux 3 优先复用现有 Git、Zsh 和 Python。没有 `python3` 命令时使用系统的 `/usr/libexec/platform-python`，不替换 DNF 的解释器。
- 阿里云普通账号缺 Zsh 时，从阿里云官方镜像下载 x86_64 或 aarch64 的 Zsh RPM，校验固定的 SHA-256 后解包到 `~/.local/share/feipi-workbench/zsh-5.5.1`。这一步使用 `curl`、`sha256sum`、`rpm2archive` 和 `tar`，无需 sudo。
- 缺少其他系统包时，脚本按发行版使用 DNF、YUM 或 APT。仅安装系统包时可能需要 sudo。云终端跨实例保留文件还取决于 HOME 的持久化设置。

若提示存在 `~/.zshrc.zwc`，请先将这份编译缓存移到备份位置再重试。Zsh 可能优先执行它，导致新配置无法生效。

工作台保留原登录 Shell。试用后输入 `exit` 返回。若希望以后登录自动进入 Zsh，在系统允许时自行运行 `chsh -s "$(command -v zsh)"`，重新登录生效。

在 Kit 根目录的新 Zsh 中检查以下行为。

- Spaceship 提示符显示当前目录和 Git 分支。若分支图标显示方框，检查本地终端字体是否支持 Powerline 字形。
- 运行 `gst` 查看 Git 状态。输入 `print workb` 后按 Tab，应该补全为 `print workbench`。执行一次，再输入相同前缀，按 → 接受历史建议。观察命令行语法高亮。
- 再次运行安装和检查。配置和依赖均未变化时，无需重新下载，也不会产生第二份备份。

## 配置与恢复

- 仅接管 `~/.zshrc`。原来的普通文件先备份到 `~/.local/state/feipi-workbench/linux-backup-*/.zshrc`，安装时打印准确位置。已有外部链接会中止发布。已有 `~/.zsh_config` 和 `~/.oh-my-zsh` 保持原样。使用自定义 `ZDOTDIR` 时，先确认 Zsh 实际读取的是 HOME 下的入口。
- 入口通过相对链接指向 `~/.local/share/feipi-workbench/linux/dotfiles/.zshrc`。它在交互启动时读取本机可信的 `~/.env`，按 Shell 代码执行并导出变量，再加载运行副本下的编号模块。安装与检查都不执行或复制 `~/.env`。不要把凭据写入 Kit。
- 插件只启用 Git、zsh-autosuggestions、fast-syntax-highlighting。已安装 Neovim 时才设置 `vi` 和 `vim` 别名。保留本机的语言和编辑器设置。第一期不安装开发工具链、AI 客户端或服务。
- 在 [zsh](zsh) 中修改公开配置，在 [ohmyzsh.sh](bootstrap/ohmyzsh.sh) 中维护四个上游 Git 提交。再次执行安装命令发布更新。启动时关闭自动更新。`doctor linux` 离线核对依赖版本、入口、运行文件和回执。运行副本有本机修改时先保留现场，核对后再更新。
- 配置发布失败会尝试还原原入口、配置副本和回执。已安装的软件包和下载的依赖会保留。需要手动还原时，先运行 `readlink ~/.zshrc` 确认仍指向上述工作台入口，移走该链接，再从安装时打印的备份位置复制原文件到 `~/.zshrc`。原先没有该文件时只移走链接。

## 维护者回归

在已有 Git、Zsh 和 Python 3.11+ 的开发机运行。每次选一条命令，容器验证已包含离线回归。

| 场景 | 仓库根目录命令 |
| --- | --- |
| 日常修改和 Kit CI，临时 HOME、本地 Git 依赖、失败回滚 | `python3 scripts/harness/kit_ci.py linux` |
| 复现阿里云环境，使用官方镜像、普通账号和系统 Python | `python3 components/linux/tests/verify.py --containers alinux3` |
| 并行实测阿里云、Ubuntu 24.04、Debian 12 | `python3 components/linux/tests/verify.py --containers` |

容器模式需要联网和已启动的 Podman。只复用 `localhost/kit-linux-test` 系统依赖镜像。每轮使用新容器和独立 Git 副本，检查首次安装、原文件备份、禁止 Git 联网后重装、登录与插件。成功按环境输出一行，失败显示末尾诊断并返回非零。真实按键可按上面的步骤复验。
