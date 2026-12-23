# Kit 持续集成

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

`python3 scripts/harness/kit_ci.py plan` 输出计划。用 `python3 scripts/harness/kit_ci.py multica-1` 等命令单独复现。操作 Skill 原有 `tests/run.sh` 默认仍连跑两套测试，矩阵中的 `operations` 传 `--skill-only`，组件只由四个分组执行。

每个组件进程重新发现全部用例，按预计秒数从长到短分给累计最短的一组。测试 ID 决定同权重次序，执行仍保留发现顺序。耗时表记录主要慢项和其余用例的模块均值，新用例自动入组。计时只影响分组，不决定是否执行。发现失败、重复 ID、无法分满四组都必须失败。

清理后的 698 个 ID 与四组并集逐一相等且无重叠。Linux 同环境并发实测 173、174、177、174 项，分别 67.2、66.7、60.9、63.5 秒。Skill 234 项 22.7 秒。包含 1 项 macOS 专属跳过。两项 CI 契约测试覆盖分配和门禁。各任务耗时不包含 GitHub 排队和检出。

`Kit verification` 始终汇总计划和矩阵结果。两者都成功且工作流未取消才能通过。矩阵不按条件跳过任务，未命中的检查从计划中排除。任何已选任务失败、被取消或整个矩阵跳过，都不能视为验证成功。

## 范围与依赖

[选择器](../../scripts/harness/kit_ci.py) 在主干 PR 上校验试合并的两个父提交，比较主干基线与试合并树。重命名同时计入旧路径和新路径，多模块取并集。缺提交、无法读取或解码差异、无变更、未知路径均回退全量。每周一香港时间 04:17 定时触发全量，也可手动触发。

| 改动 | 除必跑治理和 CI 契约外的检查 |
| --- | --- |
| CHANGELOG.md | 无 |
| README.md、Mac 安装文档 | 项目装配 |
| Linux 终端组件、Linux 和工作台入口测试 | `linux` 组运行 Linux 离线发布、Zsh 启动及工作台回归。Actions 先准备 Zsh 等系统依赖 |
| Mac 组件、环境历史及服务启动测试 | `mac` 组在 macOS 上用真实 Stow 和 Zsh 验证迁移、离线安装、环境历史与启动配置 |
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
