# Multica 原生工单操作

## 核对身份与归属

- **CLI** 选择登录身份，读取任务文件，替换本轮凭据并返回服务端的授权结果。直接调用本轮 `MULTICA_CLI_PATH` 或 PATH 上的官方 `multica`。禁止预查令牌、先跑登录探针、自行拼凭据或改用个人账号重试。
- **平台** 负责派发、原生 Workflow 接力、唤醒与任务结束。正常交接只执行约定动作并读回，不额外启动接手人或轮询到下一轮结束。
- **本包** 按原始授权选择目标，检查工作区、项目、工单、阶段和副作用。需要证明特定 Run 才能恢复、交付或返修时，读取本轮执行编号和原卡在途记录。缺少执行编号仅影响依赖它的动作。业务目录写入还需确认资源归属、租约和锁。CLI 拒绝请求时保留原状态，报告失败动作和原因。

已知工单直接用 `multica issue get "$issue_id" --output json`，从这份响应取得项目和工作区。需要项目属性才单独读项目。仅当缺少工作区信息或要展示其名称和链接时才读工作区。交互终端沿用所选 profile，任务中不切换 profile、工作区或服务。仅有轮次文件而无固定执行者或 daemon 标识时，不能证明个人登录与任务隔离，停止对应调用。

写前核对目标所属工作区、项目和工单，以及调用者授权的动作。已确认数据可在本轮复用。把名称解析成标识前核对唯一性。若原生操作会有超出请求的写入或触发，报告差异，等调用者选定下一步。

建卡或交接用户决定时，按本包 `references/decisions.md`「回查与核验」校验最终稿和实际读回，引用已有来源段时核对其修订。正文、评论及进展涉及引用、提及或编辑原文时，从本 Skill 根读 `references/mentions.md`，先准备正文，操作后核验实际读回。无正文的字段更新直接按所选操作执行。

## 查询工单与执行

日常接手用原卡和根评论。已知根评论时用 `python3 -B scripts/project.py read "$issue" --source "$id" --full-description` 核对完整原帖和修订。线程活动取自根索引，缺项见 `missing_activity_fields`，涉及回复或新决定时展开线程。排查派发、依赖、运行历史、唤醒或恢复时，从本 Skill 根运行 `python3 -B scripts/project.py read "$issue" --diagnose`。给出完整编号或 UUID 时可在所选工作区内查回项目，也可用 `--project-id` 明确限制范围。返回流程、阶段、负责人、运行、依赖、唤醒和最近的根评论摘要。按需用 `--thread` 展开。运行终态不能证明业务交付。

`python3 -B scripts/project.py health` 只读遍历当前身份可见的在用项目。按页计数，已结束和 Backlog 仅计数，其余检查运行、前置关系和唤醒。结果是查询期间的观察。核对 `complete`、未知、异常和待核实条目。未启动、人工负责或存在唤醒均不能单独证明故障或恢复。这里不核对外部会话、代码交付或工作区配置版本，也不执行派发。

工程卡有前置、需要暂停、解阻或交接异常时，先读本 Skill 根 `references/engineering-waits.md`。已知工单用 `issue get`。项目内清单用 `multica issue list --project "$project_id" --output json`，按 `has_more` 和 `--offset` 翻页。`issue search "$query"` 可跨标题、正文和评论找候选，按需包含已关闭工单。候选用 `issue get` 核对完整编号、工作区和项目。

```bash
multica issue comment list "$issue_id" --roots-only --summary --output json
multica issue comment list "$issue_id" --thread "$thread_id" --tail 10 --output json
multica issue runs "$issue_id" --active --output json
```

调查完整讨论时，查看根线程索引，再展开相关线程。用 stderr 返回的成对 `--before` 和 `--before-id` 继续翻页，被折叠的讨论按当前帮助获取完整正文。只看了预览或部分页时，报告覆盖范围。查已结束的 Run 时省略 `--active`。

## 创建工单

按「核对身份与归属」准备建卡内容。接收已确定的项目、标题、最终正文和初始状态。若调用者明确选「仅登记」或「按项目 Workflow 启动」，从当前项目规约及 Workflow 查到实际状态键，核对该列和指定负责人会怎样触发。默认列无法确认、触发效果冲突或目标有歧义时，返回缺项。

```bash
multica issue create --project "$project_id" --title "$title" --status "$status_key" --description-file ./ready.md --output json
```

`./ready.md` 用 `mentions.py prepare --cli-file` 生成，读回与标准输出原文核对。只在指派也明确授权且效果一致时传 `--assignee-id`。创建后读回卡号、状态、负责人和实际派发结果，区分建卡成功与派发接受。

## 静默更新工单

