# Kit 持续集成

## 本机 ARM64 Runner

Kit 只接受仓库所有者在本仓库向 `main` 发起的 PR，以及所有者从 `main` 手动触发的全量检查。已关闭每周定时触发。GitHub 仍负责身份、事件、检查结果和分支保护。所有任务由本机专用标签 `feipi-kit-arm64` 执行，离线期间任务会排队。

- 仓库保持公开。新建 PR 限协作者，目前唯一协作者为所有者。所有外部贡献者工作流需要审批。不要为外部 PR 开放此 Runner。新增协作者、授权应用或改变仓库权限前，先停用 Runner 并复核边界。
- [跨平台持续集成](../../.github/workflows/continuous-integration.yml) 按 PR 编号和标题标识运行，手动全量检查显示为「main · 全量回归」。工作流不签出候选，不使用外部 Action。作业启动时，[本机入口](../../scripts/kit_runner/job.py) 校验账号 ID、初始发起人、重跑人、PR 作者、同仓来源、试合并父提交及工作流原文。拒绝 fork、其他工作流和未核准改动。身份检查识别 GitHub 账号，无法区分本人点击和已获本人授权的工具。
- macOS 任务只读系统工具和本轮副本，在临时目录内写入并禁止联网。其他组用本机 Podman 的 Docker 兼容接口，Ubuntu 24.04 和 Alibaba Cloud Linux 3 均为 ARM64。每次用无网络、无宿主挂载的普通账号容器，测试只能收到候选归档。Linux 组额外验证阿里云系统 Zsh、环境选项与 Python 子进程。真实联网装机另用 `python3 -B components/linux/tests/verify.py --containers` 验证。
- Runner 随当前账户登录启动，需要联网取回公开仓库的 Git 对象并上报结果。只有受信入口拉取 Git 对象时会使用 macOS 已启用的本机回环 HTTPS 代理，未配置时直连。测试进程不继承代理。GitHub 日志公开，勿在测试中使用真实凭据。若需开放外部贡献，请先迁往独立的受控执行环境。

### 安装与维护

在所有者的 Apple Silicon Mac 上准备好 GitHub CLI 管理权限、Homebrew Python 3.11 以上、Git、Stow、ShellCheck、shfmt、Neovim、jq、Zsh、Docker CLI 和已启动的默认 Podman 机器。Homebrew 抽样只需要 `brew install tree` 一项，已有时复用。仅在本机已审阅、已提交的受信代码上运行以下命令。不要从待验 PR 自动部署。

```bash
python3 -IB scripts/kit_runner/install.py
gh api repos/iampkuhz/feipi-agent-kit/actions/runners --jq '.runners[] | {name,status,busy}'
```

控制脚本和 Runner 身份保存在用户专属的 `~/.local/share/feipi-workbench/kit-runner/`，不纳入 Git。更新工作流、执行器、检查分组或容器镜像时，先独立核验变更，再在空闲时重新部署。工作流未与本机受信副本对齐时会停止。Podman 机器或接口路径发生变化时也需重新核对并部署。

需要停用时运行 `launchctl bootout "gui/$(id -u)/com.feipi.kit-runner"`。永久下线还需移走对应的个人 LaunchAgent 文件，并在 GitHub 的 Actions 设置中移除该 Runner。保留分支要求的 `Kit verification`，在启用新的执行环境之前不合入。

## 测试清理记录

