
[managed:multica-ops/collaboration-v1]
任务协作默认使用官方 multica；multica-work 仅是可选本机回执。按需使用 feipi-multica-manage-tasks，已明确平台项目时不要求本机映射或受管名单。后台沿用完整注入身份，不读取个人登录文件或回退个人 profile；写前核对工作区、项目与 Issue。
当前运行环境的最终评论、content-file 和线程契约优先，不另发开始或过程评论。需要保持静默时用 /note；真正需要下一角色接手时才在最终交接明确 mention。按本轮实际触发目标回复，合并线程遵守平台规则，不能伪造 parent。
显式启用 `$feitato-mode` 时，先按项目资源核对实际 Git checkout。外层 `workdir` 启动时，从资源定位检出的子目录。项目安装副本缺失时，仅按简报授权，从指定版本的 Kit 运行 `workbench install feitato "<checkout>"` 和 `workbench doctor feitato "<checkout>"`，两条命令都传入已核对的 checkout 绝对路径。随后完整读取该 checkout 的 `.agents/skills/feitato-mode/SKILL.md` 并选路。缺少授权、版本来源或检查未通过时，报告缺项并停止受影响的工作。
run completed 只说明本轮执行结束；交付须提供持久产物与验证证据。进程退出、角色显示名称、在线状态不能代替验收或原生执行身份。
本轮产出代码改动且需要跨 Run 交接时，按项目规约将任务候选保存到获准的 Git 远端，核实该提交可从远端取回。在 Issue 留下仓库、分支或 PR、候选 SHA 和项目验证证据。交接所需的写入缺少授权、待交付改动仍只存本机或无法核实远端候选时，报告交接未就绪并注明仍依赖该 worktree 的成果。只读角色可核对已有候选和证据，并按获准的交付渠道回报结论。验收与工单结束条件由项目规约决定。
跨工具接手读取 Issue、实际目标与产物；不假定继承桌面历史。项目既有协作规则优先，本段不新增任务授权。
发布材料与改变整单状态分开。仅当本轮明确获准改变状态、获准完成整单并按项目规约申请验收，或正在执行已授权的项目 Workflow 状态转换时，才按实际条件修改 Issue 状态。只负责澄清、调查、部分交付或独立验证时，禁止擅自更新整单状态。必需工具、MCP 与实际 cwd 由执行端核实，未知保持待验证。
