# Linux 终端

适用于 Ubuntu 和 Debian。已在 Ubuntu 24.04、Debian 12 的 arm64 容器中验证。工作台需要 Python 3.11 或更新版本。若发行版默认版本较旧，先让 `python3` 指向满足要求的版本。

## 安装与验证

在 Kit 的 Git 工作区根目录，以日常使用的账号运行。首次需要访问 GitHub，缺少系统依赖时还需要访问 APT 软件源。脚本按需安装 Git、Zsh、Python 3 和 CA 证书。普通用户只在安装系统包时用到 sudo。没有 sudo 时，可请管理员按脚本提示补齐缺项。

```bash
./workbench install linux
./workbench doctor linux
zsh -l
```

若提示存在 `~/.zshrc.zwc`，请先将这份编译缓存移到备份位置再重试。Zsh 可能优先执行它，导致新配置无法生效。

工作台保留原登录 Shell。SSH 登录后可先运行 `zsh -l` 试用，输入 `exit` 返回。若希望以后登录自动进入 Zsh，在系统允许时自行运行 `chsh -s "$(command -v zsh)"`，重新登录生效。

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

## 离线回归

已有 Git、Zsh 和 Python 3.11+ 时，在 Kit 根目录运行 `python3 scripts/harness/kit_ci.py linux`。测试使用临时 HOME 和本地 Git 仓库，覆盖重复安装、升级、链接冲突、依赖变更和失败恢复。真实主题、插件和键盘操作用上面的交互步骤验收。