接收工单和指定字段的最终值。内置字段用 `multica issue update "$issue_id" --no-start`，自定义字段用 `multica issue property set "$issue_id" --name "$field" --value "$value"`。只发送已选字段，确认现有自动化的触发效果符合请求。修改正文时按「核对身份与归属」检查原文与草稿，用 `--description-file` 提交检查通过的正文。优先使用当前 CLI 支持的 `--description-base-revision` 绑定生成正文时采用的版本，当前版本缺此参数时，写前再读一次并比对原文。遇到并发修改时交回差异。状态和负责人分别按「推进与退回」「指派与手工派发」。读回字段，按实际结果报告。

## 回复与发布材料

调用者给出最终正文、静默或正常回复方式、附件及回复目标。进展、交接和普通评论都按「核对身份与归属」准备正文。用 `mentions.py prepare draft.md --cli-file ready.md > expected.md` 准备传输副本和核验原文，草稿及参数见 `references/mentions.md`。用 `multica issue comment add "$issue_id" --content-file ./ready.md --output json`。评论触发的 Run 使用实际线程的 `--parent`。平台限定最终评论数量或合并线程目标时，按本轮契约执行。附件按需加 `--attachment`，按 CLI 的工作目录限制提供文件。

选择静默时以 `/note` 开头。正常回复可能沿平台规则路由到 Agent，调用者对触发有明确限制时先核对效果。人员通知和广播按原生提及授权核对。显式派发按「指派与手工派发」。读回评论、附件和平台触发结果。成功确认后清理临时正文，失败或结果未知时保留。核验附件时用官方命令下载到本次唯一临时目录。

编辑已有评论时，先核对完整正文、评论 ID、当前修订号和重新触发的授权。按本 Skill 根 `references/mentions.md` 保护原文，用 `multica issue comment update "$comment_id" --expected-revision "$revision" --content-file ./ready.md --output json`。冲突时重新合并，成功后读回该评论与实际触发结果。

## 推进与退回

接收明确状态或已选择的 Workflow 前进／退回，以及是否允许启动接力。用运行上下文或 `multica project workflow get "$project_id" --output json` 核对当前列、目标列和接收方。已选前进／退回时仅按该步配置解析状态键。配置与预期不符或本版缺查询能力且上下文不足时，报告差异。

明确请求先留证时，按「回复与发布材料」先发布所给正文。让换列触发接力时使用静默留证。随后执行 `multica issue status "$issue_id" "$target_status" --output json`。调用者选择静默换列时加 `--no-start`。读回实际状态、接收方及 Run。换列受阻时分别报告已完成的写入及原因。

## 指派与手工派发

调用者选定只改负责人、只唤醒目标或两者都做。核对工单、`agent list/get` 返回的目标 UUID 及授权。手工启动前查询活动 Run。现有执行、Workflow 接力或匹配唤醒可能与所选动作冲突时，报告实际情况，由调用者决定下一步。

- 只改负责人，执行 `multica issue assign "$issue_id" --to-id "$agent_id" --no-start --output json`，读回负责人。
- 只唤醒，按「回复与发布材料」使用真实线程和调用者给出的正文，按本 Skill 根 `references/mentions.md` 生成获准的 Agent 提及，读回评论、触发结果和 Run。
- 两者都获授权时，先确认指派再发一次交接。分别报告两项结果。`queued` 表示已接受派发，运行和完成以 Run 回读为准。

## 单卡唤醒与续接

核对调用者给出的工单、条件或时间、接收 Agent、续接指令和事件等待窗口。用 `multica issue wakeup list "$issue_id" --output json` 查已有规则。只复用仍有效且条件、接收方、回复线程、期限和续接指令均符合请求的规则。向指定 Agent 设置时传已核对的 `--agent-id`，后台为本 Agent 续接可沿用注入身份。指定回复线程时加真实 `--parent`。

单次时间用 `multica issue wakeup create "$issue_id" --kind at --at "$resume_at" --instruction-file ./resume.md`。事件按实际条件与当前版本帮助选择参数，用 `--expires-in` 或 `--expires-at`。等待关联 PR 合入时，可用 `multica issue wakeup create "$issue_id" --until-pr merged --expires-in "$wait_window" --instruction-file ./resume.md`。任一直接关联 PR 的合入都可能触发。请求指定一条 PR 时，先用 `issue pull-requests` 核对支持的条件与关联范围，有歧义就报告能力差异。唤醒登记后读回规则及条件，触发时由接手 Agent 执行给定指令。

## 恢复结果未知的操作

沿同一身份、工单、线程和已选动作读回字段、评论、附件、唤醒规则或 Run。能确认某步未发生时才补做。支持幂等键的原生评论重试沿用同一键与输入。仍无法判定时保留本次输入和待核状态并交回，触发计划的变更由调用者决定。
