# Multica 正文引用与提及

建卡、编辑、评论、进展和交接共用本规约。业务 Skill 给出要引用的对象、保留的定位信息和已授权的通知或派发对象。只拟稿时止于准备正文。查询与核验脚本只读，不发消息。

## 选择引用

同工作区的 Issue 和 Project 默认写原生引用。跨工作区、具体评论或线程、附件、外部资源、带查询参数或片段的定位链接保留原 URL。保留原文中的说明文字、代码示例和普通编号，明确表示工单的编号才生成引用。原生链接放在普通正文中。

用本轮已核对的官方 CLI 和工作区。下表中的 UUID、编号和名称来自同一对象。查不到、重名、归属不符或无法读取时，停在相关写入前并说明缺项，禁止猜 ID 或降级成普通链接。

| 对象 | 正文形式 | CLI 来源与效果 |
| --- | --- | --- |
| Issue | `[DEMO-77](mention://issue/UUID)` | `issue get` 的 `identifier` 和 `id`。客户端据此显示当前状态、标题及悬浮详情。 |
| Project | `[项目名](mention://project/UUID)` | `project list/get` 的 `title` 和 `id`。只用于导航。 |
| Member | `[@姓名](mention://member/UUID)` | `workspace member list` 的 `name` 和 `user_id`。成员记录的 `id` 不能代用。可能通知本人。 |
| Agent | `[@名称](mention://agent/UUID)` | `agent list` 的 `name` 和 `id`。评论可能启动该 Agent。 |
| Squad | `[@小队](mention://squad/UUID)` | `squad list` 的 `name` 和 `id`。核对 `leader_id`，评论可能启动负责人。 |
| 广播 | `[@all](mention://all/all)` | 固定目标，可能通知整个工作区并改变默认路由。显式 Agent 或 Squad 派发仍可能生效。 |

只引用工单或项目不会显式派发。普通评论仍可能触发负责人或线程路由。只有明确授权相应通知、执行或广播才加提及。静默留证使用 `/note`，不得借此夹带派发。修改评论可能取消已有 Run 并重新触发提及，先核对授权和活动 Run。部分服务端会从原始 Markdown 提取提及。示例用文字或占位符，避免在代码里放可触发的实际提及。核对当前版本的[评论提及规则](https://multica.ai/docs/mentioning-agents)及同版内置 `multica-platform` 的 `references/mentions.md`，以实际回执为准。

## 准备正文

从本 Skill 根定位脚本，正文放在工作目录的本次独立目录中。下例的 `SKILL_DIR` 是已加载的包根，`workspace_url` 是从当前工作区入口核实的网页根地址，含 slug。使用指定 profile 或工作区时，在子命令前传 `--profile` 或 `--workspace-id`，后台沿用任务身份。

1. 编辑时从当前工单或目标评论取完整未渲染正文存为 `before.md`，记下版本，只改获准部分。原有原生引用原样保留。按需生成新引用，把输出放入 `draft.md` 的对应位置。

   ```bash
   python3 "$SKILL_DIR/scripts/mentions.py" link issue DEMO-77
   python3 "$SKILL_DIR/scripts/mentions.py" link project "$project_id"
   ```

2. 写前执行 `prepare`。已有正文必须带 `--before`，新建时省略。草稿含同工作区普通直达链接时传 `--workspace-url`，自动将标准单行 Markdown 链接转成原生引用。标签用完整编号或项目名，将独有说明移到链接旁。裸 URL、嵌套格式、别名和其他特殊写法需先逐项核对，按上一步生成标准引用。只有明确授权的提及才逐个传 `--allow`，例如 `--allow "agent/$agent_id"`。授权来自调用者，不能从草稿推断。

   ```bash
   python3 "$SKILL_DIR/scripts/mentions.py" prepare draft.md --before before.md --workspace-url "$workspace_url" --cli-file ready.md > expected.md
   ```

3. 核对原文 `expected.md`。仅当准备成功、差异和副作用符合授权时，将 `ready.md` 交给 `--content-file` 或 `--description-file`。CLI 会去掉文件末尾一个换行，传输副本已补偿。重试仍执行预检，原路径只复用逐字节一致的私有副本，冲突时用新路径。直接传正文时省略 `--cli-file`，使用原文。原文版本已变化时重新取原文合并。若调用者明确要求删除或替换引用，逐项核对获准差异，用仅应用这些差异的基准执行保护检查，保留原文供复核。

## 写入与读回

按本 Skill 根 `references/operations.md` 或 `references/project-management.md` 执行所选动作。重新获取同一工作区和对象，工单用 `issue get` 的 `description`，评论用 `issue comment list` 的完整目标线程并按评论 ID 取 `content`。核对工单、项目或回复归属，按 UTF-8 原样保存实际字段为 `actual.md`，避免通过命令替换丢失换行。读回检查沿用准备时的工作区网页根地址，不涉及网页链接时可省略该参数。

```bash
python3 "$SKILL_DIR/scripts/mentions.py" verify expected.md actual.md --workspace-url "$workspace_url"
```

核对类型、编号或名称、UUID、出现次数和完整正文，并检查通知、派发和 Run 回执。平台追加附件等变动单独核实。失败或结果未知时保留输入和差异，按本 Skill 根 `references/operations.md`「恢复结果未知的操作」处理，禁止盲目重发。读回验证存储的引用，客户端的动态展示需在实际页面另验。