[主干基线](https://github.com/iampkuhz/feipi-agent-kit/actions/runs/50452844704/job/155674697501) 的单个验证任务约 646 秒。Multica 组件 700 项约 476 秒，操作 Skill 235 项约 42 秒。仓库治理约 53 秒，Feitato 安装约 42 秒。

按输入、触发动作和可观察结果比对两个测试目录，保留独立的身份、异常时机和端到端路径。清理后组件 698 项，Skill 234 项。

| 去掉的独立用例 | 剩余覆盖 |
| --- | --- |
| `test_crash_after_send_only_original_can_reconcile` | `test_split_ledgers_cannot_duplicate_or_bypass_pending_operation` 同样在发送后退出，拒绝另一候选，原请求查回后断言只有一次发布。还验证第二本账本不能绕过未决操作。 |
| `test_apply_updates_field_description_without_recreating_the_field` | 在 `test_device_stays_on_new_local_runtime` 首次装配中放入旧字段，检查 ID 不变、说明更新，省去一次全量安装。空工作区首次创建仍由工作流发布用例覆盖。 |
| `test_join_during_read_only_check` | 在 `test_reply` 已恢复的同一张卡上注入唤醒合并，确认拒绝且仅换列一次，恢复触发信息再查重新阻塞。首次换列期间出现合并的用例仍独立运行。 |

清理后在 Linux arm64、Python 3.13 的隔离容器中计时，启用 init 回收孤儿进程。临时按测试 ID 分五个进程运行组件，另一个进程运行 Skill，合计 76.1 秒。组件 698 项含仅 macOS 运行的跳过项 1 个，Skill 234 项耗时 29.8 秒。此处计时用于分组，不能与 GitHub 串行基线直接相减。

## 并行验证

GitHub 上只有一个必需作业 `Kit verification`，分支保护和 Multica 按此名称识别结果。单个自托管 Runner 一次只接一个作业。[原全量运行](https://github.com/iampkuhz/feipi-agent-kit/actions/runs/51540772228) 的 14 个矩阵作业逐一执行。现在使用 [GitHub Actions 并行步骤](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idstepsparallel)，在同一次作业内完成以下步骤。

1. 按试合并差异生成检查计划，将候选归档一次。计划、归档与单项结果放在 Runner 为该作业清理的临时目录内，候选进程不能访问该目录。
2. 同时启动一个 macOS 组和四个 Linux 组。每组按工作流中的清单依次运行与计划相交的检查。各组分摊 Multica 四个分片，其他检查按职责和实测耗时搭配。每项检查各自解包到新的隔离环境。Linux 容器每个最多使用 768 MiB，四组共计不超过 3 GiB。
3. 运行摘要逐项列出通过、失败或缺失及耗时。空计划、重复执行、计划内缺项、失败和取消都阻止合入。组内单项失败后继续收集后续检查结果。

新增检查时，在 [检查清单](../../scripts/harness/kit_ci.py) 登记命令和影响范围，在工作流选择一个执行组。契约测试要求全部检查恰好分配一次。用 `python3 scripts/harness/kit_ci.py plan` 查看计划，用 `python3 scripts/harness/kit_ci.py multica-1` 等命令单独复现。操作 Skill 原有 `tests/run.sh` 默认仍连跑两套测试，CI 中的 `operations` 传 `--skill-only`，组件只由四个分组执行。

每个组件进程重新发现全部用例，按预计秒数从长到短分给累计最短的一组。测试 ID 决定同权重次序，执行仍保留发现顺序。耗时表记录主要慢项和其余用例的模块均值，新用例自动入组。计时只影响分组，不决定是否执行。发现失败、重复 ID、无法分满四组都必须失败。

清理后的 698 个 ID 与四组并集逐一相等且无重叠。Linux 同环境并发实测 173、174、177、174 项，分别 67.2、66.7、60.9、63.5 秒。Skill 234 项 22.7 秒。包含 1 项 macOS 专属跳过。两项 CI 契约测试覆盖分配和门禁。各任务耗时不包含 GitHub 排队和检出。

## 范围与依赖

[选择器](../../scripts/harness/kit_ci.py) 使用已核对的试合并树与主干基线的差异。重命名同时计入旧路径和新路径，多模块取并集。无变更、未知路径和手动回归执行全量。无法核对候选身份或读取试合并时停止。

| 改动 | 除必跑治理和 CI 契约外的检查 |
| --- | --- |
| CHANGELOG.md | 无 |
| README.md、Mac 安装文档 | 项目装配 |
| Linux 终端组件、Linux 和工作台入口测试 | `linux` 组运行 Linux 离线发布、Zsh 启动及工作台回归。Actions 先准备 Zsh 等系统依赖 |
| Mac 组件、环境历史及服务启动测试 | `mac` 组用真实 Stow 和 Zsh 验证迁移、离线安装、环境历史与启动配置。Homebrew 只读核对 `tree` 的安装回执并运行一次，禁止批量安装、更新及下载桌面应用。[提交前的真实宿主机验证](../../components/mac/docs/maintenance.md#提交前验收)由开发者在 CI 外完成 |
| Zsh 行为测试 | macOS 和 Linux 各跑一次。共享的 `components/zsh/` 与 Workbench 发布代码走全量 |
| OpenClaw | 原有离线回归和 macOS 安装、微信凭据链接检查 |
| 双语阅读 | 运行对应 Skill 的回归 |
| 生活组 Skill、用户级 CLI 管理及其测试 | Linux 组检查选装、升级、失败恢复及网盘文件取回流程 |
| 视频与小红书 Skill | 视频选轨、OpenCLI、笔记图序、OpenClaw 分发和 Multica 组件内的工作区打包 |
| Multica 组件、三个协作 Skill、Multica 项目文档 | 操作 Skill 与组件四组 |
| Feitato 安装、Agent 配置、本机 Gate 的测试文件 | 对应入口，安装和 Agent 配置还跑项目装配 |
| CI、工作区技能清单、公共框架、共享依赖及未列范围 | 全量 |

选择器和汇总门禁的契约用 `python3 -m unittest discover -s tests/workbench -p test_kit_ci.py` 验证。覆盖真实 Git 试合并和改名、跨模块、双平台终端、未知路径与失败情况。全量仍为组件 698 项和 Skill 234 项。没有跨提交或跨环境复用测试结果。

## 慢项复测

清理后耗时最长的 20 项中，16 项在 `test_commands`。同一次 Workbench 进程现在直接调用原模拟 CLI 的参数处理函数，管理 API 共用该次模拟状态。不同测试、不同 Workbench 进程仍通过各自临时目录隔离。完整首次安装和重复发布、清单失败、交付门禁仍运行独立命令。历史重排、重审耗尽、Git 重入和交接超时保留原有独立证据与边界。Skill 的 PR 事件组合改用进程内 handoff，命令入口仍覆盖每种参数、别名和跨类型误匹配。

同一 Linux 容器配置、相同的临时五组划分下，698 项组件用例耗时之和由 322.1 秒降至 163.1 秒，原最慢 20 项由 225.0 秒降至 77.8 秒。按新权重重新执行正式四组，173、175、173、177 项分别用时 33.0、34.3、31.8、35.5 秒，含 1 项 macOS 专属跳过。Skill 234 项 21.6 秒。原主干在 macOS 的串行基线为组件 700 项 524.4 秒、Skill 235 项 74.5 秒。不同平台和并发度的数据分开使用。
