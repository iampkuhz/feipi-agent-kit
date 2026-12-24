# Terminal 和 Agent 共用的 Zsh 开发环境

已有 Mac 从 Kit 根目录运行 `./workbench install mac` 即可快速发布配置，无需更新软件。新 Mac 首次装机用 `./workbench install mac --full`，Linux 用 `./workbench install linux`。然后新开终端或 Agent 会话。配置发布到当前用户的运行副本，工作区可以移走。无需手动加载 `.zshrc`。

## 启动与选版

| 入口 | 职责 |
| --- | --- |
| [`.zshenv`](.zshenv) | 交互与非交互 Zsh 都加载 [共享模块](.shared_zsh_config)。先读本机选项，再解析已安装工具的位置，最后注册版本管理命令 |
| [`.zprofile`](.zprofile) | 登录时在系统和个人设置之后恢复工具顺序，同时保留系统补入的路径 |
| [Mac](../mac/zsh/.zshrc) 或 [Linux](../linux/zsh/.zshrc) 的 `.zshrc` | 仅加载交互选项和各平台的 `.interactive_zsh_config`，包括编辑器、主题、补全和别名 |

共享环境不依赖交互模块。保留调用方前置的工具目录、已激活的虚拟环境、有效的 `NVM_BIN` 和 `JAVA_HOME`。未选择版本时跟随本地 nvm default、pyenv/rbenv shims 和 SDKMAN 的 current 链接。常用命令直接通过 PATH 执行，只有调用 `nvm`、`sdk`、`pyenv`、`rbenv` 才初始化管理器。启动不安装语言或执行项目脚本。Maven、Gradle 等按项目需要安装，也可以直接使用项目提供的 `./mvnw`、`./gradlew`。

Python、Bash 和其他子进程继承父进程导出的变量。直接启动的程序、`zsh -f`、使用其他 HOME 或 ZDOTDIR 的隔离任务，以及已有 Shell 快照的会话可能不会加载本配置。独立后台服务仍用自己的启动配置。

Ubuntu 上使用 `zsh -ic` 或 `zsh -lic` 且标准输入没有终端时，跳过会询问目录权限的系统补全初始化。用户交互配置仍负责加载补全，忽略权限不安全的目录。

## 本机配置

| 私有文件 | 使用场景 |
| --- | --- |
| `~/.env.shared` | 共享开发选项，例如 `NVM_DIR="$HOME/tools/nvm"`，只放允许子进程继承的值 |
| `~/.env.interactive` | 终端专用选项，例如 `EDITOR=nvim`。从该终端启动的子进程也会继承已导出的值 |
| `~/.env` | 继续在原处维护 OpenClaw、LiteLLM、代理和服务凭据。不要移走这些服务直接查找的键 |

升级时保留原文件。此前在 `~/.env` 中自行增加的任意变量不会再全部导出。将额外的开发选项放到共享或交互文件中。调用方已赋值的同名变量优先，随后按对应文件、[兼容清单](.shared_zsh_config/read-settings.zsh)和仓库缺省值取用。共享值需要供交互模块使用时只写一份。

两个新文件使用大写变量名，每行一条 `KEY=value`，支持可选的 `export`、单引号或双引号、`$HOME/` 和 `${HOME}/` 前缀。注释独占一行。避免多行、命令替换和任意变量引用。读取器只为编辑器补全识别指定的 LiteLLM 客户端引用。它不会执行环境文件。服务仍可按各自约定解析 `~/.env`。

本地模型的受限客户端凭据供交互终端和有 Codex、Claude Code 标识的会话使用。管理密钥和数据库密码不由共享模块从服务文件导出。新开的 Zsh 仍会继承父进程已有的变量。请勿将凭据放进仓库或公开日志。

## 检查

在新开的会话中运行下面两条命令，确认普通命令与子进程看到同一套已安装工具。

```bash
zsh -c 'whence -p node python3 java javac mvn gradle'
zsh -lc 'python3 -c "import shutil; print(shutil.which(\"java\"), shutil.which(\"node\"))"'
```

macOS 的 `/usr/bin/java` 可能只是系统启动器。已安装 JDK 时还应检查 `java -version` 和 `javac -version`。可选工具未安装时，对应命令会缺失。

安装会保留已有的普通 `.zshenv` 和 `.zprofile` 为同名 `.local` 文件，在相应阶段继续执行，并在用户状态目录保存备份。若目标已存在或遇到外部链接，保留原件并报告冲突。原有脚本如果自行加载服务凭据，需核对其导出范围。修改配置时请编辑源码或本机选项，避免直接修改受管副本。
