# Pstack harness 与 Codex 的净语义

固定上游 `41e400932eca14f289e7db717a70455256b6d388`。逐路径表的 Kit 对象取自正式提交 `f40ae60` 和现行暂存树 `cd84210`。历史 Pstack 发布台账提供迁入路径和历史对象，本轮发布状态以当前两棵树回读为准。

## 生成范围

在隔离固定树运行原生成器，先 `--check`、再生成、再 `--check`。541 条镜像路径的 Git blob 和模式全部复原。Claude 子树 540 条中，515 条路径、模式与 blob 同源，22 份 SKILL.md 只在 H1 后插入同一条适配首读提示，README 与 07-overnight 共改三行四个 Benny 链接。生成的 `.claude-plugin/plugin.json` 与 `pstack/plugin.json` 同字节。外层另有一份生成 README。两份 Agent 定义和实际 `pstack/docs/harness/claude-code.md` 均与 canonical 同字节。源树另有 15 条未进入镜像，即 12 个 Benny 自动化载荷、Cursor 插件清单、.gitignore 和 Logo。 [源树未镜像路径](harness-source-omissions.tsv)

## 精确入口和 Worker

- 从正式提交隔离实装，Codex 发现了精确的 `feitato-mode`、`feitato-control-ui`、`feitato-control-cli`。旧的两个 control ID 未被发现。正式 Mode 和部分路线仍引用旧 ID，当前暂存才接到已安装的新入口。纯文本首读、旧材料读取和选路各自按宿主流程实测。
- 现行模式规定绝对 Worker 路径首读，再读同版任务入口与路线，并声明目标、可见材料、最小可写范围、验收及回执。缺入口、身份不符、循环或角色缺项时报告并暂停依赖动作。已授权的独立工作继续。旧的 Cursor cache 搜索最高版本、固定模型 slug、后台字段和 Claude 命名空间均留在上游兼容层。
- 当前已安装 Worker 与 Guard 只读派工试验的 Worker 字节相同，总入口的派工段相同。实派角色按同版首读后只读指定长轨迹，父会话只回查两行。缺角色、任务授权或首读权限会在依赖动作前停。该证据不证明通用 Codex host 自带每个 Worker 的目录写入隔离。针对允许写入的角色、独立 worktree 与主任务边界，应有只写许可路径、拒绝越界及证据回执的原生复验。

## 旧宿主跳过如何承接

| 上游 Claude adapter | Codex 当前合同和边界 |
|---|---|
| 固定输出 `Skipped in Claude Code: …`，然后继续；所需 URL 或 key 可留 placeholder | 记录真正可用的精确入口和失败项，暂停依赖该证据的动作，继续无依赖的许可工作。不得把预留值作运行凭据、虚构链接或标门禁完成。 |
| Cursor Automations、webhook、routine wakes、secret request 直接跳过 | 本地候选、离线样例或人工交接可做。真实连接器、可用密钥渠道、同任务唤醒和 stop 仍须在实际授权宿主证明。 |
| 有真实 Bugbot 评论时以 forge 处理普通线程，无真实检查时跳过配置、启动、等待 | 先证实实际来源，然后只读精确声明的本包 Reference。错误路径和近名不进入专项裁决，人工评审沿一般调查。外部写入、真实 PR 状态与持续 watcher 不由本地夹具代替。 |
| 把 cloud agent 映为 worktree；无 cloud dashboard 等能力继续其他步骤 | 独立 worktree 可以作为真实可用的本地隔离，需真实角色和范围。不能以此证明外部云会话、共享工作区、跨会话唤醒或恢复动作。 |
| 以实际 forge 命令替代内建 PR 工具 | 先取同 repo、base、head 的只读状态及凭据，再按授权运行真实操作。只有本地 PR 稿、已合并 PR 首查或隔离 forge 时，保持对应证据范围。 |

## 当前独立缺口

逐路径表有 22 行标为「缺实际契约」。其中 6 行含生成器插入的同一提示，其余 16 行和正本同字节。提示只提供旧宿主读路，Codex 的缺口在实际调用。按共享原因可归并为精确根首读及纯文本路由、Worker 可写隔离与持久调度、多厂商盲评或多席、项目角色配置实际生效、UI/CLI 正式匹配驱动、真实开放 PR 生命周期、Cursor webhook 与密钥、以及 Desktop inline 视频。部分缺口已有项目内夹具，不能视为对外部或正式宿主的验收。要复验的动作和提供方见[运行关系和已观察的 Codex 行为](README.md)。其余 509 行中的「已承接」表示有 Git HEAD 中可核的落点和相应证据等级，其中含源码、文档和许可；这不等于 509 次 Codex 原生执行。另有 10 行是旧宿主分发或有据排除。
