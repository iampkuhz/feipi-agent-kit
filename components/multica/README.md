# Multica 工程配置

在运行本机 Multica daemon 的管理员终端执行 `./workbench multica apply`。同一 Multica 服务上的同一个 Workspace ID 只显示一行，可见工作区名称和连接它的 CLI profile。只有一个工作区候选时直接使用，多个时按序号选择。

命令在所选工作区及其连接的 daemon 中筛选在线的本地 Codex runtime，同一个 runtime ID 只出现一次。只有一个候选时直接使用，多个时按名称和完整 runtime ID 列出并请用户选择，零候选时退出。命令显示实际采用的 CLI profile，并以该登录身份同步工程字段、工作区 Skill、Agent、工程 Squad 和 Workflow。

工作区内已有同名 Agent 时，命令逐个询问是否替换。输入 `y` 或 `yes` 会沿用原 UUID 更新配置，并在需要时切换到选定的 runtime、恢复归档的 Agent。直接回车、输入 `n` 或结束输入会取消该 Agent 的替换。其他 Agent 继续处理，本轮跳过仅供已取消角色使用的 Skill，以及引用这些角色的 Squad 或 Workflow。若有多个同名记录，命令会在写入前报错。

发布回执会显示 Squad 的 key、名称、版本和 UUID，以及 Workflow 的 key、名称和 UUID。用 `multica squad get <Squad UUID> --output json` 查负责人、说明和发布版本，用 `multica squad member list <Squad UUID>` 查成员及职责。

项目绑定是单独的平台操作。要让项目使用已发布的流程，在同一工作区用原生 `multica project workflow set <项目> <回执中的 Workflow UUID>`。更新配置后，用 `multica project workflow get <项目> --output json` 读回项目实际使用的 Workflow，逐席核对接手顺序、接收者和前进／退回路线，记录部署版本和读回结果。换列、建卡、评论与交付按 [Multica 项目与任务协作 Skill](../../skills/collaboration/feipi-multica-manage-tasks/SKILL.md) 执行。

建卡和维护 Description 从工单协作 Skill 根读 `templates/task.md`，短进展读 `templates/progress.md`。进入工程 Workflow 后，各席先完整读共享 Worker，再完整读本席入口和命中的 Playbook。办理工单时调用工单协作 Skill，从同一包根读本席交接模板，静默发布并读回交接后再换列。分析席维护当前任务约定。未产出的材料由对应产出席在可取回时交接，必需缺项写明负责人和恢复条件。

协调席受托在工程 Workflow 项目建卡时，默认直接建为 Todo，由 Workflow 在建卡时派发给分析席。明确只登记或延期且未指定起始状态时用 Backlog。已准备推进但有具体外部条件挡住当前工作时进入 Blocked，记录缺项、负责人和恢复条件。

[配置维护](maintenance/README.md) · [Agent 字段示例](maintenance/agent.example.jsonc)
