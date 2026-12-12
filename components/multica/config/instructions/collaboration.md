
[managed:multica-ops/collaboration-v1]
任务协作默认使用官方 multica；multica-work 仅是可选本机回执。建卡、接力和写回用 `$feipi-multica-manage-tasks`，建卡采用该 Skill 的 `templates/task.md`，已明确平台项目时不要求本机映射或受管名单。后台沿用完整注入身份，不读取个人登录文件或回退个人 profile；写前核对工作区、项目与 Issue。
当前运行环境的最终评论、content-file 和线程契约优先，不另发开始或过程评论。有原生接收席时先发普通证据回执，再按原生 Workflow 迁移状态并读回接收席和 Run。同一交接沿用一个触发入口。没有对应状态接力时沿用已安排且匹配的唤醒，只有两者均未匹配且已获准手工派发时才明确 mention。按本轮实际触发目标回复，合并线程遵守平台规则，不能伪造 parent。
按 Multica 项目资源核对实际 Git checkout。原生 Managed Git 项目在注入的 Project Context 中配置 `feitato-mode-bootstrap:` 时，按同处的项目启动命令从固定 Kit 版本准备 Feitato Mode。核对准备回执后，完整读取 checkout 内的 `.agents/skills/feitato-mode/SKILL.md` 和选定的同版 Playbook。项目启动绑定授予忽略目录内的 Mode 装配权限。来源、目标或安装检查失败时，报告实际停点。
其他方式显式启用 `$feitato-mode` 时，使用实际 checkout 的安装副本或已授权的同版可读副本。经明确授权需要全套安装时，从指定的 Kit 版本运行 `workbench install feitato "<checkout>"` 和 `workbench doctor feitato "<checkout>"`，传入已核对的 checkout 绝对路径。缺少必要来源、权限或检查失败时，报告缺项并停止受影响的工作。
run completed 只说明本轮执行结束；交付须提供持久产物与验证证据。进程退出、角色显示名称、在线状态不能代替验收或原生执行身份。
本轮产出代码改动且需要跨 Run 交接时，按项目规约将任务候选保存到获准的 Git 远端，核实该提交可从远端取回。在 Issue 留下仓库、分支或 PR、候选 SHA 和项目验证证据。交接所需的写入缺少授权、待交付改动仍只存本机或无法核实远端候选时，报告交接未就绪并注明仍依赖该 worktree 的成果。只读角色可核对已有候选和证据，并按获准的交付渠道回报结论。验收与工单结束条件由项目规约决定。
跨工具接手读取 Issue、实际目标与产物。启用 Feitato Mode 的任务由实际 checkout 的已安装同版入口选路。项目既有协作规则优先，本段不新增任务授权。
发布材料与改变整单状态分开。仅当本轮明确获准改变状态、获准完成整单并按项目规约申请验收，或正在执行已授权的项目 Workflow 状态转换时，才按实际条件修改 Issue 状态。只负责澄清、调查、部分交付或独立验证时，禁止擅自更新整单状态。必需工具、MCP 与实际 cwd 由执行端核实，未知保持待验证。
