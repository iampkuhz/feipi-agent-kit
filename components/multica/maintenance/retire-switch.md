# 归档已被替代的只读关联意图

`maintenance retire-switch` 仅由原机管理终端在独立复核、合入和主干回读后使用。任务进程须在加载管理端之前退出。四种模式都不写 Cloud，不改原卡，也不执行旧命令。管理端与任务端尚未共用原机账本、目录锁和设备检查时，拒绝执行。先验证两个入口中断后都能保留未知意图，才可使用。

## 可证的范围

[旧执行入口](https://github.com/iampkuhz/feipi-agent-kit/blob/3133c78893649b5b1884bd884ee492f6a0d8d7ff/components/multica/runtime/lib/maintenance_delivery.py#L91-L136) 仅在 publish 时调用写端。[同版预览](https://github.com/iampkuhz/feipi-agent-kit/blob/3133c78893649b5b1884bd884ee492f6a0d8d7ff/components/multica/runtime/lib/maintenance_release.py#L191-L205) 对首次 switch 只做零迁移检查。只认这版合并、第二父、声明摘要及操作键算法。后来的 switch 会实际发起关联，超时也可能得到 `await_platform_link`。状态名、空结果、等待时长及当前配置均不足以证明未发送。

- **先核实原操作。** 用 Multica CLI 0.15.0 核对原运维卡及正文指纹、完成的 Run、设备、原帖与附件。核对两个独立复核请求、当版 CI、授权、声明、项目顺序、预览、请求版本、原始返回和同库发布回执。发布后态须完整等于切换前态。原始请求和结果保存在原机，禁止复制到仓库或工单。
- **再确认不能重放。** 在原系统逐条核对同一成员的替代决定和收尾记录。原卡须已完成、原 Run 已结束、没有后续 Run、活动执行或启用的唤醒，旧流程均消失，目标只确认已接入独立 General。此核查不验收 General 的版本或其他配置。另查手工操作、后续切换与所有可写入口的副作用，确认无竞争、无人运行旧工具。评论语义、实际签署人和外部副作用由独立复核核实，工具校验对象和指纹。
- **限定原机原库。** 停止相关写入，按仓规做 SQLite 一致性备份，保存只读前态和摘要。不要轮换、新建、清理或手工修改账本。工具只识别原定义发布和首个观察意图这一对记录。多一笔操作、重复请求、设备或文件替换均停止，另行核查。若升级引入其他账本表，须先复核相容性。

## 预览核对

- **按实际 CLI 下载。** 0.15.0 的 `attachment download --help` 支持 `--output-dir`，没有 `--output`。客户端沿用同一工作区和身份，只对这个子命令省去 JSON 选项。下载退出失败、文件缺失、链接或字节不符时均停止。
- **先辨认结构，再核对记录。** 以[原版建表语句](https://github.com/iampkuhz/feipi-agent-kit/blob/3133c78893649b5b1884bd884ee492f6a0d8d7ff/components/multica/runtime/lib/maintenance_delivery.py#L103-L120)为准，对照 [SQLite 结构表](https://www.sqlite.org/schematab.html)中的建表文本和主键索引。只接受三列 `jobs`、可选的受管空表 `unsent` 和本工具的审计表。新增 `sent_at`、未知约束、额外索引或其他结构一律拒绝，即便发生在首次预览前。结构文本不同但语义等价的库也须另行核实，禁止为通过预览修改原库。

## 输入和命令

- **归档和回退分开核对。** `review` 只对应归档，沿用旧格式可省略 `action`，显式填写时只接受 `"apply"`。单独回退使用 `rollback_review` 且必须声明 `"action": "rollback"`。原复核同时覆盖回退时保留其 `rollback_evidence`。查回和重复执行都按原动作重新验证，即使旧标记与错误复核的摘要完全匹配也会停止。
- **按平台 UUID 核实独立性。** 新处置的 `review`、`rollback_review` 和主干前进时的 `recheck` 均使用原系统核实的 `reviewer`。它与 `operator` 必须是不同的规范 UUID。只接受小写带连字符的标准格式，拒绝空白、别名、保留值和非字符串。历史发布与切换原件保留旧版签署人格式，若有动作必须对应 `publish` 或 `switch`。旧版外部签署人标识须另查原始记录，不能用于新处置。
- **核实签署人与具体请求。** 参照 [OpenAI Agents SDK 的持久化审批](https://openai.github.io/openai-agents-python/human_in_the_loop/#keep-approval-state-on-the-server)逐项比对复核动作和待处理请求。[Python UUID](https://docs.python.org/3.11/library/uuid.html#uuid.UUID) 可将多种文本解析为同一标识，本工具同时检查规范文本和身份。文件摘要用于发现漂移，不能认证签署人或证明其获授权。原机执行前须独立回查签署人及其复核范围，不得仅凭请求中的标识放行。

从当前已验 Merge commit 的干净检出执行。请求文件仅属主可读写。使用原运维数据目录中未修改的私有归档目录，内含 `publish-request.json`、`publish-result.json`、`switch-request.json`、`switch-result.json`，以及与原帖附件同名同内容的 Markdown。沿用[发布记录](general.md#发布记录)的 Git 校验，主干前进须复验。下列值为占位符。

```json
{
  "main": "<恢复工具已验合并 SHA>",
  "candidate": "<该合并第二父 SHA>",
  "operator": "<原运维 Agent UUID>",
  "archive": "<原机私有归档目录绝对路径>",
  "publication": "<原发布回读评论 UUID>",
  "attachment": "<原发布回读附件 UUID>",
  "replacement": "<原卡替代决定评论 UUID>",
  "closure": "<原卡收尾评论 UUID>"
}
```

1. **预览不改账本。** `python3 -IB components/multica/maintenance/operate.py retire-switch plan "$request"` 在目录锁内只读核对。首次应为 `pending`。比对 `operation`、原 `preview`、附件 `report` 和证据摘要 `evidence`。将完整 `expected` 作为本次处置指纹保存到 `token`，不可用原工作流预览代替。原凭证或原机不符即停止。
2. **只提交同版差异。** 独立复核结论中核实原始依据、备份、排他条件、同版试合并树与原机处置范围。将对应的 `review` 对象加入请求，含 `expected`、复核人 UUID `reviewer`、非空依据 `evidence`，以及均为 `true` 的 `passed` 和 `side_effects_checked`。原复核明确覆盖回退时，在首次提交前把依据定位保存在 `review.rollback_evidence`。执行 `python3 -IB components/multica/maintenance/operate.py retire-switch apply "$request" --expected "$token"`。禁止自动从 plan 填写复核结论。
3. **查回并验证通行。** 用 `python3 -IB components/multica/maintenance/operate.py retire-switch verify "$request" --expected "$token"` 复查 `retired_unsent`、证据和原键。归档后所有模式必须携带完整原 `review`。工具重算并比对原复核摘要，缺失、替换或不一致均停写。原样重复 apply 应零变化。verify 释放目录锁后只读进入实际管理端守卫。必须看到 `admin_check=passed`。再核实未涉及对象与原发布回执未变，保留摘要。禁止用真实发布验证。若响应丢失先 plan、verify，仍为 pending 时重新核对后才能沿用原请求。
4. **回退只恢复等待。** 出现归档偏差立即停批。保留原 `review` 不变，另核实当次回退条件。如果原复核未包含回退依据，须在请求中另附 `rollback_review`，使用与原复核相同的字段和处置指纹，并声明 `"action": "rollback"`。单独回退后查回时仍须提供两份记录。没有新操作、并发、版本或凭据漂移且原授权覆盖时，执行 `python3 -IB components/multica/maintenance/operate.py retire-switch rollback "$request" --expected "$token"`，再 verify 确认 `restored_pending` 和管理端重新拦截。审计记录保留，重复回退零变化，旧 apply 不能重放。若平台或账本已前进，保留现场重新核查，不能用备份覆盖。

## 防重与反例

[LangGraph 的中断恢复](https://docs.langchain.com/oss/python/langgraph/interrupts#side-effects-called-before-interrupt-must-be-idempotent) 指出恢复时可能重跑中断前动作。这里沿用原键，只重查证据。原始三元组含空结果，和复核、证据指纹一起写入 `switch_retirements`。原键的结果写为 `retired_unsent:<处置指纹>:<原复核摘要>`，与成功回执的 64 位十六进制摘要互斥。旧重试不能重新插入同键或补签成功。[SQLite 写事务](https://www.sqlite.org/lang_transaction.html) 中用 `BEGIN IMMEDIATE`、条件更新和回读保证两步一起提交或回滚。目录锁仅覆盖同机受管入口，无法拦截外部工具或提供云端事务。

运行 `python3 -m unittest discover -s components/multica/tests -p test_switch_retirement.py -v`。分别验证缺少互斥时关闭入口、具备互斥时两端争用、原件缺失、可写版本、设备偏差、进程退出、回执丢失、回退与新增未知意图。还须对已合入的实际互斥版本复跑，缺少前置时的拒绝测试不能替代两端合测。
